# 依賴來源：發行包 + 網路（不靠作者本機）

乾淨機器只要：

1. 從 **GitHub** 取得本技能（網路）  
2. 本機已裝 **Hermes**  
3. apply 時可連 **GitHub / Skills Hub**（網路）

**不需要**作者電腦上的 `~/.hermes/skills/*` 其它目錄。

## 來源表

| 項目 | 來源 | 類型 |
|------|------|------|
| `hermes-tw-setup` 本體 | `git clone` 本倉庫 | 網路 |
| `agnes-image-generation` | 倉庫 `bundled/agnes-image-generation` | 隨包 |
| Superpowers | 釘 tag `v7.0.2`（提交見 `PINNED_SOURCES.md`） | 網路 git |
| Office docx/xlsx/pptx/pdf | 釘 `anthropics/skills` 提交，複製對應資料夾 | 網路 git |
| frontend-design / canvas-design / algorithmic-art | 同上釘版樹 | 網路 git |
| duckduckgo-search | `hermes skills repair-official …` | 官方 optional |
| holographic 記憶 | `hermes plugins install holographic --enable`（catalog 條目釘 sha） | 網路 catalog |
| 繁中 locale | 上游 `locales/zh-hant.yaml` | Hermes 內建 |
| 設定／SOUL／rich_messages／streaming 關 | 本技能 scripts + references | 隨包 |

## 允許的本機路徑（不是「作者技能庫」）

| 路徑 | 意義 |
|------|------|
| `$HERMES_HOME`（預設 `~/.hermes`） | **使用者自己的** Hermes 家目錄，apply 寫入目標 |
| `~/.hermes/hermes-agent/skills/productivity` | 該機器 Hermes 安裝附帶的 productivity（Hub 失敗時備援） |
| Docker `/opt/hermes/...` | 容器內 Hermes 安裝樹（`--docker` 測試）；這是容器內的固定路徑，不是主機路徑 |

禁止當成必備來源：其它工具的技能快取、其它 profile 的私有 skill。釘版清單見 `PINNED_SOURCES.md`。

## 離線限制

無網路時：仍可套用 config／SOUL／bundled 技能；Hub、Superpowers clone 與 holographic 外掛安裝會失敗並在 check 標 NO。

## 先在測試目錄套用

指定 `--hermes-home` 時，設定只寫進那個目錄，正在用的安裝維持原樣。

```bash
# Linux / macOS 範例（Windows 請改用 %TEMP% 或 $env:TEMP）
git clone --branch v2.0.1 https://github.com/<你的帳號>/hermes-tw-setup.git /tmp/hts-clean
export HERMES_HOME=/tmp/hermes-tw-clean-home
mkdir -p "$HERMES_HOME"
python3 /tmp/hts-clean/scripts/baseline.py apply --hermes-home "$HERMES_HOME" --yes
python3 /tmp/hts-clean/scripts/baseline.py check --hermes-home "$HERMES_HOME"
```
