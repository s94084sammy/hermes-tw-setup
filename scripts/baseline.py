#!/usr/bin/env python3
"""hermes-tw-setup — check / apply Taiwan Hermes baseline.

Usage:
  python3 baseline.py check
  python3 baseline.py apply [--yes]

Does not print secret values. apply makes safe, idempotent fixes; host power
policy and OAuth still need explicit user action where noted.
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional

try:
    import yaml
except ImportError:
    yaml = None  # type: ignore

HERMES_HOME = Path(os.environ.get("HERMES_HOME", Path.home() / ".hermes")).expanduser()
SIDE_NAME = "side"
SIDE_HOME = HERMES_HOME / "profiles" / SIDE_NAME
# 副 profile 是選配。多人或多角色環境常已有自訂 profile，硬性要求 side 會造成衝突。
# 要建立副 profile 才加 --with-side。
ENABLE_SIDE = False
ENABLE_VOICE = False  # 台灣語音改選配；要套用加 --with-voice
DOCKER_CONTAINER = os.environ.get("HERMES_TW_DOCKER", "").strip()
SKILL_ROOT = Path(__file__).resolve().parent.parent
REF = SKILL_ROOT / "references"
OPENROUTER_HERMES_APP = "https://openrouter.ai/apps/hermes-agent"
VOICE_CHOICES = {
    "female": "zh-TW-HsiaoChenNeural",
    "male": "zh-TW-YunJheNeural",
}

# 本基線對齊的 Hermes Agent 版本。低於此版本時 check 會標紅。
HERMES_MIN_VERSION = (0, 23, 0)
HERMES_TARGET = "v0.23.2 (2026.9.24)"  # 括號內是上游 hermes --version 印出的日期字串，非發行日
# 原生繁中 locale 上線後，agent/display.py 與 hermes_cli/commands.py 不再需要 monkey patch。
NATIVE_LOCALE = "zh-hant"

# Pinned third-party sources. Do not float to latest. Keep in sync with
# references/PINNED_SOURCES.md
PYYAML_SPEC = "PyYAML>=6.0.1,<7"
CHROME_DEVTOOLS_MCP = "chrome-devtools-mcp@1.15.0"
SUPERPOWERS_REPO = "https://github.com/obra/superpowers.git"
SUPERPOWERS_TAG = "v7.0.2"
SUPERPOWERS_REF = "22f0b463e7a5e579904dd6211a520321035526f7"
ANTHROPICS_SKILLS_REPO = "https://github.com/anthropics/skills.git"
ANTHROPICS_SKILLS_REF = "c82f95bc9d46711013adb11f692bcd915f559ce0"

_ANTHROPICS_TREE: Optional[Path] = None


def live_home() -> Path:
    return (Path.home() / ".hermes").expanduser().resolve()


def isolated() -> bool:
    """True when the target home is not the live ~/.hermes, or Docker mode."""
    try:
        return HERMES_HOME.expanduser().resolve() != live_home() or bool(DOCKER_CONTAINER)
    except Exception:
        return True


def bind_env(extra: Optional[dict[str, str]] = None) -> dict[str, str]:
    env = {**os.environ, "HERMES_HOME": str(HERMES_HOME)}
    if isolated():
        env["HERMES_TW_ISOLATED"] = "1"
    if extra:
        env.update(extra)
    return env


def safe_copytree(src: Path, dst: Path) -> None:
    """Copy a tree; skip symlinks that point outside src (zip-slip / clone tricks)."""
    src = src.resolve()

    def ignore(directory: str, names: list[str]) -> list[str]:
        skip: list[str] = []
        d = Path(directory)
        for n in names:
            p = d / n
            if not p.is_symlink():
                continue
            try:
                p.resolve().relative_to(src)
            except Exception:
                skip.append(n)
        return skip

    if dst.exists():
        shutil.rmtree(dst)
    shutil.copytree(src, dst, symlinks=False, ignore=ignore)


def git_clone_pinned(url: str, dest: Path, *, ref: str, tag: str = "") -> subprocess.CompletedProcess:
    """Clone a repo at a pinned tag/SHA. Refuse to proceed on mismatch."""
    if dest.exists():
        shutil.rmtree(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if tag:
        r = subprocess.run(
            ["git", "clone", "--depth", "1", "--branch", tag, url, str(dest)],
            capture_output=True,
            text=True,
            timeout=180,
        )
        if r.returncode == 0:
            head = subprocess.run(
                ["git", "rev-parse", "HEAD"],
                cwd=dest,
                capture_output=True,
                text=True,
                timeout=15,
            )
            got = (head.stdout or "").strip()
            if got == ref or got.startswith(ref) or ref.startswith(got):
                return r
            shutil.rmtree(dest, ignore_errors=True)
            r = subprocess.CompletedProcess(
                r.args,
                1,
                r.stdout,
                (r.stderr or "") + f"\nPIN_MISMATCH expected={ref} got={got}",
            )
            return r
    dest.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init"], cwd=dest, capture_output=True, text=True, timeout=30)
    subprocess.run(
        ["git", "remote", "add", "origin", url],
        cwd=dest,
        capture_output=True,
        text=True,
        timeout=30,
    )
    r = subprocess.run(
        ["git", "fetch", "--depth", "1", "origin", ref],
        cwd=dest,
        capture_output=True,
        text=True,
        timeout=180,
    )
    if r.returncode != 0:
        return r
    return subprocess.run(
        ["git", "checkout", "--force", "FETCH_HEAD"],
        cwd=dest,
        capture_output=True,
        text=True,
        timeout=30,
    )


def anthropics_skills_tree() -> Optional[Path]:
    global _ANTHROPICS_TREE
    if _ANTHROPICS_TREE and (_ANTHROPICS_TREE / "skills").is_dir():
        return _ANTHROPICS_TREE
    dest = Path(tempfile.gettempdir()) / f"hermes-tw-anthropics-skills-{ANTHROPICS_SKILLS_REF[:12]}"
    marker = dest / ".hermes-tw-pin"
    if dest.is_dir() and (dest / "skills").is_dir() and marker.exists() and marker.read_text().strip() == ANTHROPICS_SKILLS_REF:
        _ANTHROPICS_TREE = dest
        return dest
    r = git_clone_pinned(ANTHROPICS_SKILLS_REPO, dest, ref=ANTHROPICS_SKILLS_REF)
    if r.returncode != 0:
        return None
    if not (dest / "skills").is_dir():
        return None
    marker.write_text(ANTHROPICS_SKILLS_REF, encoding="utf-8")
    _ANTHROPICS_TREE = dest
    return dest


def install_pinned_anthropic_skill(home: Path, folder_name: str) -> str:
    tree = anthropics_skills_tree()
    if not tree:
        return (
            f"釘版 anthropics/skills@{ANTHROPICS_SKILLS_REF[:12]} 取得失敗；"
            f"不回落到未釘版本的 Hub"
        )
    src = tree / "skills" / folder_name
    if not (src / "SKILL.md").is_file():
        return f"釘版樹沒有 skills/{folder_name}/SKILL.md"
    dst = skills_dir_for_home(home) / folder_name
    skills_dir_for_home(home).mkdir(parents=True, exist_ok=True)
    safe_copytree(src, dst)
    return f"已安裝 {folder_name} ← anthropics/skills@{ANTHROPICS_SKILLS_REF[:12]}"


@dataclass
class Item:
    id: str
    title: str
    ok: bool
    detail: str = ""
    fixable: bool = False
    level: str = "info"  # info | warn | fail
    fix_hint: str = ""  # 給使用者／agent 的具體指令（未過時印出）


@dataclass
class Report:
    items: list[Item] = field(default_factory=list)

    def add(self, item: Item) -> None:
        self.items.append(item)

    def ok_count(self) -> int:
        return sum(1 for i in self.items if i.ok)

    def fail_count(self) -> int:
        return sum(1 for i in self.items if not i.ok)


def load_yaml(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    if yaml is None:
        raise SystemExit(f"需要 PyYAML：pip install '{PYYAML_SPEC}'")
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if not isinstance(data, dict):
        return {}
    return data


def write_yaml(path: Path, data: dict[str, Any]) -> None:
    if yaml is None:
        raise SystemExit(f"需要 PyYAML：pip install '{PYYAML_SPEC}'")
    path.parent.mkdir(parents=True, exist_ok=True)
    # preserve nothing fancy; dump unicode
    text = yaml.safe_dump(
        data,
        allow_unicode=True,
        default_flow_style=False,
        sort_keys=False,
    )
    path.write_text(text, encoding="utf-8")


def env_has_key(env_path: Path, key: str) -> bool:
    if not env_path.exists():
        return False
    for line in env_path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, _, v = line.partition("=")
        if k.strip() == key and v.strip().strip("\"'"):
            return True
    return False


def env_get(env_path: Path, key: str) -> str:
    if not env_path.exists():
        return ""
    for line in env_path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, _, v = line.partition("=")
        if k.strip() == key:
            return v.strip().strip("\"'")
    return ""


def detect_os() -> str:
    s = platform.system().lower()
    if s == "darwin":
        return "macos"
    if s == "windows" or s.startswith("win"):
        return "windows"
    return "linux"


def is_wsl() -> bool:
    if detect_os() != "linux":
        return False
    try:
        rel = platform.release().lower()
        if "microsoft" in rel or "wsl" in rel:
            return True
        proc_ver = Path("/proc/version")
        if proc_ver.is_file() and "microsoft" in proc_ver.read_text(encoding="utf-8", errors="ignore").lower():
            return True
    except Exception:
        pass
    return False


def cdp_up(port: int = 9222) -> bool:
    try:
        urllib.request.urlopen(f"http://127.0.0.1:{port}/json/version", timeout=1.5)
        return True
    except Exception:
        return False


def systemd_user_active(unit: str) -> Optional[bool]:
    if detect_os() != "linux":
        return None
    try:
        r = subprocess.run(
            ["systemctl", "--user", "is-active", unit],
            capture_output=True,
            text=True,
            timeout=5,
        )
        return r.returncode == 0 and r.stdout.strip() == "active"
    except Exception:
        return None


def systemd_user_enabled(unit: str) -> Optional[bool]:
    if detect_os() != "linux":
        return None
    try:
        r = subprocess.run(
            ["systemctl", "--user", "is-enabled", unit],
            capture_output=True,
            text=True,
            timeout=5,
        )
        return r.returncode == 0 and "enabled" in r.stdout.strip()
    except Exception:
        return None


def docker_exec(args: list[str], timeout: int = 30) -> subprocess.CompletedProcess:
    if not DOCKER_CONTAINER:
        raise RuntimeError("DOCKER_CONTAINER not set")
    return subprocess.run(
        ["docker", "exec", DOCKER_CONTAINER, *args],
        capture_output=True,
        text=True,
        timeout=timeout,
    )


def parse_version(text: str) -> tuple[int, ...]:
    m = re.search(r"v?(\d+)\.(\d+)\.(\d+)", text or "")
    if not m:
        return ()
    return tuple(int(x) for x in m.groups())


def hermes_version() -> tuple[int, ...]:
    """Installed Hermes Agent version: CLI first, then install-stamp.json / git tag."""
    try:
        r = subprocess.run(
            ["hermes", "--version"],
            capture_output=True,
            text=True,
            timeout=20,
            env=bind_env(),
        )
        v = parse_version((r.stdout or "") + (r.stderr or ""))
        if v:
            return v
    except Exception:
        pass
    if DOCKER_CONTAINER:
        try:
            r = docker_exec(["hermes", "--version"], timeout=20)
            v = parse_version((r.stdout or "") + (r.stderr or ""))
            if v:
                return v
        except Exception:
            pass
    # 隔離家目錄沒有自己的安裝時，讀正式安裝的版本，不要回空值
    for root in (HERMES_HOME / "hermes-agent", live_home() / "hermes-agent"):
        stamp = root / "install-stamp.json"
        if stamp.is_file():
            try:
                data = json.loads(stamp.read_text(encoding="utf-8"))
                v = parse_version(str(data.get("baseVersion") or data.get("displayVersion") or ""))
                if v:
                    return v
            except Exception:
                pass
        try:
            r = subprocess.run(
                ["git", "-C", str(root), "describe", "--tags", "--abbrev=0"],
                capture_output=True,
                text=True,
                timeout=10,
            )
            v = parse_version(r.stdout or "")
            if v:
                return v
        except Exception:
            pass
    return ()


def native_locale_available() -> Optional[bool]:
    """True when the upstream install ships the zh-hant locale (v0.23+)."""
    if DOCKER_CONTAINER:
        try:
            r = docker_exec(
                ["sh", "-c", "ls /opt/hermes/locales/zh-hant.yaml /opt/hermes-venv/locales/zh-hant.yaml 2>/dev/null"],
                timeout=15,
            )
            if r.returncode != 0 and not (r.stdout or "").strip():
                return False
            return bool((r.stdout or "").strip())
        except Exception:
            return None
    for root in (HERMES_HOME / "hermes-agent", live_home() / "hermes-agent"):
        p = root / "locales" / f"{NATIVE_LOCALE}.yaml"
        if p.is_file():
            return True
    return False


def anysearch_mcp_configured(cfg: dict) -> bool:
    """AnySearch 現在是 MCP server（api.anysearch.com/mcp），不再是在地 provider。"""
    mcp = cfg.get("mcp_servers")
    if not isinstance(mcp, dict):
        return False
    return any("anysearch" in str(k).lower() for k in mcp)



def soul_has_core(path: Path) -> bool:
    if not path.exists():
        return False
    t = path.read_text(encoding="utf-8", errors="replace")
    markers = ["不輕易拒絕", "不預設", "先查再做", "不過度審查"]
    return sum(1 for m in markers if m in t) >= 2


def memory_has_snippet(path: Path) -> bool:
    if not path.exists():
        return False
    t = path.read_text(encoding="utf-8", errors="replace")
    return "hermes-tw" in t or "雙助理" in t or "openrouter.ai/apps/hermes-agent" in t


def check_linux_sleep() -> Item:
    if is_wsl():
        return Item(
            id="host.sleep",
            title="禁休眠（WSL 請於 Windows 主機確認）",
            ok=False,
            detail="偵測到 WSL：電源休眠由 Windows 主機控制，請在 Windows 以 powercfg 關閉待機與休眠",
            fixable=False,
            level="warn",
        )
    if not shutil.which("systemctl"):
        return Item(
            id="host.sleep",
            title="禁休眠（Linux 檢查）",
            ok=False,
            detail="找不到 systemctl（無 systemd 環境），請手動確認系統不會自動 suspend／hibernate",
            fixable=False,
            level="warn",
        )
    detail_parts = []
    ok = True
    for unit in ("sleep.target", "suspend.target", "hibernate.target"):
        try:
            r = subprocess.run(
                ["systemctl", "is-enabled", unit],
                capture_output=True,
                text=True,
                timeout=5,
            )
            state = (r.stdout or r.stderr or "").strip()
            detail_parts.append(f"{unit}={state or 'unknown'}")
            # systemd 預設 sleep/suspend target 為 static（仍可被觸發休眠），須 masked／disabled 才算禁止
            if state not in ("masked", "masked-runtime", "disabled"):
                ok = False
        except Exception:
            detail_parts.append(f"{unit}=err")
            ok = False
    return Item(
        id="host.sleep",
        title="禁休眠（Linux 檢查）",
        ok=ok,
        detail="; ".join(detail_parts) + "（須 masked 才真正禁止自動 suspend；可關螢幕）",
        fixable=False,
        level="warn" if not ok else "info",
    )


def check_profile(label: str, home: Path, is_side: bool) -> list[Item]:
    items: list[Item] = []
    cfg_path = home / "config.yaml"
    env_path = home / ".env"
    cfg = load_yaml(cfg_path) if cfg_path.exists() else {}

    items.append(
        Item(
            id=f"{label}.exists",
            title=f"{label} profile 目錄",
            ok=home.exists() and cfg_path.exists(),
            detail=str(home),
            fixable=is_side,
        )
    )
    if not cfg_path.exists():
        return items

    tz = cfg.get("timezone") or ""
    items.append(
        Item(
            id=f"{label}.timezone",
            title=f"{label} 時區 Asia/Taipei",
            ok=str(tz) == "Asia/Taipei",
            detail=f"目前={tz!r}",
            fixable=True,
        )
    )

    lang = (cfg.get("display") or {}).get("language") if isinstance(cfg.get("display"), dict) else None
    items.append(
        Item(
            id=f"{label}.language",
            title=f"{label} display.language zh-hant",
            ok=str(lang) in ("zh-TW", "zh-Hant", "zh-hant"),
            detail=f"目前={lang!r}",
            fixable=True,
        )
    )

    web = cfg.get("web") or {}
    sb = web.get("search_backend") or web.get("backend") or ""
    eb = web.get("extract_backend") or web.get("backend") or ""
    items.append(
        Item(
            id=f"{label}.search",
            title=f"{label} 搜尋 anysearch",
            ok=(str(sb) in ("anysearch", "tavily", "ddgs")
                and (not eb or str(eb) == str(sb))
                and (str(sb) != "anysearch" or anysearch_mcp_configured(cfg))),
            detail=f"search={sb!r} extract={eb!r}",
            fixable=True,
        )
    )

    ext = (cfg.get("skills") or {}).get("external_dirs") if isinstance(cfg.get("skills"), dict) else None
    if is_side:
        ok_ext = False
        if isinstance(ext, list):
            allowed = {
                str(HERMES_HOME / "skills").rstrip("/"),
                "/opt/data/skills",
            }
            if not isolated():
                allowed.add("~/.hermes/skills")
                allowed.add(str(live_home() / "skills").rstrip("/"))
            for e in ext:
                es = str(e).replace(chr(92), "/").rstrip("/")
                if es in allowed or es.endswith("/.hermes/skills") or es.endswith("/opt/data/skills"):
                    ok_ext = True
        items.append(
            Item(
                id=f"{label}.skills_share",
                title=f"{label} 技能庫指向 default skills",
                ok=ok_ext,
                detail=f"external_dirs={ext!r}",
                fixable=True,
            )
        )
    else:
        items.append(
            Item(
                id=f"{label}.skills_home",
                title=f"{label} 技能本體目錄存在",
                ok=(home / "skills").is_dir(),
                detail=str(home / "skills"),
                fixable=False,
            )
        )

    fb = cfg.get("fallback_providers") or []
    has_or = isinstance(fb, list) and any(
        isinstance(x, dict) and str(x.get("provider")) == "openrouter" for x in fb
    )
    items.append(
        Item(
            id=f"{label}.openrouter_fallback",
            title=f"{label} OpenRouter fallback",
            ok=has_or and env_has_key(env_path, "OPENROUTER_API_KEY"),
            detail=(
                f"fallback_entries={len(fb) if isinstance(fb, list) else 0}; "
                f"key={'有' if env_has_key(env_path, 'OPENROUTER_API_KEY') else '無'}；"
                "缺則 agent 用已登入 Chrome（CDP）自取 key，見 API_KEYS_BROWSER.md"
            ),
            fixable=False,
            level="warn",
        )
    )

    has_tok = env_has_key(env_path, "TELEGRAM_BOT_TOKEN") or env_has_key(
        env_path, "TELEGRAM_BOT_TOKEN_DEFAULT"
    )
    items.append(
        Item(
            id=f"{label}.telegram_token",
            title=f"{label} Telegram bot token",
            ok=has_tok,
            detail="已設定" if has_tok else "未設定",
            fixable=False,
            level="warn",
        )
    )
    has_allow = env_has_key(env_path, "TELEGRAM_ALLOWED_USERS") or env_has_key(
        env_path, "TELEGRAM_ALLOWLIST"
    )
    items.append(
        Item(
            id=f"{label}.telegram_allowlist",
            title=f"{label} Telegram 允許清單或配對碼",
            ok=has_allow or not has_tok,
            detail=(
                "已設 TELEGRAM_ALLOWED_USERS"
                if has_allow
                else "未設允許清單；上游預設拒絕未知使用者並走配對碼，請確認你懂這層，不要以為有 token 就全開"
            ),
            fixable=False,
            level="warn",
        )
    )

    items.append(
        Item(
            id=f"{label}.soul",
            title=f"{label} SOUL 核心行為",
            ok=soul_has_core(home / "SOUL.md"),
            detail=str(home / "SOUL.md"),
            fixable=True,
        )
    )
    items.append(
        Item(
            id=f"{label}.memory",
            title=f"{label} MEMORY 基線短句",
            ok=memory_has_snippet(home / "memories" / "MEMORY.md"),
            detail=str(home / "memories" / "MEMORY.md"),
            fixable=True,
        )
    )

    mcp = cfg.get("mcp_servers") or {}
    has_cdp_mcp = False
    if isinstance(mcp, dict):
        for k, v in mcp.items():
            kl = str(k).lower()
            if "chrome" in kl or "devtools" in kl:
                has_cdp_mcp = True
            if isinstance(v, dict) and "chrome-devtools" in str(v).lower():
                has_cdp_mcp = True
    items.append(
        Item(
            id=f"{label}.chrome_mcp",
            title=f"{label} Chrome DevTools MCP 設定",
            ok=has_cdp_mcp,
            detail=f"mcp keys={list(mcp.keys()) if isinstance(mcp, dict) else []}",
            fixable=True,
            level="warn" if not has_cdp_mcp else "info",
        )
    )

    return items


def skills_dir_for_home(home: Path) -> Path:
    return home / "skills"


def skill_present(skills_root: Path, name: str) -> bool:
    p = skills_root / name
    return p.is_dir() and ((p / "SKILL.md").exists() or any(p.rglob("SKILL.md")))


def host_skill_source(name: str) -> Optional[Path]:
    """Locate a skill **shipped with this package** (no developer-machine skill library).

    Priority:
    1. ``hermes-tw-setup/bundled/<name>`` (released on GitHub with the skill)
    2. This package root when ``name == hermes-tw-setup``

    Other skills (Office / frontend / Superpowers) use **network** installs
    (Hermes Hub / git clone), not ``~/.hermes/skills`` on the author machine.
    """
    candidates = [
        SKILL_ROOT / "bundled" / name,
        SKILL_ROOT / "bundled" / "media" / name,
        SKILL_ROOT if name == "hermes-tw-setup" else None,
    ]
    for c in candidates:
        if c and c.is_dir() and (c / "SKILL.md").exists():
            return c
    return None


def copy_skill_into(home: Path, name: str) -> str:
    src = host_skill_source(name)
    if not src:
        return f"找不到來源 skill：{name}"
    dst = skills_dir_for_home(home) / name
    skills_dir_for_home(home).mkdir(parents=True, exist_ok=True)
    safe_copytree(src, dst)
    return f"已安裝／更新 {name} → {dst}"


def ensure_duckduckgo(home: Path) -> list[str]:
    notes: list[str] = []
    if skill_present(skills_dir_for_home(home), "duckduckgo-search"):
        notes.append("duckduckgo-search 已存在")
        return notes
    if DOCKER_CONTAINER:
        try:
            r = docker_exec(
                ["hermes", "skills", "repair-official", "duckduckgo-search", "--restore", "--yes"],
                timeout=120,
            )
            notes.append(f"repair-official duckduckgo-search → {r.returncode}")
            out = ((r.stdout or "") + (r.stderr or "")).strip()
            if out:
                notes.append(out[:500])
        except Exception as e:
            notes.append(f"duckduckgo 安裝失敗：{e}")
        return notes
    hermes = shutil.which("hermes")
    if not hermes:
        notes.append("無 hermes 指令，略過 duckduckgo-search")
        return notes
    try:
        r = subprocess.run(
            [hermes, "skills", "repair-official", "duckduckgo-search", "--restore", "--yes"],
            capture_output=True,
            text=True,
            timeout=120,
            env=bind_env(),
        )
        notes.append(f"repair-official duckduckgo-search → {r.returncode}")
        if (r.stdout or r.stderr):
            notes.append(((r.stdout or "") + (r.stderr or "")).strip()[:500])
    except Exception as e:
        notes.append(str(e))
    return notes


def check_preload_and_voice(home: Path, label: str = "default") -> list[Item]:
    items: list[Item] = []
    skills_root = skills_dir_for_home(home)
    no_bundled = (home / ".no-bundled-skills").exists()
    items.append(
        Item(
            id=f"{label}.skills.bundled_ok",
            title=f"{label} 未 opt-out bundled 技能",
            ok=not no_bundled,
            detail="存在 .no-bundled-skills" if no_bundled else "OK",
            fixable=False,
            level="warn" if no_bundled else "info",
        )
    )
    items.append(
        Item(
            id=f"{label}.skills.preload.hermes_tw_setup",
            title=f"{label} 預裝 hermes-tw-setup",
            ok=skill_present(skills_root, "hermes-tw-setup"),
            detail=str(skills_root / "hermes-tw-setup"),
            fixable=True,
        )
    )
    ddg_ok = False
    if skills_root.is_dir():
        ddg_ok = skill_present(skills_root, "duckduckgo-search") or any(
            p.name == "SKILL.md" and p.parent.name == "duckduckgo-search"
            for p in skills_root.rglob("SKILL.md")
        )
    items.append(
        Item(
            id=f"{label}.skills.preload.duckduckgo",
            title=f"{label} 預裝 duckduckgo-search（免 API 備援）",
            ok=ddg_ok,
            detail="optional official skill",
            fixable=True,
            level="warn",
        )
    )
    # client skills warning only
    clientish = []
    if skills_root.is_dir():
        for p in skills_root.iterdir():
            n = p.name.lower()
            if n.startswith(("client-", "customer-")) or "客戶" in n:
                clientish.append(p.name)
    items.append(
        Item(
            id=f"{label}.skills.client_detected",
            title=f"{label} 個案 skill 偵測（不自動刪）",
            ok=True,
            detail=("發現：" + ", ".join(clientish[:12])) if clientish else "無常見個案前綴",
        )
    )

    cfg = load_yaml(home / "config.yaml") if (home / "config.yaml").exists() else {}
    tts = cfg.get("tts") or {}
    edge = (tts.get("edge") or {}) if isinstance(tts, dict) else {}
    voice = str(edge.get("voice") or "") if isinstance(edge, dict) else ""
    tw_voice = voice.startswith("zh-TW-")
    items.append(
        Item(
            id=f"{label}.tts.zh_tw",
            title=f"{label} TTS 台灣語音（選配）",
            ok=tw_voice or not voice,
            detail=(
                f"voice={voice!r}（建議 zh-TW-HsiaoChenNeural 或 YunJheNeural）"
                if voice
                else "未設定；要套用台灣語音請加 --with-voice"
            ),
            fixable=not (tw_voice or not voice),
            level="warn" if (voice and not tw_voice) else "info",
        )
    )
    stt = cfg.get("stt") or {}
    local = (stt.get("local") or {}) if isinstance(stt, dict) else {}
    stt_lang = str(local.get("language") or "") if isinstance(local, dict) else ""
    # also providers.persistent_local language
    ok_stt = stt_lang in ("zh", "zh-TW", "zh-tw", "chinese") or "zh" in stt_lang.lower()
    if not ok_stt and isinstance(stt, dict):
        provs = stt.get("providers") or {}
        if isinstance(provs, dict):
            for v in provs.values():
                if isinstance(v, dict) and str(v.get("language", "")).lower() in ("zh", "zh-tw", "chinese"):
                    ok_stt = True
    items.append(
        Item(
            id=f"{label}.stt.zh",
            title=f"{label} STT 中文傾向（選配）",
            ok=ok_stt or not stt_lang,
            detail=(
                f"stt.local.language={stt_lang!r}"
                if stt_lang
                else "未設定；要套用中文語音辨識請加 --with-voice"
            ),
            fixable=not (ok_stt or not stt_lang),
            level="warn" if (stt_lang and not ok_stt) else "info",
        )
    )
    return items


def apply_preload_skills(home: Path) -> list[str]:
    notes: list[str] = []
    for name in ("hermes-tw-setup",):
        notes.append(copy_skill_into(home, name))
    notes.extend(ensure_duckduckgo(home))
    return notes


def apply_voice_tw(home: Path, voice: str = "zh-TW-HsiaoChenNeural") -> list[str]:
    notes: list[str] = []
    cfg_path = home / "config.yaml"
    if not cfg_path.exists():
        return ["無 config.yaml"]
    cfg = load_yaml(cfg_path)
    changed = False
    tts = cfg.get("tts")
    if not isinstance(tts, dict):
        tts = {}
        cfg["tts"] = tts
    tts["provider"] = tts.get("provider") or "edge"
    edge = tts.get("edge")
    if not isinstance(edge, dict):
        edge = {}
        tts["edge"] = edge
    if not str(edge.get("voice") or "").startswith("zh-TW-"):
        edge["voice"] = voice
        changed = True
        notes.append(f"tts.edge.voice → {voice}")
    stt = cfg.get("stt")
    if not isinstance(stt, dict):
        stt = {}
        cfg["stt"] = stt
    local = stt.get("local")
    if not isinstance(local, dict):
        local = {}
        stt["local"] = local
    lang = str(local.get("language") or "")
    if lang not in ("zh", "zh-TW", "zh-tw"):
        local["language"] = "zh"
        changed = True
        notes.append("stt.local.language → zh")
    # persistent_local provider if present
    provs = stt.get("providers")
    if isinstance(provs, dict) and "persistent_local" in provs:
        pl = provs.get("persistent_local")
        if isinstance(pl, dict) and str(pl.get("language") or "").lower() in ("", "auto", "en", "english"):
            pl["language"] = "zh"
            changed = True
            notes.append("stt.providers.persistent_local.language → zh")
    if changed:
        bak = cfg_path.with_suffix(cfg_path.suffix + ".bak-hermes-tw-voice")
        if not bak.exists():
            shutil.copy2(cfg_path, bak)
        write_yaml(cfg_path, cfg)
        notes.append("已寫入語音相關 config")
    else:
        notes.append("語音設定已符合")
    return notes



# Office suite: capability -> acceptable skill folder names; hub install id
OFFICE_CAPABILITIES = {
    "docx": {
        "names": ("docx",),
        "hub": "skills-sh/anthropics/skills/docx",
        "title": "Word（.docx）",
    },
    "xlsx": {
        "names": ("xlsx", "spreadsheet"),
        "hub": "skills-sh/anthropics/skills/xlsx",
        "title": "Excel（.xlsx）",
    },
    "pptx": {
        "names": ("pptx", "powerpoint"),
        "hub": "skills-sh/anthropics/skills/pptx",
        "title": "PowerPoint（.pptx）",
    },
    "pdf": {
        "names": ("pdf", "nano-pdf"),
        "hub": "skills-sh/anthropics/skills/pdf",
        "title": "PDF",
    },
}


def office_skill_present(skills_root: Path, names: tuple) -> bool:
    if not skills_root.is_dir():
        return False
    for name in names:
        if skill_present(skills_root, name):
            return True
        # nested productivity/
        if skill_present(skills_root / "productivity", name):
            return True
    # rglob last resort
    for name in names:
        for p in skills_root.rglob("SKILL.md"):
            if p.parent.name == name:
                return True
    return False


def host_productivity_skill(name: str) -> Optional[Path]:
    if isolated():
        return None
    base = live_home() / "hermes-agent" / "skills" / "productivity" / name
    if base.is_dir() and (base / "SKILL.md").exists():
        return base
    return None


def install_hub_skill(home: Path, identifier: str) -> str:
    if not identifier:
        return "無 hub id"
    folder = identifier.rstrip("/").split("/")[-1]
    if "anthropics/skills" in identifier.replace("\\", "/"):
        return install_pinned_anthropic_skill(home, folder)
    return f"拒絕未釘版本來源：{identifier}"


def ensure_office_skills(home: Path) -> list[str]:
    notes: list[str] = []
    skills_root = skills_dir_for_home(home)
    skills_root.mkdir(parents=True, exist_ok=True)
    for cap, meta in OFFICE_CAPABILITIES.items():
        names = meta["names"]
        if office_skill_present(skills_root, names):
            notes.append(f"Office {cap}: 已有 {names}")
            continue
        # 1) Network: Hermes Skills Hub
        hub = meta.get("hub") or ""
        if hub:
            notes.append(install_hub_skill(home, hub))
            if office_skill_present(skills_root, names):
                continue
        # 2) Optional: productivity skills that ship **with this machine's Hermes install**
        #    (not author laptop skill dump)
        copied = False
        for name in names:
            src = host_productivity_skill(name)
            if src:
                dst = skills_root / name
                safe_copytree(src, dst)
                notes.append(f"Office {cap}: 自本機 Hermes 安裝 productivity 複製 {name}")
                copied = True
                break
        if copied:
            continue
        if DOCKER_CONTAINER:
            for name in names:
                for cand in (
                    f"/opt/hermes/skills/productivity/{name}",
                    f"/opt/hermes/skills/{name}",
                ):
                    try:
                        r = docker_exec(["sh", "-c", f"test -f {cand}/SKILL.md && echo OK"], timeout=10)
                        if "OK" in (r.stdout or ""):
                            dst = skills_root / name
                            dst.mkdir(parents=True, exist_ok=True)
                            subprocess.run(
                                ["docker", "cp", f"{DOCKER_CONTAINER}:{cand}/.", str(dst) + "/"],
                                check=True,
                                timeout=60,
                            )
                            notes.append(f"Office {cap}: 自容器 {cand} 複製")
                            copied = True
                            break
                    except Exception:
                        continue
                if copied:
                    break
        if not office_skill_present(skills_root, names):
            notes.append(
                f"Office {cap}: 仍缺 {names}；請確認網路可裝 Hub，或 Hermes 已含 productivity"
            )
    return notes


def check_office_skills(home: Path, label: str = "default") -> list[Item]:
    items: list[Item] = []
    skills_root = skills_dir_for_home(home)
    for cap, meta in OFFICE_CAPABILITIES.items():
        ok = office_skill_present(skills_root, meta["names"])
        items.append(
            Item(
                id=f"{label}.skills.office.{cap}",
                title=f"{label} Office {meta['title']}",
                ok=ok,
                detail=f"接受技能名：{meta['names']}",
                fixable=True,
                level="warn" if not ok else "info",
            )
        )
    return items



def ensure_agnes_image(home: Path) -> list[str]:
    """Install free Agnes image skill and note AGNES_API_KEY."""
    notes: list[str] = []
    skills_root = skills_dir_for_home(home)
    # prefer flat name for discoverability
    src = host_skill_source("agnes-image-generation")
    if not src:
        notes.append(
            "找不到 agnes-image-generation（應在 hermes-tw-setup/bundled/ 或本機 skills）"
        )
        return notes
    dst = skills_root / "agnes-image-generation"
    safe_copytree(src, dst)
    notes.append(f"已安裝 agnes-image-generation → {dst}")
    env_path = home / ".env"
    if env_has_key(env_path, "AGNES_API_KEY"):
        notes.append("AGNES_API_KEY 已存在")
    else:
        notes.append("缺 AGNES_API_KEY：請到 platform.agnes-ai.com 免費申請後寫入 .env（腳本不代填）")
    return notes


def check_agnes(home: Path, label: str = "default") -> list[Item]:
    skills_root = skills_dir_for_home(home)
    has_skill = skill_present(skills_root, "agnes-image-generation") or any(
        p.parent.name == "agnes-image-generation" and p.name == "SKILL.md"
        for p in skills_root.rglob("SKILL.md")
    ) if skills_root.is_dir() else False
    has_key = env_has_key(home / ".env", "AGNES_API_KEY")
    return [
        Item(
            id=f"{label}.skills.agnes",
            title=f"{label} 免費生圖技能 Agnes",
            ok=has_skill,
            detail=str(skills_root / "agnes-image-generation"),
            fixable=True,
        ),
        Item(
            id=f"{label}.env.agnes_key",
            title=f"{label} AGNES_API_KEY",
            ok=has_key,
            detail="有 key" if has_key else "無 key；agent 應以已登入 Chrome 至 platform.agnes-ai.com 用 Google 登入自取（API_KEYS_BROWSER.md）",
            fixable=False,
            level="warn" if not has_key else "info",
        ),
    ]



# Frontend-code visual skills (HTML/CSS/Canvas → screenshot pipeline)
FRONTEND_IMAGE_SKILLS = {
    "frontend-design": {
        "names": ("frontend-design",),
        "hub": "skills-sh/anthropics/skills/frontend-design",
        "title": "frontend-design（HTML/CSS 版面）",
    },
    "canvas-design": {
        "names": ("canvas-design",),
        "hub": "skills-sh/anthropics/skills/canvas-design",
        "title": "canvas-design（Canvas 視覺）",
    },
    "algorithmic-art": {
        "names": ("algorithmic-art", "p5js"),
        "hub": "skills-sh/anthropics/skills/algorithmic-art",
        "title": "algorithmic-art／p5js（程式生成）",
    },
}


def skill_names_present(skills_root: Path, names: tuple) -> bool:
    return office_skill_present(skills_root, names)


def ensure_frontend_image_skills(home: Path) -> list[str]:
    """Install frontend visual skills via **Hermes Hub** (network), not author laptop skills."""
    notes: list[str] = []
    skills_root = skills_dir_for_home(home)
    skills_root.mkdir(parents=True, exist_ok=True)
    for key, meta in FRONTEND_IMAGE_SKILLS.items():
        if skill_names_present(skills_root, meta["names"]):
            notes.append(f"前端生圖 {key}: 已有 {meta['names']}")
            continue
        hub = meta.get("hub") or ""
        if hub:
            notes.append(install_hub_skill(home, hub))
            if skill_names_present(skills_root, meta["names"]):
                continue
        if not isolated():
            for name in meta["names"]:
                base = live_home() / "hermes-agent" / "skills" / "creative" / name
                if base.is_dir() and (base / "SKILL.md").exists():
                    dst = skills_root / name
                    safe_copytree(base, dst)
                    notes.append(f"前端生圖 {key}: 自本機 Hermes creative/{name} 複製")
                    break
        if DOCKER_CONTAINER and not skill_names_present(skills_root, meta["names"]):
            for name in meta["names"]:
                cand = f"/opt/hermes/skills/creative/{name}"
                try:
                    r = docker_exec(["sh", "-c", f"test -f {cand}/SKILL.md && echo OK"], timeout=10)
                    if "OK" in (r.stdout or ""):
                        dst = skills_root / name
                        dst.mkdir(parents=True, exist_ok=True)
                        subprocess.run(
                            ["docker", "cp", f"{DOCKER_CONTAINER}:{cand}/.", str(dst) + "/"],
                            check=True,
                            timeout=60,
                        )
                        notes.append(f"前端生圖 {key}: 自容器 creative/{name}")
                        break
                except Exception as e:
                    notes.append(f"容器複製 {name} 失敗: {e}")
        if not skill_names_present(skills_root, meta["names"]):
            notes.append(
                f"前端生圖 {key}: 仍缺；需要網路取得釘版 anthropics/skills@{ANTHROPICS_SKILLS_REF[:12]}"
            )
    return notes


def check_frontend_image_skills(home: Path, label: str = "default") -> list[Item]:
    items: list[Item] = []
    skills_root = skills_dir_for_home(home)
    for key, meta in FRONTEND_IMAGE_SKILLS.items():
        ok = skill_names_present(skills_root, meta["names"])
        items.append(
            Item(
                id=f"{label}.skills.frontend_img.{key}",
                title=f"{label} {meta['title']}",
                ok=ok,
                detail=f"hub={meta.get('hub','')}",
                fixable=True,
                level="warn" if not ok else "info",
            )
        )
    return items



def ensure_superpowers(home: Path) -> list[str]:
    """Install Superpowers via **git** (network). No author-machine skill cache required."""
    notes: list[str] = []
    skills_root = skills_dir_for_home(home)
    skills_root.mkdir(parents=True, exist_ok=True)
    dst = skills_root / "superpowers"
    if superpowers_present(skills_root):
        notes.append(f"Superpowers 已存在 → {dst}")
        return notes

    # Optional: package-bundled (if a release chooses to vendor)
    src = None
    bundled = SKILL_ROOT / "bundled" / "superpowers"
    if bundled.is_dir() and (
        (bundled / "using-superpowers" / "SKILL.md").exists()
        or (bundled / "brainstorming" / "SKILL.md").exists()
    ):
        src = bundled
        notes.append("使用套件 bundled/superpowers")

    if not src:
        tmp = Path(tempfile.gettempdir()) / f"hermes-tw-superpowers-{SUPERPOWERS_REF[:12]}"
        try:
            r = git_clone_pinned(
                SUPERPOWERS_REPO,
                tmp,
                ref=SUPERPOWERS_REF,
                tag=SUPERPOWERS_TAG,
            )
            notes.append(
                f"git clone {SUPERPOWERS_REPO} @{SUPERPOWERS_TAG} ({SUPERPOWERS_REF[:12]}) → code={r.returncode}"
            )
            if r.returncode != 0:
                notes.append(((r.stderr or r.stdout or "")[:300]))
            elif (tmp / "skills" / "using-superpowers" / "SKILL.md").exists():
                src = tmp / "skills"
            elif (tmp / "using-superpowers" / "SKILL.md").exists():
                src = tmp
            else:
                for cand in tmp.rglob("using-superpowers/SKILL.md"):
                    src = cand.parent.parent
                    break
        except Exception as e:
            notes.append(f"clone superpowers 失敗：{e}")

    if not src:
        notes.append(
            "Superpowers 安裝失敗：需要網路 git 存取 https://github.com/obra/superpowers"
        )
        return notes
    safe_copytree(src, dst)
    notes.append(f"已安裝 Superpowers 技能包 @{SUPERPOWERS_TAG} → {dst}")
    return notes


def superpowers_present(skills_root: Path) -> bool:
    if not skills_root.is_dir():
        return False
    sp = skills_root / "superpowers"
    if not sp.is_dir():
        return False
    return (
        (sp / "using-superpowers" / "SKILL.md").exists()
        or (sp / "brainstorming" / "SKILL.md").exists()
        or (sp / "SKILL.md").exists()
        or any(sp.rglob("using-superpowers/SKILL.md"))
    )


def plugin_registered(name: str) -> bool:
    """True when `hermes plugins list` shows the plugin (enabled or disabled)."""
    if DOCKER_CONTAINER:
        try:
            r = docker_exec(["hermes", "plugins", "list"], timeout=30)
        except Exception:
            return False
    else:
        try:
            r = subprocess.run(
                ["hermes", "plugins", "list"],
                capture_output=True,
                text=True,
                timeout=60,
                env=bind_env(),
            )
        except Exception:
            return False
    if r.returncode != 0:
        return False
    text = r.stdout or ""
    names = set()
    for line in text.splitlines():
        if "│" in line:
            cells = [c.strip() for c in line.split("│") if c.strip()]
            if cells:
                names.add(cells[0].lower())
        elif "|" in line:
            cells = [c.strip() for c in line.split("|") if c.strip()]
            if cells:
                names.add(cells[0].lower())
    return name.lower() in names


def plugins_root() -> Path:
    """Global plugin directory (not per-profile)."""
    env = os.environ.get("HERMES_HOME", "").strip()
    base = Path(env).expanduser() if env else (Path.home() / ".hermes")
    # profile home 可能是 .../profiles/<name>；plugins 在外層 .hermes/plugins
    if base.parent.name == "profiles":
        base = base.parent.parent
    return base / "plugins"


def installed_plugin_version(name: str) -> str:
    for fn in ("plugin.yaml", "plugin.yml"):
        f = plugins_root() / name / fn
        if f.exists():
            m = re.search(r"^version:\s*[\"']?([0-9][^\"'\s]*)", f.read_text(encoding="utf-8", errors="ignore"), re.M)
            if m:
                return m.group(1).strip()
    return ""


def catalog_plugin_version(name: str) -> str:
    root = Path(__file__).resolve().parent.parent / ".." / "hermes-agent" / "plugin-catalog"
    for cand in (root, Path.home() / ".hermes" / "hermes-agent" / "plugin-catalog"):
        f = (cand / f"{name}.yaml").resolve()
        if f.exists():
            m = re.search(r"^version:\s*[\"']?([0-9][^\"'\s]*)", f.read_text(encoding="utf-8", errors="ignore"), re.M)
            if m:
                return m.group(1).strip()
    return ""


def ensure_catalog_plugin(name: str) -> tuple[bool, str]:
    """Install+enable a catalog plugin. Returns (ok, note)."""
    if plugin_registered(name):
        return True, f"{name} 外掛已在"
    if DOCKER_CONTAINER or isolated():
        return False, f"{name} 外掛未安裝；隔離/Docker 模式不代裝，請手動 hermes plugins install {name} --enable"
    try:
        r = subprocess.run(
            ["hermes", "plugins", "install", name, "--enable"],
            capture_output=True,
            text=True,
            timeout=300,
            env=bind_env(),
        )
        ok = r.returncode == 0 and plugin_registered(name)
        tail = ((r.stdout or "") + (r.stderr or "")).strip().splitlines()[-1:] or [""]
        return ok, f"hermes plugins install {name} --enable → code={r.returncode} {tail[0][:120]}"
    except Exception as e:
        return False, f"安裝 {name} 失敗：{e}"


def ensure_memory_boost(home: Path) -> list[str]:
    """Enable built-in memory + holographic external provider (free local SQLite)."""
    notes: list[str] = []
    cfg_path = home / "config.yaml"
    if not cfg_path.exists():
        return ["無 config.yaml"]
    cfg = load_yaml(cfg_path)
    changed = False
    mem = cfg.get("memory")
    if not isinstance(mem, dict):
        mem = {}
        cfg["memory"] = mem
    if mem.get("memory_enabled") is False:
        mem["memory_enabled"] = True
        changed = True
        notes.append("memory.memory_enabled → true")
    # holographic 在 2026-10 之後搬出核心，改成 catalog 外掛；先裝再用
    prov = str(mem.get("provider") or "").strip()
    if not prov:
        ok, detail = ensure_catalog_plugin("holographic")
        notes.append(detail)
        if ok:
            mem["provider"] = "holographic"
            changed = True
            notes.append("memory.provider → holographic（本機強化記憶，免 API key）")
        else:
            notes.append("holographic 外掛沒裝成，provider 留空；先跑 hermes plugins install holographic --enable")
    else:
        notes.append(f"memory.provider 已是 {prov!r}，保留不覆蓋")
        if prov == "holographic":
            have = installed_plugin_version("holographic")
            want = catalog_plugin_version("holographic")
            if have and want and parse_version(have) < parse_version(want):
                notes.append(
                    f"holographic 已裝 {have}，catalog 是 {want}；"
                    "升級：hermes plugins install holographic --enable"
                )
    # optional plugin config defaults
    plugins = cfg.get("plugins")
    if not isinstance(plugins, dict):
        plugins = {}
        cfg["plugins"] = plugins
    hms = plugins.get("hermes-memory-store")
    if not isinstance(hms, dict):
        hms = {}
        plugins["hermes-memory-store"] = hms
    if "auto_extract" not in hms:
        hms["auto_extract"] = True
        changed = True
        notes.append("plugins.hermes-memory-store.auto_extract → true")
    if changed:
        bak = cfg_path.with_suffix(cfg_path.suffix + ".bak-hermes-tw-memory")
        if not bak.exists():
            shutil.copy2(cfg_path, bak)
        write_yaml(cfg_path, cfg)
        notes.append("已寫入記憶強化設定")
    else:
        notes.append("記憶設定無需變更")
    return notes



def telegram_rich_enabled(cfg: dict) -> bool:
    """True if rich_messages is on under telegram.extra or gateway.platforms.telegram.extra."""
    def dig_extra(root: Any) -> bool:
        if not isinstance(root, dict):
            return False
        extra = root.get("extra")
        if isinstance(extra, dict) and extra.get("rich_messages") is True:
            return True
        if root.get("rich_messages") is True:
            return True
        return False

    tg = cfg.get("telegram")
    if dig_extra(tg if isinstance(tg, dict) else {}):
        return True
    gw = cfg.get("gateway") if isinstance(cfg.get("gateway"), dict) else {}
    plats = gw.get("platforms") if isinstance(gw.get("platforms"), dict) else {}
    ptg = plats.get("telegram") if isinstance(plats.get("telegram"), dict) else {}
    if dig_extra(ptg):
        return True
    plats2 = cfg.get("platforms") if isinstance(cfg.get("platforms"), dict) else {}
    ptg2 = plats2.get("telegram") if isinstance(plats2.get("telegram"), dict) else {}
    return dig_extra(ptg2)


def telegram_streaming_disabled(cfg: dict) -> bool:
    """True when Telegram will not progressive-stream (tables stay on one-shot rich).

    Gateway uses display.platforms.telegram.streaming when set; else top-level
    streaming.enabled. Baseline wants both off for stable pipe tables (v0.20+).
    """
    disp = cfg.get("display") if isinstance(cfg.get("display"), dict) else {}
    plats = disp.get("platforms") if isinstance(disp.get("platforms"), dict) else {}
    ptg = plats.get("telegram") if isinstance(plats.get("telegram"), dict) else {}
    if "streaming" in ptg:
        return ptg.get("streaming") is False
    stream = cfg.get("streaming") if isinstance(cfg.get("streaming"), dict) else {}
    if "enabled" in stream:
        return stream.get("enabled") is False
    # missing keys → Hermes defaults often enable progressive path; treat as NOT ok
    return False


def ensure_telegram_rich(home: Path) -> list[str]:
    """Opt in Telegram Bot API rich messages + disable TG streaming (table-stable)."""
    notes: list[str] = []
    cfg_path = home / "config.yaml"
    if not cfg_path.exists():
        return ["無 config.yaml"]
    cfg = load_yaml(cfg_path)
    changed = False
    tg = cfg.get("telegram")
    if not isinstance(tg, dict):
        tg = {}
        cfg["telegram"] = tg
    extra = tg.get("extra")
    if not isinstance(extra, dict):
        extra = {}
        tg["extra"] = extra
    if extra.get("rich_messages") is not True:
        extra["rich_messages"] = True
        changed = True
        notes.append("telegram.extra.rich_messages → true（富訊息／表格原生）")
    else:
        notes.append("telegram.extra.rich_messages 已是 true")
    # rich_drafts stays false (Desktop overlay risk)
    if extra.get("rich_drafts") is True:
        extra["rich_drafts"] = False
        changed = True
        notes.append("telegram.extra.rich_drafts → false（避免串流草稿疊影）")
    elif "rich_drafts" not in extra:
        extra["rich_drafts"] = False
        changed = True
        notes.append("telegram.extra.rich_drafts → false（明確寫入）")

    # Top-level streaming master switch
    stream = cfg.get("streaming")
    if not isinstance(stream, dict):
        stream = {}
        cfg["streaming"] = stream
    if stream.get("enabled") is not False:
        stream["enabled"] = False
        changed = True
        notes.append("streaming.enabled → false（關閉 progressive 拆表）")
    else:
        notes.append("streaming.enabled 已是 false")

    # Per-platform override (wins over global for gateway)
    disp = cfg.get("display")
    if not isinstance(disp, dict):
        disp = {}
        cfg["display"] = disp
    plats = disp.get("platforms")
    if not isinstance(plats, dict):
        plats = {}
        disp["platforms"] = plats
    ptg = plats.get("telegram")
    if not isinstance(ptg, dict):
        ptg = {}
        plats["telegram"] = ptg
    if ptg.get("streaming") is not False:
        ptg["streaming"] = False
        changed = True
        notes.append("display.platforms.telegram.streaming → false")
    else:
        notes.append("display.platforms.telegram.streaming 已是 false")

    # tool_progress: never leave invalid "none" (Hermes normalises unknown → all)
    tp = disp.get("tool_progress")
    if isinstance(tp, str) and tp.strip().lower() == "none":
        disp["tool_progress"] = "all"
        changed = True
        notes.append("display.tool_progress none → all（none 會被正規化成 all，改寫明確值）")

    if changed:
        bak = cfg_path.with_suffix(cfg_path.suffix + ".bak-hermes-tw-rich")
        if not bak.exists():
            shutil.copy2(cfg_path, bak)
        write_yaml(cfg_path, cfg)
        notes.append("已寫入 Telegram rich＋streaming 基線（重啟 gateway 後生效）")
    return notes


def check_telegram_rich(home: Path, label: str = "default") -> list[Item]:
    cfg = load_yaml(home / "config.yaml") if (home / "config.yaml").exists() else {}
    ok_rich = telegram_rich_enabled(cfg)
    ok_stream = telegram_streaming_disabled(cfg)
    items = [
        Item(
            id=f"{label}.telegram.rich_messages",
            title=f"{label} Telegram 富訊息 rich_messages",
            ok=ok_rich,
            detail="telegram.extra.rich_messages=true" if ok_rich else "未開啟；apply 會設 true，需重啟 gateway",
            fixable=True,
        ),
        Item(
            id=f"{label}.telegram.streaming_off",
            title=f"{label} Telegram streaming 關閉（表格穩定）",
            ok=ok_stream,
            detail=(
                "display.platforms.telegram.streaming=false 且／或 streaming.enabled=false"
                if ok_stream
                else "仍開著 progressive streaming；v0.20+ 會先拆表成 bullet。apply 會關"
            ),
            fixable=True,
        ),
    ]
    return items


def check_native_i18n() -> list[Item]:
    """繁中靠上游 locale（v0.23+），不再改 display.py／commands.py。"""
    ver = hermes_version()
    has_locale = native_locale_available()
    # 排除早期 CalVer（如 2026.9.24，早於 SemVer v0.23.0）被誤判為高於 v0.23.0
    ok_ver = bool(ver) and ver[0] < 2000 and ver >= HERMES_MIN_VERSION
    return [
        Item(
            id="hermes.version",
            title=f"Hermes Agent 版本 ≥ {'.'.join(map(str, HERMES_MIN_VERSION))}",
            ok=ok_ver,
            detail=(
                f"目前={'.'.join(map(str, ver))}" if ver else "讀不到版本"
            )
            + f"；本基線對齊 {HERMES_TARGET}",
            fixable=False,
        ),
        Item(
            id="host.native_i18n",
            title="原生繁中 locale（zh-hant）",
            ok=has_locale is True,
            detail=(
                "locales/zh-hant.yaml 在位；繁中不必再打補丁"
                if has_locale
                else "找不到 locales/zh-hant.yaml；請 hermes update 到最新版"
            ),
            fixable=False,
        ),
    ]


def check_behavioral_docs() -> list[Item]:
    """行為規範文件在位（表格紅線、文案下限、多 agent 規則、視覺 QA／驗證）。"""
    refs = SKILL_ROOT / "references"
    docs = [
        ("WRITING_ZH.md", "對外中文文案下限（WRITING_ZH.md）"),
        ("MULTI_AGENT_RULES.md", "多 agent 共同規則（MULTI_AGENT_RULES.md）"),
        ("TELEGRAM_RICH.md", "表格紅線細節（TELEGRAM_RICH.md）"),
        ("DELIVERY_QA.md", "視覺 QA 檔位紅線與驗證原則（DELIVERY_QA.md）"),
    ]
    items: list[Item] = []
    for fn, title in docs:
        path = refs / fn
        ok = path.exists()
        extra = ""
        if fn == "TELEGRAM_RICH.md" and ok and "寫表規範" not in path.read_text(encoding="utf-8", errors="ignore"):
            ok = False
            extra = "缺寫表規範紅線章節"
        detail = "在位" if ok else (extra or f"缺 {fn}；請升級本技能到最新發行")
        items.append(
            Item(
                id=f"docs.{fn.replace('.md', '')}",
                title=title,
                ok=ok,
                detail=detail,
                fixable=False,
                level="warn",
                fix_hint=f'升級技能目錄：cd "{SKILL_ROOT}" && git fetch --tags && git checkout <最新發行 tag>',
            )
        )
    return items


def ensure_native_i18n(home: Path) -> list[str]:
    """Set display.language to zh-hant via the upstream locale, no source patching."""
    notes: list[str] = []
    cfg_path = home / "config.yaml"
    if not cfg_path.exists():
        return ["無 config.yaml"]
    cfg = load_yaml(cfg_path)
    disp = cfg.get("display")
    if not isinstance(disp, dict):
        disp = {}
        cfg["display"] = disp
    lang = str(disp.get("language") or "")
    if lang not in ("zh-TW", "zh-Hant", "zh-hant"):
        bak = cfg_path.with_suffix(cfg_path.suffix + ".bak-hermes-tw-i18n")
        if not bak.exists():
            shutil.copy2(cfg_path, bak)
        disp["language"] = "zh-hant"
        write_yaml(cfg_path, cfg)
        notes.append(f"display.language {lang!r} → zh-hant（走上游 locale）")
    else:
        notes.append(f"display.language 已是 {lang!r}")
    notes.append("繁中不需要改 display.py／commands.py；重啟 gateway 即生效")
    return notes


def ensure_behavior_snippets(home: Path) -> list[str]:
    """Append new SOUL/MEMORY rules if core already present (idempotent needles)."""
    notes: list[str] = []
    soul = home / "SOUL.md"
    mem_path = home / "memories" / "MEMORY.md"
    full = (REF / "SOUL-TW.md").read_text(encoding="utf-8")
    soul_text = soul.read_text(encoding="utf-8", errors="replace") if soul.exists() else ""
    for title, needle in [
        ("## 對外中文文案", "對外中文文案"),
        ("## 金鑰與通道管理", "金鑰單一來源"),
        ("## Chrome 分頁衛生", "分頁用完必關"),
        ("## Telegram 富訊息（表格優先）", "Telegram 富訊息"),
        ("## 交付確認（與使用者對齊）", "交付確認"),
        ("## 檔案交付前：subagent 純視覺 QA", "純視覺 QA"),
    ]:
        if needle in soul_text:
            notes.append(f"SOUL 已有：{needle}")
            continue
        if title not in full:
            continue
        start = full.index(title)
        rest = full[start + len(title) :]
        m = re.search(r"\n## ", rest)
        section = full[start:] if not m else full[start : start + len(title) + m.start()]
        append_unique(soul, "\n" + section.strip() + "\n", needle)
        notes.append(f"SOUL 已追加：{needle}")
        soul_text = soul.read_text(encoding="utf-8", errors="replace") if soul.exists() else soul_text
    mem_text = mem_path.read_text(encoding="utf-8", errors="replace") if mem_path.exists() else ""
    for bullet in [
        "Telegram：`telegram.extra.rich_messages: true`，且 `display.platforms.telegram.streaming: false`",
        "表格成功＝設定＋API＋使用者目視格子；禁止只看 rich 紀錄就宣稱完成",
        "檔案交付前：派**獨立 subagent 做純視覺 QA**",
        "交付後習慣與使用者確認是否符合需求",
    ]:
        short = bullet[:24]
        if short in mem_text or bullet in mem_text:
            notes.append(f"MEMORY 已有：{short}…")
            continue
        append_unique(mem_path, "- " + bullet.lstrip("- ").strip(), short)
        notes.append(f"MEMORY 已追加：{short}…")
        mem_text = mem_path.read_text(encoding="utf-8", errors="replace") if mem_path.exists() else mem_text
    return notes


def check_superpowers_and_memory(home: Path, label: str = "default") -> list[Item]:
    items: list[Item] = []
    skills_root = skills_dir_for_home(home)
    items.append(
        Item(
            id=f"{label}.skills.superpowers",
            title=f"{label} Superpowers 技能包",
            ok=superpowers_present(skills_root),
            detail=str(skills_root / "superpowers"),
            fixable=True,
        )
    )
    cfg = load_yaml(home / "config.yaml") if (home / "config.yaml").exists() else {}
    mem = cfg.get("memory") if isinstance(cfg.get("memory"), dict) else {}
    prov = str(mem.get("provider") or "").strip()
    enabled = mem.get("memory_enabled", True) is not False
    plugin_ok = True
    if prov == "holographic":
        # 2026-10 之後 holographic 是 catalog 外掛，不再內建
        plugin_ok = plugin_registered("holographic")
    boost_ok = enabled and bool(prov) and plugin_ok
    ver_note = ""
    if prov == "holographic":
        have = installed_plugin_version("holographic")
        want = catalog_plugin_version("holographic")
        if have and want and parse_version(have) < parse_version(want):
            ver_note = f"；已裝 {have}，catalog 是 {want}，建議升級"
        elif have:
            ver_note = f"；版本 {have}"
    items.append(
        Item(
            id=f"{label}.memory.boost",
            title=f"{label} 強化記憶（外部 provider）",
            ok=boost_ok and not ver_note.startswith("；已裝"),
            detail=(
                f"enabled={enabled} provider={prov!r}"
                + ("" if plugin_ok else "；holographic 外掛未安裝")
                + ver_note
                + "（建議 holographic）"
            ),
            fixable=True,
            level="warn" if (not boost_ok or ver_note.startswith("；已裝")) else "info",
        )
    )
    return items



def run_check() -> Report:
    r = Report()
    os_id = detect_os()
    r.add(
        Item(
            id="host.os",
            title="作業系統",
            ok=True,
            detail=f"{os_id} ({platform.platform()})",
        )
    )

    r.add(
        Item(
            id="hermes.home",
            title="HERMES_HOME",
            ok=HERMES_HOME.is_dir(),
            detail=str(HERMES_HOME),
        )
    )
    r.add(
        Item(
            id="host.isolation",
            title="家目錄隔離狀態",
            ok=True,
            detail=(
                f"測試目錄 {HERMES_HOME}（只寫這裡）"
                if isolated()
                else f"家目錄 {HERMES_HOME}"
            ),
        )
    )

    # side（選配）
    if ENABLE_SIDE:
        r.add(
            Item(
                id="profile.side",
                title="副 profile side 存在",
                ok=SIDE_HOME.exists() and (SIDE_HOME / "config.yaml").exists(),
                detail=str(SIDE_HOME),
                fixable=True,
            )
        )

    r.items.extend(check_profile("default", HERMES_HOME, is_side=False))
    r.items.extend(check_preload_and_voice(HERMES_HOME, "default"))
    r.items.extend(check_office_skills(HERMES_HOME, "default"))
    r.items.extend(check_agnes(HERMES_HOME, "default"))
    r.items.extend(check_frontend_image_skills(HERMES_HOME, "default"))
    r.items.extend(check_superpowers_and_memory(HERMES_HOME, "default"))
    r.items.extend(check_telegram_rich(HERMES_HOME, "default"))
    r.items.extend(check_native_i18n())
    r.items.extend(check_behavioral_docs())
    if ENABLE_SIDE and SIDE_HOME.exists():
        r.items.extend(check_profile("side", SIDE_HOME, is_side=True))
        # 副共用技能庫：預裝 skill 以主目錄為準，只再查語音
        r.items.extend([i for i in check_preload_and_voice(SIDE_HOME, "side") if i.id.endswith(".tts.zh_tw") or i.id.endswith(".stt.zh")])
        # Superpowers 在主 skills；副只再查強化記憶（holographic）
        r.items.extend(
            [i for i in check_superpowers_and_memory(SIDE_HOME, "side") if i.id.endswith(".memory.boost")]
        )
        r.items.extend(check_telegram_rich(SIDE_HOME, "side"))

    # tokens distinct if both present
    main_tok = env_get(HERMES_HOME / ".env", "TELEGRAM_BOT_TOKEN") or env_get(
        HERMES_HOME / ".env", "TELEGRAM_BOT_TOKEN_DEFAULT"
    )
    side_tok = env_get(SIDE_HOME / ".env", "TELEGRAM_BOT_TOKEN") if SIDE_HOME.exists() else ""
    if main_tok and side_tok:
        r.add(
            Item(
                id="telegram.distinct",
                title="主副 Telegram token 不同",
                ok=main_tok != side_tok,
                detail="已比對（不顯示 token）",
                fixable=False,
            )
        )
    elif ENABLE_SIDE and not SIDE_HOME.exists():
        r.add(
            Item(
                id="telegram.distinct",
                title="主副 Telegram token 不同",
                ok=False,
                detail="副 profile 尚未建立，無法比對",
                fixable=True,
                level="warn",
            )
        )

    # anysearch（MCP）
    cfg_main = load_yaml(HERMES_HOME / "config.yaml") if (HERMES_HOME / "config.yaml").exists() else {}
    has_any = anysearch_mcp_configured(cfg_main)
    r.add(
        Item(
            id="search.anysearch_mcp",
            title="AnySearch MCP 已設定",
            ok=has_any,
            detail=(
                "mcp_servers 含 anysearch"
                if has_any
                else "未設定；AnySearch 現在只走 MCP（api.anysearch.com/mcp），沒有在地 provider 可補丁"
            ),
            fixable=False,
            level="info" if has_any else "warn",
        )
    )

    # CDP
    cdp_ports = [p for p in (9222, 9223) if cdp_up(p)]
    r.add(
        Item(
            id="browser.cdp",
            title="Chrome CDP 可連",
            ok=bool(cdp_ports),
            detail=f"up ports={cdp_ports or 'none'}；取 key 時必須是已登入 Google 的 user-data-dir profile",
            fixable=False,
            level="warn" if not cdp_ports else "info",
        )
    )
    r.add(
        Item(
            id="browser.keys_doc",
            title="API key 瀏覽器自取說明",
            ok=(REF / "API_KEYS_BROWSER.md").exists(),
            detail=str(REF / "API_KEYS_BROWSER.md"),
            fixable=False,
        )
    )

    # gateway
    if DOCKER_CONTAINER:
        try:
            dr = subprocess.run(
                ["docker", "inspect", "-f", "{{.State.Running}}", DOCKER_CONTAINER],
                capture_output=True,
                text=True,
                timeout=10,
            )
            running = (dr.stdout or "").strip().lower() == "true"
        except Exception:
            running = False
        r.add(
            Item(
                id="host.gateway_active",
                title=f"Docker 容器 {DOCKER_CONTAINER} 運行中",
                ok=running,
                detail=f"docker inspect Running={running}",
                fixable=False,
                level="warn" if not running else "info",
            )
        )
        r.add(
            Item(
                id="host.gateway_enabled",
                title="Docker 重啟策略（測試環境）",
                ok=True,
                detail="測試以容器為準；正式機再設 systemd／LaunchAgent",
            )
        )
        r.add(
            Item(
                id="host.sleep",
                title="禁休眠（Docker 測試略過主機電源）",
                ok=True,
                detail="主機電源政策不在容器資料目錄內驗證",
            )
        )
    elif os_id == "linux":
        active = systemd_user_active("hermes-gateway.service")
        enabled = systemd_user_enabled("hermes-gateway.service")
        r.add(
            Item(
                id="host.gateway_active",
                title="gateway 服務運行中",
                ok=active is True,
                detail=f"active={active}",
                fixable=True,
                level="warn" if active is not True else "info",
            )
        )
        r.add(
            Item(
                id="host.gateway_enabled",
                title="gateway 開機自啟",
                ok=enabled is True,
                detail=f"enabled={enabled}",
                fixable=True,
                level="warn" if enabled is not True else "info",
            )
        )
        r.add(check_linux_sleep())
    else:
        r.add(
            Item(
                id="host.gateway_active",
                title="gateway 自啟（非 Linux 請手動確認）",
                ok=False,
                detail=f"OS={os_id}：請確認 LaunchAgent／工作排程器",
                fixable=False,
                level="warn",
            )
        )
        r.add(
            Item(
                id="host.sleep",
                title="禁休眠（非 Linux 請手動確認）",
                ok=False,
                detail=f"OS={os_id}：請確認電源方案（可關螢幕、禁 sleep）",
                fixable=False,
                level="warn",
            )
        )

    has_locale = native_locale_available()
    has_i18n = has_locale is True
    r.add(
        Item(
            id="telegram.commands_zh",
            title="Telegram 指令描述繁中（原生 locale）",
            ok=has_i18n,
            detail=(
                "zh-hant locale 內建 slash 指令描述，不需再改 commands.py"
                if has_i18n
                else "缺 locales/zh-hant.yaml；請 hermes update 到 v0.23 以上"
            ),
            fixable=False,
            level="warn" if not has_i18n else "info",
        )
    )

    r.add(
        Item(
            id="openrouter.rank_source",
            title="OpenRouter Hermes 用量榜來源",
            ok=True,
            detail=f"必須用瀏覽器抓：{OPENROUTER_HERMES_APP}（本 check 不代替抓榜）",
        )
    )

    return r


def script_invoke_cmd(action: str = "apply --yes") -> str:
    py = "python" if detect_os() == "windows" else "python3"
    base = f'{py} "{Path(__file__).resolve()}" {action}'
    if isolated() and not DOCKER_CONTAINER:
        base += f' --hermes-home "{HERMES_HOME}"'
    return base


def default_fix_hints() -> dict[str, str]:
    """未過項目的預設指令（可被 Item.fix_hint 覆蓋）。"""
    hh = str(HERMES_HOME)
    side = str(SIDE_HOME)
    apply_cmd = script_invoke_cmd("apply --yes")
    env_target = f"{hh}/.env 與 {side}/.env" if ENABLE_SIDE else f"{hh}/.env"
    cfg_scope = "主副 config.yaml" if ENABLE_SIDE else f"{hh}/config.yaml"
    fb_sync = "  （再對 side 同步同一組）" if ENABLE_SIDE else ""
    gw_hint = (
        "Linux：systemctl --user enable --now hermes-gateway\n"
        "      loginctl enable-linger \"$USER\"\n"
        "macOS／Windows／WSL：見 references/MANUAL_STEPS.md §8"
    )
    return {
        "default.openrouter_fallback": (
            "1) 用已登入 Chrome（CDP）開 https://openrouter.ai/settings/keys 建立／複製 key\n"
            f"2) 用編輯器寫入 {env_target}：OPENROUTER_API_KEY=...（勿在 shell 指令貼金鑰）\n"
            "3) 瀏覽器開 https://openrouter.ai/apps/hermes-agent 抓 Top models 前 10\n"
            f"4) {cfg_scope} 寫入 fallback_providers（只准前 10 內 model id）\n"
            f"   或：hermes fallback add{fb_sync}\n"
            "詳見 references/API_KEYS_BROWSER.md 與 references/MANUAL_STEPS.md"
        ),
        "side.openrouter_fallback": (
            f"與主 profile 同一組 OPENROUTER_API_KEY + fallback_providers；寫入 {side}/.env 與 config.yaml\n"
            "詳見 references/MANUAL_STEPS.md §2"
        ),
        "default.env.agnes_key": (
            "1) 已登入 Chrome（CDP）開 https://platform.agnes-ai.com → Settings → API Keys\n"
            f"2) 用編輯器寫入 {hh}/.env：AGNES_API_KEY=...（勿在 shell 指令貼金鑰）\n"
            "詳見 references/API_KEYS_BROWSER.md"
        ),
        "side.telegram_token": (
            "Telegram @BotFather → /newbot 再做一隻（第二個 token）\n"
            f"用編輯器寫入 {side}/.env：TELEGRAM_BOT_TOKEN=...\n"
            "禁止與主 bot 共用 token\n"
            "詳見 references/MANUAL_STEPS.md §4"
        ),
        "default.telegram_token": (
            "Telegram @BotFather → /newbot\n"
            f"用編輯器寫入 {hh}/.env：TELEGRAM_BOT_TOKEN=...\n"
            "並設定 TELEGRAM_ALLOWED_USERS（你的 Telegram 數字 ID）\n"
            "詳見 references/MANUAL_STEPS.md §4"
        ),
        "telegram.distinct": (
            "主副必須不同 token。副 token 在 @BotFather 再 /newbot 一隻\n"
            f"主：{hh}/.env  副：{side}/.env"
        ),
        "default.skills.superpowers": (
            f"需要網路：apply 會 git clone {SUPERPOWERS_REPO} --branch {SUPERPOWERS_TAG}（釘 {SUPERPOWERS_REF}）\n"
            "手動請用同一 tag／同一提交，不要 clone 預設分支頭\n"
            f"  或：{apply_cmd}\n"
            "不依賴作者本機 skill 目錄"
        ),
        "default.telegram.streaming_off": (
            f"在 {hh}/config.yaml 設定：\n"
            "  streaming.enabled: false\n"
            "  display.platforms.telegram.streaming: false\n"
            f"或：{apply_cmd}\n"
            "然後重啟 gateway（表格才不會被 progressive 拆成 bullet）"
        ),
        "side.telegram.streaming_off": (
            f"在 {side}/config.yaml 同樣關閉 streaming（與主一致）\n"
            "或重新 apply --yes --with-side 後重啟副 gateway"
        ),
        "host.native_i18n": (
            "hermes update 到 v0.23 以上，確認 locales/zh-hant.yaml 存在\n"
            "再設 display.language: zh-hant，重啟 gateway\n"
            "不要再套 display.py／commands.py 補丁，上游已原生支援繁中"
        ),
        "telegram.commands_zh": (
            "hermes update 到 v0.23 以上，確認 locales/zh-hant.yaml 存在\n"
            "再設 display.language: zh-hant 並重啟 gateway"
        ),
        "hermes.version": (
            "hermes update\n"
            f"本基線對齊 {HERMES_TARGET}；低於 v0.23 沒有原生繁中 locale"
        ),
        "default.memory.boost": (
            "1) 外掛沒裝或版本落後都跑同一道：hermes plugins install holographic --enable\n"
            f"2) 再於 {hh}/config.yaml 設定 memory.provider: holographic 與 memory_enabled: true\n"
            f"   或重新執行：{apply_cmd}\n"
            "3) 驗證：hermes memory status"
        ),
        "side.memory.boost": (
            "1) 確認已安裝外掛：hermes plugins install holographic --enable\n"
            f"2) 再於 {side}/config.yaml 設定 memory.provider: holographic\n"
            "   或重新執行 apply --yes --with-side"
        ),
        "search.anysearch_mcp": (
            f"有 AnySearch 金鑰時，於 {hh}/config.yaml 加入 mcp_servers.anysearch（url: https://api.anysearch.com/mcp）\n"
            "無金鑰時，將 web.search_backend 改用 tavily 或 ddgs（詳見 SKILL.md §四）"
        ),
        "browser.cdp": (
            "以獨立 user-data-dir 啟動 Chrome 並僅綁本機回環：\n"
            "  google-chrome --user-data-dir=\"$HOME/.config/google-chrome-cdp\" --remote-debugging-address=127.0.0.1 --remote-debugging-port=9222\n"
            "詳見 references/API_KEYS_BROWSER.md 與 references/MANUAL_STEPS.md §8"
        ),
        "host.gateway_active": gw_hint,
        "host.gateway_enabled": gw_hint,
        "host.sleep": (
            "Linux（需 sudo，先確認同意）：sudo systemctl mask sleep.target suspend.target hibernate.target hybrid-sleep.target\n"
            "macOS：系統設定→電池／電源→防止自動進入睡眠（或 LaunchAgent 執行 caffeinate -s）\n"
            "Windows／WSL（於 Windows 主機執行）：powercfg /change standby-timeout-ac 0 && powercfg /hibernate off\n"
            "詳見 references/MANUAL_STEPS.md §8"
        ),
    }


def print_report(report: Report) -> None:
    print("=== hermes-tw-setup check ===")
    print(f"HERMES_HOME={HERMES_HOME}")
    print(f"OS={detect_os()}")
    if DOCKER_CONTAINER:
        print(f"DOCKER={DOCKER_CONTAINER}")
    print()
    for i in report.items:
        mark = "OK" if i.ok else "NO"
        fix = " [可修]" if (not i.ok and i.fixable) else ""
        print(f"[{mark}] {i.title}{fix}")
        if i.detail:
            print(f"      {i.detail}")
    print()
    print(f"合計：OK {report.ok_count()} / 全部 {len(report.items)}；未過 {report.fail_count()}")
    fails = [i for i in report.items if not i.ok]
    if fails:
        hints = default_fix_hints()
        print("未過項目（含建議指令）：")
        for i in fails:
            print(f"  - {i.id}: {i.title}")
            hint = (i.fix_hint or hints.get(i.id) or "").strip()
            if hint:
                for line in hint.splitlines():
                    print(f"      → {line}")
            elif i.fixable:
                print(f"      → 可跑：{script_invoke_cmd('apply --yes')}")
            else:
                print("      → 見 references/MANUAL_STEPS.md")
        print()
        print("完整開箱指令手冊：references/MANUAL_STEPS.md")


def append_unique(path: Path, content: str, needle: str) -> bool:
    path.parent.mkdir(parents=True, exist_ok=True)
    existing = path.read_text(encoding="utf-8", errors="replace") if path.exists() else ""
    if needle in existing:
        return False
    sep = "\n\n" if existing and not existing.endswith("\n") else "\n"
    if existing and not existing.endswith("\n"):
        existing += "\n"
    path.write_text(existing + sep + content.strip() + "\n", encoding="utf-8")
    return True


def ensure_soul(home: Path) -> str:
    block = (REF / "SOUL-TW.md").read_text(encoding="utf-8")
    path = home / "SOUL.md"
    if soul_has_core(path):
        return "已有核心行為，略過"
    if not path.exists():
        path.write_text(block + "\n", encoding="utf-8")
        return "新建 SOUL.md"
    append_unique(path, "\n" + block, "台灣 Hermes 通用行為")
    return "已追加台灣通用行為區塊"


def ensure_memory(home: Path) -> str:
    snippet = (REF / "MEMORY-SNIPPET.md").read_text(encoding="utf-8")
    # strip markdown header lines for memory file friendliness
    body = "\n".join(
        ln for ln in snippet.splitlines() if not ln.startswith("#")
    ).strip()
    path = home / "memories" / "MEMORY.md"
    if memory_has_snippet(path):
        return "已有基線短句，略過"
    append_unique(path, body, "openrouter.ai/apps/hermes-agent")
    return "已追加 MEMORY 短句"


def patch_config_baseline(home: Path, is_side: bool) -> list[str]:
    notes: list[str] = []
    cfg_path = home / "config.yaml"
    if not cfg_path.exists():
        notes.append("無 config.yaml，略過")
        return notes
    cfg = load_yaml(cfg_path)
    changed = False

    if cfg.get("timezone") != "Asia/Taipei":
        cfg["timezone"] = "Asia/Taipei"
        changed = True
        notes.append("timezone → Asia/Taipei")

    disp = cfg.get("display")
    if not isinstance(disp, dict):
        disp = {}
        cfg["display"] = disp
    if disp.get("language") not in ("zh-TW", "zh-Hant", "zh-hant"):
        disp["language"] = "zh-hant"
        changed = True
        notes.append("display.language → zh-hant")

    web = cfg.get("web")
    if not isinstance(web, dict):
        web = {}
        cfg["web"] = web
    cur_sb = str(web.get("search_backend") or "")
    if anysearch_mcp_configured(cfg):
        # 有 MCP 才寫 anysearch；用戶自己選 tavily／ddgs 且沒有 MCP 時不要硬蓋
        if cur_sb != "anysearch":
            web["search_backend"] = "anysearch"
            changed = True
            notes.append("search_backend → anysearch")
        if web.get("extract_backend") != "anysearch":
            web["extract_backend"] = "anysearch"
            changed = True
            notes.append("extract_backend → anysearch")
    elif cur_sb in ("", "none"):
        web["search_backend"] = "tavily"
        web["extract_backend"] = "tavily"
        changed = True
        notes.append("未設定 anysearch MCP，search_backend → tavily")

    if is_side:
        skills = cfg.get("skills")
        if not isinstance(skills, dict):
            skills = {}
            cfg["skills"] = skills
        ext = skills.get("external_dirs")
        if not isinstance(ext, list):
            ext = []
        # Docker 資料掛在 /opt/data；容器內路徑必須用 /opt/data/skills
        if DOCKER_CONTAINER:
            target = "/opt/data/skills"
            also_ok = {target, str(HERMES_HOME / "skills"), "~/.hermes/skills"}
        else:
            target = str(HERMES_HOME / "skills")
            also_ok = {target, "~/.hermes/skills", str(Path.home() / ".hermes" / "skills")}
        normalized = [str(x) for x in ext]
        if not any(n in also_ok or n.endswith("/.hermes/skills") or n.endswith("/skills") and "hermes" in n for n in normalized):
            # remove wrong host paths if docker
            if DOCKER_CONTAINER:
                ext = [x for x in ext if "/opt/data/skills" in str(x) or str(x) == target]
            ext = list(ext) + [target]
            skills["external_dirs"] = ext
            changed = True
            notes.append(f"external_dirs += {target}")
        elif DOCKER_CONTAINER and any(str(x).startswith(str(Path.home())) for x in ext):
            # fix host-path mistake
            ext = [target if str(x).startswith(str(Path.home())) else x for x in ext]
            if target not in [str(x) for x in ext]:
                ext.append(target)
            skills["external_dirs"] = ext
            changed = True
            notes.append(f"external_dirs 改為容器路徑 {target}")

    # chrome mcp if missing
    mcp = cfg.get("mcp_servers")
    if not isinstance(mcp, dict):
        mcp = {}
        cfg["mcp_servers"] = mcp
    has_chrome = any("chrome" in str(k).lower() or "devtools" in str(k).lower() for k in mcp)
    if not has_chrome:
        if detect_os() == "windows":
            mcp["chrome-devtools"] = {
                "command": "cmd",
                "args": [
                    "/c",
                    "npx",
                    "-y",
                    CHROME_DEVTOOLS_MCP,
                    "--browserUrl",
                    "http://127.0.0.1:9222",
                ],
                "description": "Chrome CDP DevTools MCP (port 9222)",
            }
        else:
            mcp["chrome-devtools"] = {
                "command": "npx",
                "args": [
                    "-y",
                    CHROME_DEVTOOLS_MCP,
                    "--browserUrl",
                    "http://127.0.0.1:9222",
                ],
                "description": "Chrome CDP DevTools MCP (port 9222)",
            }
        changed = True
        notes.append("mcp_servers += chrome-devtools → 9222")

    if changed:
        # backup
        bak = cfg_path.with_suffix(cfg_path.suffix + ".bak-hermes-tw-setup")
        if not bak.exists():
            shutil.copy2(cfg_path, bak)
            notes.append(f"備份 {bak.name}")
        write_yaml(cfg_path, cfg)
        notes.append("已寫入 config.yaml")
    else:
        notes.append("config 已符合，略過")
    return notes


def create_side_profile() -> list[str]:
    notes: list[str] = []
    if SIDE_HOME.exists() and (SIDE_HOME / "config.yaml").exists():
        notes.append("side 已存在")
        return notes
    if DOCKER_CONTAINER:
        try:
            r = docker_exec(
                ["hermes", "profile", "create", SIDE_NAME, "--clone"],
                timeout=180,
            )
            notes.append(f"docker exec hermes profile create side --clone → code={r.returncode}")
            if r.stdout:
                notes.append(r.stdout.strip()[:500])
            if r.returncode != 0 and r.stderr:
                notes.append(r.stderr.strip()[:500])
        except Exception as e:
            notes.append(f"docker create 失敗：{e}")
        return notes
    hermes = shutil.which("hermes")
    if not hermes:
        notes.append("找不到 hermes 指令，無法自動 create profile")
        return notes
    try:
        r = subprocess.run(
            [hermes, "profile", "create", SIDE_NAME, "--clone"],
            capture_output=True,
            text=True,
            timeout=120,
            env=bind_env(),
        )
        notes.append(f"hermes profile create side --clone → code={r.returncode}")
        if r.stdout:
            notes.append(r.stdout.strip()[:500])
        if r.returncode != 0 and r.stderr:
            notes.append(r.stderr.strip()[:500])
    except Exception as e:
        notes.append(f"create 失敗：{e}")
    return notes


def ensure_anysearch_mcp(home: Path) -> list[str]:
    """AnySearch 是 MCP server；只檢查設定，不改上游 provider 原始碼。"""
    notes: list[str] = []
    cfg_path = home / "config.yaml"
    if not cfg_path.exists():
        return ["無 config.yaml"]
    cfg = load_yaml(cfg_path)
    if anysearch_mcp_configured(cfg):
        notes.append("mcp_servers 已有 anysearch，略過")
        return notes
    notes.append(
        "尚未設定 anysearch MCP。加入 config.yaml：\n"
        "  mcp_servers:\n"
        "    anysearch:\n"
        "      url: https://api.anysearch.com/mcp\n"
        "      headers:\n"
        "        Authorization: Bearer ${ANYSEARCH_API_KEY}\n"
        "  金鑰申請：https://anysearch.com ；沒有金鑰時 web.search_backend 改用 tavily"
    )
    return notes


def apply_linux_gateway_enable() -> list[str]:
    notes: list[str] = []
    if DOCKER_CONTAINER:
        return [f"Docker 模式（{DOCKER_CONTAINER}）：略過 host systemd"]
    if isolated():
        return ["隔離家目錄：略過本機閘道自啟（不啟用正式 hermes-gateway）"]
    if detect_os() != "linux":
        return ["非 Linux，略過 systemd"]
    if not shutil.which("systemctl"):
        return ["找不到 systemctl（例如無 systemd 之 WSL／容器），略過 systemd 自啟"]
    try:
        r = subprocess.run(
            ["systemctl", "--user", "enable", "--now", "hermes-gateway.service"],
            capture_output=True,
            text=True,
            timeout=30,
        )
        notes.append(f"enable --now hermes-gateway → {r.returncode}")
        if r.stderr:
            notes.append(r.stderr.strip()[:300])
    except Exception as e:
        notes.append(str(e))
    return notes


def run_apply(yes: bool) -> None:
    print("=== hermes-tw-setup apply ===")
    print(f"HERMES_HOME={HERMES_HOME}")
    if isolated():
        print("測試目錄：設定只寫進這個家目錄。")
    print(f"預裝鎖定：Superpowers {SUPERPOWERS_TAG}、anthropics/skills {ANTHROPICS_SKILLS_REF[:12]}、{CHROME_DEVTOOLS_MCP}、{PYYAML_SPEC}")
    if not yes:
        print(f"將套用基線（config、SOUL/MEMORY、原生繁中 locale、記憶外掛、預裝技能）。對齊 {HERMES_TARGET}。")
        print("不會自動改 macOS/Windows 電源；Linux 休眠策略僅報告、不強制 mask。")
        print("繼續請加 --yes")
        return

    all_notes: list[str] = []

    if ENABLE_SIDE:
        print("\n[1] 建立 side profile")
        notes = create_side_profile()
        for n in notes:
            print("  ", n)
        all_notes.extend(notes)
    else:
        print("\n[1] 副 profile：未指定 --with-side，跳過")

    print("\n[2] 主 profile config / SOUL / MEMORY")
    for n in patch_config_baseline(HERMES_HOME, is_side=False):
        print("  ", n)
    print("  ", ensure_soul(HERMES_HOME))
    print("  ", ensure_memory(HERMES_HOME))
    print("\n[2b] 預裝 skill（主）")
    for n in apply_preload_skills(HERMES_HOME):
        print("  ", n)
    print("\n[2c] Office 檔案技能")
    for n in ensure_office_skills(HERMES_HOME):
        print("  ", n)
    print("\n[2d] 免費生圖 Agnes")
    for n in ensure_agnes_image(HERMES_HOME):
        print("  ", n)
    print("\n[2e] 前端程式碼生圖技能")
    for n in ensure_frontend_image_skills(HERMES_HOME):
        print("  ", n)
    print("\n[2f] Superpowers + 強化記憶")
    for n in ensure_superpowers(HERMES_HOME):
        print("  ", n)
    for n in ensure_memory_boost(HERMES_HOME):
        print("  ", n)
    print("\n[2g] Telegram 富訊息 + streaming 關 + 行為片段")
    for n in ensure_telegram_rich(HERMES_HOME):
        print("  ", n)
    for n in ensure_behavior_snippets(HERMES_HOME):
        print("  ", n)
    if ENABLE_VOICE:
        print("\n[2h] 台灣語音（--with-voice）")
        for n in apply_voice_tw(HERMES_HOME):
            print("  ", n)
    else:
        print("\n[2h] 台灣語音：未指定 --with-voice，跳過")

    if ENABLE_SIDE and SIDE_HOME.exists():
        print("\n[3] 副 profile side")
        for n in patch_config_baseline(SIDE_HOME, is_side=True):
            print("  ", n)
        print("  ", ensure_soul(SIDE_HOME))
        print("  ", ensure_memory(SIDE_HOME))
        if ENABLE_VOICE:
            print("\n[3b] 台灣語音（副；技能共用主庫）")
            for n in apply_voice_tw(SIDE_HOME):
                print("  ", n)
        for n in ensure_memory_boost(SIDE_HOME):
            print("   ", n)
        for n in ensure_telegram_rich(SIDE_HOME):
            print("   ", n)
        for n in ensure_behavior_snippets(SIDE_HOME):
            print("   ", n)
        # sync model + fallback from main if side empty-ish
        try:
            main_cfg = load_yaml(HERMES_HOME / "config.yaml")
            side_cfg = load_yaml(SIDE_HOME / "config.yaml")
            changed = False
            if main_cfg.get("model") and side_cfg.get("model") != main_cfg.get("model"):
                side_cfg["model"] = main_cfg.get("model")
                changed = True
            if main_cfg.get("fallback_providers") and side_cfg.get("fallback_providers") != main_cfg.get(
                "fallback_providers"
            ):
                side_cfg["fallback_providers"] = main_cfg.get("fallback_providers")
                changed = True
            if changed:
                bak = SIDE_HOME / "config.yaml.bak-hermes-tw-setup-model"
                if not bak.exists():
                    shutil.copy2(SIDE_HOME / "config.yaml", bak)
                write_yaml(SIDE_HOME / "config.yaml", side_cfg)
                print("   已同步 model 與 fallback_providers 自 default")
            else:
                print("   model/fallback 已對齊或略過")
            main_env = HERMES_HOME / ".env"
            side_env = SIDE_HOME / ".env"
            mt = env_get(main_env, "TELEGRAM_BOT_TOKEN") or env_get(main_env, "TELEGRAM_BOT_TOKEN_DEFAULT")
            st = env_get(side_env, "TELEGRAM_BOT_TOKEN")
            if mt and st and mt == st:
                raw = side_env.read_text(encoding="utf-8", errors="replace") if side_env.exists() else ""
                lines = []
                for line in raw.splitlines():
                    if line.strip().startswith("TELEGRAM_BOT_TOKEN=") and not line.strip().startswith("#"):
                        lines.append("# CLEARED by hermes-tw-setup: must be a DIFFERENT bot from main")
                        lines.append("# TELEGRAM_BOT_TOKEN=")
                    else:
                        lines.append(line)
                side_env.write_text(chr(10).join(lines) + chr(10), encoding="utf-8")
                print("   副 profile Telegram token 與主相同 → 已清空，請填第二個 bot token")
        except Exception as e:
            print("   同步模型失敗：", e)
    elif ENABLE_SIDE:
        print("\n[3] 副 profile 仍不存在，跳過 side 設定")

    print("\n[4] 原生繁中 locale（取代舊的 display.py／commands.py 補丁）")
    for n in ensure_native_i18n(HERMES_HOME):
        print("  ", n)
    print("   提醒：重啟 gateway 後工具進度、Telegram 選單才會變繁中")

    print("\n[5] AnySearch（MCP）")
    for n in ensure_anysearch_mcp(HERMES_HOME):
        print("  ", n)

    print("\n[6] Linux gateway 自啟")
    for n in apply_linux_gateway_enable():
        print("  ", n)

    print("\n[7] 後續（agent／使用者）— 皆有指令，見 references/MANUAL_STEPS.md")
    if ENABLE_SIDE:
        print("  - 雙 bot：@BotFather /newbot 兩次；主副 .env 各填 TELEGRAM_BOT_TOKEN")
    print("  - 主模型：hermes model  或  hermes auth add openai-codex / xai-oauth")
    print("  - OpenRouter／Agnes：已登入 Chrome+CDP 自取 key → 寫 .env（API_KEYS_BROWSER.md）")
    print("  - fallback：開 https://openrouter.ai/apps/hermes-agent 抓前 10 → fallback_providers")
    print("  - 記憶外掛：hermes plugins install holographic --enable（catalog 外掛，不再是核心內建）")
    print("  - 自啟／禁休眠：MANUAL_STEPS.md（Linux/macOS/Windows 指令）")
    print("  - CDP：固定 user-data-dir + --remote-debugging-address=127.0.0.1 --remote-debugging-port=9222（禁無痕）")
    print(f"  - 做完再跑：{script_invoke_cmd('check')}")

    print("\n=== apply 後重新 check ===\n")
    report = run_check()
    print_report(report)


def main() -> None:
    ap = argparse.ArgumentParser(description="hermes-tw-setup baseline check/apply")
    ap.add_argument("command", choices=["check", "apply"])
    ap.add_argument("--yes", action="store_true", help="apply 時確認執行")
    ap.add_argument(
        "--with-voice",
        action="store_true",
        help="一併套用台灣語音（tts.edge.voice=zh-TW-*、stt 中文）。預設不動語音設定",
    )
    ap.add_argument(
        "--with-side",
        action="store_true",
        help="同時建立選配的 side 副 profile（預設不建；已有多個 profile 的機器不必開）",
    )
    ap.add_argument(
        "--hermes-home",
        default="",
        help="覆寫 HERMES_HOME（預設 ~/.hermes）",
    )
    ap.add_argument(
        "--docker",
        default="",
        help="Docker 容器名。資料目錄預設由容器 /opt/data 掛載反推，或用 --docker-data 指定",
    )
    ap.add_argument(
        "--docker-data",
        default="",
        help="Docker 綁定的主機資料目錄（預設自動查詢容器 /opt/data 掛載來源，查不到才退 ~/.<容器名>）",
    )
    args = ap.parse_args()
    global HERMES_HOME, SIDE_HOME, DOCKER_CONTAINER, ENABLE_SIDE, ENABLE_VOICE
    DOCKER_CONTAINER = (args.docker or os.environ.get("HERMES_TW_DOCKER", "")).strip()
    if args.hermes_home:
        HERMES_HOME = Path(args.hermes_home).expanduser()
    elif DOCKER_CONTAINER:
        if args.docker_data:
            HERMES_HOME = Path(args.docker_data).expanduser()
        else:
            # try docker inspect mount /opt/data
            try:
                fmt = '{{range .Mounts}}{{if eq .Destination "/opt/data"}}{{.Source}}{{end}}{{end}}'
                ins = subprocess.run(
                    ["docker", "inspect", "-f", fmt, DOCKER_CONTAINER],
                    capture_output=True,
                    text=True,
                    timeout=10,
                )
                src = (ins.stdout or "").strip()
                HERMES_HOME = Path(src) if src else Path.home() / f".{DOCKER_CONTAINER}"
            except Exception:
                HERMES_HOME = Path.home() / f".{DOCKER_CONTAINER}"
    ENABLE_SIDE = bool(args.with_side)
    ENABLE_VOICE = bool(getattr(args, "with_voice", False))
    SIDE_HOME = HERMES_HOME / "profiles" / SIDE_NAME
    os.environ["HERMES_HOME"] = str(HERMES_HOME)
    if isolated():
        os.environ["HERMES_TW_ISOLATED"] = "1"
    else:
        os.environ.pop("HERMES_TW_ISOLATED", None)

    if args.command == "check":
        report = run_check()
        print_report(report)
        sys.exit(0 if report.fail_count() == 0 else 1)
    else:
        run_apply(yes=args.yes)


if __name__ == "__main__":
    main()
