# 開箱必做指令手冊（台灣 Hermes 通用基線）

apply 腳本會自動修「能改設定檔／裝 skill」的項目。  
**下列項目必須有指令、agent 也要照做或提醒使用者照做**，不能只說「請自己搞定」。

本檔是**完整指令**；細節還可對照 `API_KEYS_BROWSER.md`。

---

## 0. 安裝本技能

發行包內含 `bundled/agnes-image-generation`，**乾淨機器** apply 不需另有本機 skill 庫。Superpowers 會在 apply 時自 GitHub clone。繁中由 Hermes 上游 locale 提供，不再需要補丁。


```bash
# 方式 A：從 GitHub 複製最新發行 tag 到 Hermes 技能目錄
git clone --branch v2.0.1 https://github.com/s94084sammy/hermes-tw-setup.git ~/.hermes/skills/hermes-tw-setup

# 方式 B：已有目錄則切換到最新 tag
cd ~/.hermes/skills/hermes-tw-setup && git fetch --tags && git checkout v2.0.1

# 依賴（若系統觸發 PEP 668 externally-managed-environment 或位於 venv 內，請改用對應 venv 的 pip 或系統 python3-yaml）
pip install --user 'PyYAML>=6.0.1,<7'

# 檢查／套用
python3 ~/.hermes/skills/hermes-tw-setup/scripts/baseline.py check
python3 ~/.hermes/skills/hermes-tw-setup/scripts/baseline.py apply --yes
```

未過項目會印「建議指令」；本檔是完整版。

---

## 1. 主模型 OAuth（二選一訂閱）

```bash
# 互動選模型（推薦）
hermes model

# 或明確加登入
hermes auth add openai-codex    # ChatGPT／Codex 訂閱
# 或
hermes auth add xai-oauth       # xAI SuperGrok／Heavy Build

# 副 profile 若 auth 分開：
hermes -p side model
# 或
HERMES_HOME=~/.hermes/profiles/side hermes auth add openai-codex
```

自檢：`hermes` CLI 能正常對話；主副 `config.yaml` 的 `model` 區塊一致。

---

### 語音是選配

`apply --yes` 不會動語音設定。要台灣語音請加 `--with-voice`：

```bash
python3 ~/.hermes/skills/hermes-tw-setup/scripts/baseline.py apply --yes --with-voice
```

會寫入 `tts.edge.voice=zh-TW-HsiaoChenNeural`（男聲改 `zh-TW-YunJheNeural`）與 `stt.local.language=zh`。
已經自己設過語音的人不要加這個參數。

---

## 2. OpenRouter key ＋ Hermes 用量前 10 fallback

### 2a Key（agent 用已登入 Chrome／CDP）

1. 啟動已登入 profile 的 Chrome：

```bash
# Linux 範例（路徑可改成你的固定 user-data-dir；僅綁本機回環 127.0.0.1）
google-chrome \
  --user-data-dir="$HOME/.config/google-chrome-cdp" \
  --remote-debugging-address=127.0.0.1 \
  --remote-debugging-port=9222 \
  --no-first-run --no-default-browser-check
```

2. 確認 CDP：

```bash
curl -s http://127.0.0.1:9222/json/version | head
```

3. 用 Chrome DevTools MCP 開：  
   `https://openrouter.ai/settings/keys`  
   Google 登入 → 建立／複製 key。

4. 寫入 `.env`（**不要**在聊天完整貼 key，也**不要**把明文 key 寫在 `echo ...` 指令裡以免留進 shell 歷史）：

```bash
# 建議以編輯器直接編輯，並限制檔案權限僅本人可讀寫
chmod 600 ~/.hermes/.env 2>/dev/null || true
${EDITOR:-nano} ~/.hermes/.env
# 加入：OPENROUTER_API_KEY=<你的key>

# 若啟用副 profile（--with-side），以相同方式寫入 ~/.hermes/profiles/side/.env
```

### 2b 前 10 模型寫入 fallback

1. 瀏覽器開：`https://openrouter.ai/apps/hermes-agent`  
2. 讀 **Top models used by Hermes Agent this month** 前 10 的 model id  
3. 只准這 10 名內；寫入主副 `config.yaml`：

```yaml
fallback_providers:
  - provider: openrouter
    model: <前10名之一>
```

或：

```bash
hermes fallback add
# 再把同一組 fallback 同步到 side 的 config.yaml
```

自檢：

```bash
python3 ~/.hermes/skills/hermes-tw-setup/scripts/baseline.py check
# default.openrouter_fallback / side.openrouter_fallback 應為 OK
```

---

## 3. Agnes 免費生圖 key

```bash
# 已登入 Chrome（同上 CDP）開
# https://platform.agnes-ai.com → Settings → API Keys

# 以編輯器寫入 ~/.hermes/.env（勿用 echo 留進 shell 歷史），加入：
# AGNES_API_KEY=<你的key>
chmod 600 ~/.hermes/.env 2>/dev/null || true
${EDITOR:-nano} ~/.hermes/.env
```

技能：`agnes-image-generation`（apply 會裝）。  
詳見 `API_KEYS_BROWSER.md`。

---

## 4. Telegram bot（單 profile 只需一隻；啟用 `--with-side` 才需雙 bot）

```text
1. Telegram 找 @BotFather
2. /newbot → 第一隻（主助理）→ 複製 token
3. （僅啟用 --with-side 時）再 /newbot → 第二隻（副助理）→ 複製第二個 token
4. 兩隻 token 必須不同
```

```bash
# 主
# 編輯 ~/.hermes/.env
TELEGRAM_BOT_TOKEN=第一隻token
TELEGRAM_ALLOWED_USERS=你的Telegram數字ID

# 副
# 編輯 ~/.hermes/profiles/side/.env
TELEGRAM_BOT_TOKEN=第二隻token
TELEGRAM_ALLOWED_USERS=你的Telegram數字ID
```

查自己的數字 ID：Telegram 找 `@userinfobot` 或官方等價方式。

啟動 gateway：

```bash
# 前景測試
hermes gateway
hermes -p side gateway

# Linux 常駐（服務名依安裝為準）
systemctl --user enable --now hermes-gateway
# side 若有獨立 unit，一併 enable
```

自檢：兩個 bot 各回一則短訊。

---

## 5. Superpowers（若 apply 找不到來源）

```bash
# 必須釘 tag，不要 clone 預設分支頭（提交見 references/PINNED_SOURCES.md）
SP_TMP="$(mktemp -d)"
git clone --depth 1 --branch v7.0.2 https://github.com/obra/superpowers.git "$SP_TMP/superpowers"
# 上游結構若為 skills/ 子目錄：
mkdir -p ~/.hermes/skills
if [ -d "$SP_TMP/superpowers/skills" ]; then
  rm -rf ~/.hermes/skills/superpowers
  cp -R "$SP_TMP/superpowers/skills" ~/.hermes/skills/superpowers
else
  # 或已是扁平技能包
  rm -rf ~/.hermes/skills/superpowers
  mkdir -p ~/.hermes/skills/superpowers
  cp -R "$SP_TMP/superpowers/"* ~/.hermes/skills/superpowers/ 2>/dev/null || true
fi
rm -rf "$SP_TMP"
python3 ~/.hermes/skills/hermes-tw-setup/scripts/baseline.py apply --yes
```

**不做 skill 裁剪**（bundled 全留）。

---

## 6. 強化記憶 holographic

Hermes 自 2026-10 起將 holographic 移至 plugin catalog，需先安裝並啟用外掛再設定 provider：

```bash
hermes plugins install holographic --enable
hermes memory status
```

接著跑 `baseline.py apply --yes`（外掛就緒時會自動寫入），或手動編輯 `config.yaml`（有 `--with-side` 時主副皆設）：

```yaml
memory:
  memory_enabled: true
  provider: holographic
```

```bash
python3 ~/.hermes/skills/hermes-tw-setup/scripts/baseline.py apply --yes
```

---

## 7. 繁中介面（原生 locale）

Hermes v0.23 起 `locales/zh-hant.yaml` 已內建工具進度動詞與 slash 指令描述，只要設語言：

```yaml
display:
  language: zh-hant
```

```bash
# 確認版本與 locale 都在
hermes --version
ls ~/.hermes/hermes-agent/locales/zh-hant.yaml

# 重啟 gateway 後選單與進度氣泡才更新
systemctl --user list-units --type=service --state=running | grep hermes
systemctl --user restart hermes-gateway.service
```

### 從 v1.x 升級要撤掉舊補丁

v1.x 直接改過 `agent/display.py` 與 `hermes_cli/commands.py`，這些要還原，否則會跟原生字串打架：

```bash
cd ~/.hermes/hermes-agent
git status --short
git checkout -- agent/display.py hermes_cli/commands.py
rm -rf ~/.hermes/skills/tool-progress-zh ~/.hermes/skills/telegram-commands-zh
python3 ~/.hermes/skills/hermes-tw-setup/scripts/baseline.py apply --yes
```

---

## 8. 主機：自啟、禁休眠、Chrome CDP

### Linux

```bash
# Gateway 自啟（服務名依 Hermes 安裝）
systemctl --user enable --now hermes-gateway
loginctl enable-linger "$USER"

# 禁 suspend／hibernate（需 sudo，先徵求同意）
sudo systemctl mask sleep.target suspend.target hibernate.target hybrid-sleep.target

# 已登入 Chrome + CDP（固定 user-data-dir，僅綁本機回環 127.0.0.1）
google-chrome \
  --user-data-dir="$HOME/.config/google-chrome-cdp" \
  --remote-debugging-address=127.0.0.1 \
  --remote-debugging-port=9222 \
  --no-first-run --no-default-browser-check
```

### macOS

```bash
# Gateway：用 LaunchAgent 或 Hermes 官方常駐方式（以當版文件為準）
# 防睡眠（建議在系統設定固定設定，或改由 LaunchAgent 常駐執行 caffeinate -s；
# 單純在終端機執行 caffeinate -s & 會在終端機關閉後結束）
# 系統設定 → 電池／電源轉接器 → 防止自動進入睡眠
caffeinate -s &

# Chrome CDP（僅綁本機回環）
/Applications/Google\ Chrome.app/Contents/MacOS/Google\ Chrome \
  --user-data-dir="$HOME/Library/Application Support/Google/Chrome-CDP" \
  --remote-debugging-address=127.0.0.1 \
  --remote-debugging-port=9222 \
  --no-first-run --no-default-browser-check
```

### Windows（PowerShell／cmd 概念）

```text
# 工作排程器：登入時啟動 hermes gateway（或官方 Windows 服務方式）
# 電源（系統管理員身分）：
powercfg /change standby-timeout-ac 0
powercfg /change standby-timeout-dc 0
powercfg /hibernate off

# Chrome CDP（路徑依安裝調整，僅綁本機回環）
chrome.exe --user-data-dir="%USERPROFILE%\chrome-cdp" --remote-debugging-address=127.0.0.1 --remote-debugging-port=9222
```

### WSL（Windows Subsystem for Linux）

- **電源與休眠**：由 Windows 主機控制，請直接依上方 Windows 段落以 `powercfg` 設定，不要在 WSL 內執行 `systemctl mask`。
- **常駐自啟**：若 WSL 未啟用 systemd，請改由 Windows 工作排程器在登入時啟動，或先於 `/etc/wsl.conf` 開啟 `systemd=true`。
- **Chrome CDP**：若 Chrome 跑在 Windows 主機而 Hermes 跑在 WSL 內，需確認 WSL 可達該 CDP 位址（例如開啟 WSL mirrored networking 模式或對應位址）。

### Chrome DevTools MCP

`config.yaml` 應有 `chrome-devtools` MCP，browserUrl 指向 `http://127.0.0.1:9222`。  
自檢：`curl http://127.0.0.1:9222/json/version`、`hermes mcp test`（若有）。

---

## 9. 可選：SearXNG

```bash
# 使用者同意後（僅綁定本機 127.0.0.1，避免對外暴露）
docker run -d --name searxng -p 127.0.0.1:8080:8080 searxng/searxng
# 在 ~/.hermes/.env 加入：
# SEARXNG_URL=http://127.0.0.1:8080
```

---

## 10. 定稿自檢

```bash
python3 ~/.hermes/skills/hermes-tw-setup/scripts/baseline.py check
# 理想：未過 = 0；若仍有 NO，照輸出的 → 指令與本檔對應章節做完再 check
```

---

## Agent 義務（摘要）

| 項目 | 能否腳本代填 | Agent／使用者指令 |
|------|--------------|-------------------|
| zh-hant／SOUL／Chrome MCP／Office／Agnes 技能／Superpowers／Telegram rich＋關 streaming | apply 代做 | `baseline.py apply --yes`（要建副 profile 加 `--with-side`） |
| holographic 強化記憶 | 需先裝外掛 | `hermes plugins install holographic --enable` 後再 `apply --yes` |
| AnySearch MCP 金鑰與設定 | 否（需金鑰） | 寫入 `mcp_servers.anysearch` 或無金鑰時改 `tavily`／`ddgs` |
| OpenRouter／Agnes key | 否（要 Google） | 已登入 CDP 瀏覽器自取，見 API_KEYS_BROWSER.md |
| OpenRouter 前 10 fallback | 否（要當日榜） | 開 hermes-agent 頁抓榜後寫 config |
| Telegram bot（啟用 side 時兩隻） | 否 | BotFather + 寫 .env |
| 主模型 OAuth | 否 | `hermes model` / `hermes auth add …` |
| 禁休眠／自啟 | 半自動 | 本檔 §8；改電源前先問使用者 |

**禁止**：只丟網址沒指令；未過 check 卻不印修復指令。


## 11. Telegram 富訊息（表格）— 開通與踩坑

官方預設 **關閉** `rich_messages`（怕難複製純文字）。台灣基線 **打開 rich，並關閉 Telegram streaming**（v0.20+ 表格才穩）。

```bash
# 自動（含 rich + streaming 關 + 進度繁中）
python3 ~/.hermes/skills/hermes-tw-setup/scripts/baseline.py apply --yes

# 或手動：主副 config.yaml
# telegram:
#   extra:
#     rich_messages: true
#     rich_drafts: false
# streaming:
#   enabled: false
# display:
#   language: zh-hant
#   platforms:
#     telegram:
#       streaming: false

# 必重啟 gateway 後才生效（依實際 unit 名稱）
systemctl --user restart hermes-gateway
# hermes -p side gateway 也要重開
```

開了之後常見坑（詳見 `TELEGRAM_RICH.md`）：

1. 沒重啟 gateway  
2. **仍開 streaming** → 先拆表成 bullet，API 有 rich 紀錄仍可能畫面失敗  
3. 表缺 `|---|` 分隔列 → 不進 rich  
4. **表前沒空一行** → 整表變直線  
5. 排程／standalone 路徑可能沒 rich，對話有  
6. 過長 fallback；舊版 `python-telegram-bot`（PTB）無 `sendRichMessage`  
7. 勿開 `rich_drafts`（Desktop 疊影）  
8. 有啟用副 profile 時主副都要同一套  
9. 表格成功須 **目視格子**（設定＋API 不夠）  

工具進度氣泡繁中（原生）：

```bash
# display.language: zh-hant，重啟 gateway 即生效
# 不要再跑 bundled 的 apply_patch.py，v2.0 起已移除
```

驗證：對 bot 送一張合法 pipe table，應見格子表不是 bullet；跑工具時氣泡應為「執行程式／搜尋檔案…」。

