---
name: hermes-tw-setup
description: >
  台灣 Hermes Agent 通用基線設定。一讀即可檢查或套用：單 profile 或選配副 profile、
  台灣時區與原生繁中 locale、AnySearch MCP 搜尋、主模型訂閱＋OpenRouter
  備援（僅 Hermes 用量前 10）、開機自啟、禁休眠可關螢幕、Chrome DevTools MCP、核心行為 SOUL、
  Telegram 表格紅線、對外文案下限、多 agent 共同規則。對齊 Hermes v0.23.2，適用 macOS／Windows／Linux。
  觸發：台灣 Hermes 設定、基線安裝、繁中選單、開機自啟、通用設定技能。
---

# hermes-tw-setup — 台灣 Hermes 通用設定

## 這是什麼

台灣在地化的 **Hermes Agent 基線技能**：可檢查、可套用、可重現。讀了本技能後，agent 應能：

1. **check**：稽核基線並對未通過項給出修復指令  
2. **apply**：冪等套用設定與預裝能力  
3. **回報**：已就緒／已補上／需部署端完成（憑證、OAuth 等）  

本技能不承載帳號或金鑰；不寫入部署端專屬組織名稱或個案技能路徑。

## 版本前提

本基線對齊 **Hermes Agent v0.23.2（2026.9.24）**，最低 v0.23.0。

| 前提 | 為什麼 |
|------|--------|
| `locales/zh-hant.yaml` 存在 | 繁中工具進度與 slash 指令描述已內建，不必再改原始碼 |
| `hermes plugins install holographic --enable` 可執行 | 記憶 provider 已搬出核心，改成 catalog 外掛 |
| `mcp_servers` 支援 URL 型 MCP | AnySearch 現在只走 `https://api.anysearch.com/mcp` |

低於 v0.23 請先 `hermes update`，`check` 會把版本不足標紅。

## 鎖定決策

| 項目 | 決定 |
|------|------|
| 技能 ID | `hermes-tw-setup` |
| 中文名 | 台灣 Hermes 通用設定 |
| profile | 預設單一 profile；要主副分工時 `apply --with-side` 建 `side` |
| 技能庫 | 啟用副 profile 時，副的 `skills.external_dirs` → `~/.hermes/skills` |
| 排程 | 各 profile 獨立 cron |
| 模型 | 各 profile 共用同一套主模型＋OpenRouter 備援；副 profile 才需要第二隻 Telegram bot |
| 語音 | 選配：要台灣語音才加 `--with-voice`（女聲 `zh-TW-HsiaoChenNeural`、男聲 `zh-TW-YunJheNeural`）。不加就完全不動語音設定 |
| 流暢度 | 不讓模型過度審查；**安全維持 Hermes 預設硬擋**即可，不要加層說教拒絕 |
| 搜尋 | AnySearch MCP 為主；沒金鑰時退 Tavily 等免金鑰後端 |
| OpenRouter 模型 | 只從 https://openrouter.ai/apps/hermes-agent 本月用量**前 10**；**必須用瀏覽器／CDP 抓到榜** |
| 主機 | macOS／Windows／Linux：自啟、可關螢幕禁休眠、Chrome DevTools MCP |
| 介面語言 | `display.language: zh-hant`（`zh-TW` 自動對到同一份 locale） |

---

## 模式

### 安裝（公開倉庫）

```bash
git clone --branch v2.0.1 https://github.com/s94084sammy/hermes-tw-setup.git \
  ~/.hermes/skills/hermes-tw-setup
# 若遇 PEP 668（externally-managed-environment）或位於 venv 內，請改用該環境的 pip 或系統 python3-yaml
pip install --user 'PyYAML>=6.0.1,<7'
```

### 腳本（建議先跑）

```bash
# 只檢查（本機 ~/.hermes）
python3 ~/.hermes/skills/hermes-tw-setup/scripts/baseline.py check

# 可選：隔離測試（獨立家目錄，不改正式 ~/.hermes 與閘道自啟；Windows 請用 %TEMP%\hermes-tw-test）
python3 ~/.hermes/skills/hermes-tw-setup/scripts/baseline.py check --hermes-home /tmp/hermes-tw-test
python3 ~/.hermes/skills/hermes-tw-setup/scripts/baseline.py apply --hermes-home /tmp/hermes-tw-test --yes
# Docker：再加 --docker <容器名> --docker-data <獨立資料目錄>

# 正式本機套用（需 --yes）
python3 ~/.hermes/skills/hermes-tw-setup/scripts/baseline.py apply --yes

# 要一併建副助理 profile
python3 ~/.hermes/skills/hermes-tw-setup/scripts/baseline.py apply --yes --with-side
```

**本技能必須能修正，不只檢測。** `apply --yes` 會實際改設定並可重跑（冪等）。  
**check 未過必須印建議指令**；完整手冊：`references/MANUAL_STEPS.md`。

apply 會自動修：時區／`display.language: zh-hant`／anysearch 後端、SOUL／MEMORY 核心行為、Chrome DevTools MCP 設定、**Telegram rich_messages＋關閉 streaming**、Linux gateway 自啟、Superpowers（**僅網路 git clone**）、holographic 記憶外掛檢查；有 `--with-voice` 才寫台灣語音；有 `--with-side` 時才建 `side` 與副 `external_dirs`，副 bot token 與主相同會清空。  
**不依賴作者本機任何 skill／路徑**；別人 clone 本倉庫即可在自己機器跑通（憑證自行配置）。  

仍須人手／agent 依指令完成（**禁止只丟網址**）：OpenRouter key＋前 10 模型、Agnes key、AnySearch key、主模型 OAuth、macOS／Windows 電源。指令全文見 `references/MANUAL_STEPS.md` 與 `references/API_KEYS_BROWSER.md`。

### check（預設，只報告）

跑完整檢查清單，不改系統（或只讀）。

### apply

在 check 之後補齊。改電源／服務前用白話說明並取得使用者同意（一句「可以改」即可）。  
金鑰、OAuth、Bot token：**只引導使用者貼上，不偽造**。

---

## 一、核心行為（寫入 SOUL 與 MEMORY）

將 `references/SOUL-TW.md` 合併進：

- 主：`~/.hermes/SOUL.md`（若已有個性段落，**追加**「台灣通用行為」區塊，勿整檔覆蓋使用者自寫身份）  
- 副（若有）：`~/.hermes/profiles/side/SOUL.md`（同上）  

並在各 profile 的 `memories/MEMORY.md` 追加 `references/MEMORY-SNIPPET.md` 短句（去重）。

重點（流暢、不濫拒）：

1. 不輕易拒絕；預設幫忙做成  
2. 不預設／腦補使用者意圖  
3. 預設使用者是良善、要解決問題  
4. 執行前上網查最新工具、技能、解法  
5. 判定依實際檔案與程式碼輸出，不只依賴記憶  
6. **不要過度審查內容**；不要道德說教；Hermes 內建安全（tirith 指令安全審計、寫入禁區、危險指令機制）維持官方預設即可，**不要**再加一層「我覺得不妥所以不做」  

非法或系統硬擋時：簡短說明限制＋可行替代，不空拒絕。

---

## 二、Profile 架構

### 預設：單 profile

多數人只有一隻助理，套在同一份 `~/.hermes/config.yaml` 就好。硬建一隻 `side` 只會多一個沒人用的目錄，也可能跟既有的其它 profile 撞名。

### 選配：主副分工（`--with-side`）

官方（見 `hermes profile`）：

```text
hermes profile create side --clone
```

- `--clone`：複製 config／.env 骨架／SOUL／skills 設定，適合當副號起點  
- 不要用 `--clone-all` 當預設（會帶大量 session 歷史）

### 技能庫共用（官方 `skills.external_dirs`）

副 profile `config.yaml`：

```yaml
skills:
  external_dirs:
    - ~/.hermes/skills
```

主的 `external_dirs` 可維持 `[]`（技能本體在主目錄）。

### 模型共用

1. 主號設好主模型＋`fallback_providers` 後  
2. 副號 **同一組** `model.*` 與 `fallback_providers`（clone 後核對一致）  
3. OAuth：副號若 auth 無效，引導再登一次（per-profile auth）  
4. OpenRouter：各 profile `.env` 都有 `OPENROUTER_API_KEY`（可相同 key）

### 兩個 Telegram bot（只有啟用副 profile 才需要）

**為什麼兩個**：主助理跑長任務時，仍可用副助理問問題。

**教學（給使用者）**：

1. 打開 Telegram，找 **@BotFather**  
2. 送 `/newbot`，依提示設顯示名稱與 username（要以 bot 結尾）  
3. 複製 BotFather 給的 **HTTP API token**  
4. 再做一隻 bot（再一次 `/newbot`），得到**第二個** token  
5. 主助理 token → 主 profile 環境變數 `TELEGRAM_BOT_TOKEN`（或該版 Hermes 文件指定名稱）  
6. 副助理 token → `~/.hermes/profiles/side/.env` 的 `TELEGRAM_BOT_TOKEN`  
7. **禁止**兩個 profile 共用同一個 token  
8. 設定允許的使用者 ID（`TELEGRAM_ALLOWED_USERS` 等，以官方為準）  
9. 各啟動一個 gateway：`hermes gateway`／`hermes -p side gateway` 或系統服務  

自檢：兩個 bot 各能回一則短訊；token 字串不同。

---

## 三、台灣地區與繁中介面

```yaml
timezone: Asia/Taipei
display:
  language: zh-hant
```

`zh-TW`、`zh-Hant` 也會被上游映射到 `zh-hant`，三個寫法都可以，建議統一寫 `zh-hant`。

語音（選配，只有加 `--with-voice` 才寫）：

```yaml
tts:
  provider: edge
  edge:
    voice: zh-TW-HsiaoChenNeural   # 或 zh-TW-YunJheNeural
stt:
  enabled: true
  local:
    language: zh
```

### 繁中來源：上游 locale，不打補丁

Hermes v0.23 起 `locales/zh-hant.yaml` 已包含：

- 工具進度動詞與連接詞（`display.verb_connector`、`display.preview`）
- slash 指令描述與分類名稱（`slash.*`）
- 介面靜態訊息

要驗證：

```bash
hermes --version                    # 需 v0.23 以上
ls ~/.hermes/hermes-agent/locales/zh-hant.yaml
grep -n "web_search:" ~/.hermes/hermes-agent/locales/zh-hant.yaml
```

**不要**再改 `agent/display.py` 或 `hermes_cli/commands.py`。改完上游一更新就會掉，而且會跟原生字串打架。

### 從 v1.x 升級：撤掉舊補丁

v1.x 的 `tool-progress-zh`／`telegram-commands-zh` 是直接改原始碼，升級到 v2.0+ 時要清掉：

```bash
cd ~/.hermes/hermes-agent
git status --short          # 若顯示 agent/display.py、hermes_cli/commands.py 被改過
git checkout -- agent/display.py hermes_cli/commands.py
rm -rf ~/.hermes/skills/tool-progress-zh ~/.hermes/skills/telegram-commands-zh
python3 ~/.hermes/skills/hermes-tw-setup/scripts/baseline.py apply --yes
```

### 系統訊息／提醒繁中

1. `display.language: zh-hant`
2. SOUL 要求 agent **回覆與提醒用繁體中文**（台灣用詞）
3. 仍有英文殘留先確認是不是插件或第三方工具輸出，不要回頭改上游

---

## 四、搜尋

```yaml
web:
  search_backend: anysearch
  extract_backend: anysearch
  search_fallback: [tavily]
```

AnySearch 是 MCP server，不是在地 provider：

```yaml
mcp_servers:
  anysearch:
    url: https://api.anysearch.com/mcp
    headers:
      Authorization: Bearer ${ANYSEARCH_API_KEY}
```

- 有金鑰：上面這樣設，`check` 會驗 `mcp_servers` 有沒有 `anysearch`
- 沒金鑰：把 `search_backend` 改成 `tavily` 或 `ddgs`，不要假裝 MCP 通了
- 進階查詢策略見技能 `anysearch-power-use`

---

## 五、模型與 OpenRouter 備援

### 主模型（使用者二選一）

| 選項 | 官方做法 |
|------|----------|
| OpenAI Codex 訂閱 | `hermes model` 或 `hermes auth add openai-codex` |
| xAI SuperGrok／Heavy Build | `hermes model` 或 `hermes auth add xai-oauth` |

### OpenRouter 備援

1. 提醒申請並設定 `OPENROUTER_API_KEY`  
2. `hermes fallback add` 或寫入：

```yaml
fallback_providers:
  - provider: openrouter
    model: <前10名之一>
```

### 前 10 名來源（必須瀏覽器抓到）

- URL：https://openrouter.ai/apps/hermes-agent  
- 區塊：**Top models used by Hermes Agent this month**  
- **禁止**只靠過期記憶或瞎猜  
- **必須**用 Chrome DevTools MCP／CDP 打開頁面，讀出當月用量排名前 10 的 model id  
- 抓不到：換策略重試（等載入、Show more、捲動、再 snapshot），直到抓到或明確失敗並請使用者稍後重試  
- 只允許在這 10 名內依需求選；不支援 tool calling 的跳過換下一順位  
- 前 10 以外禁止寫入 fallback  

各 profile 用 **同一** fallback 列表。

---

## 六、主機：自啟、禁休眠、Chrome MCP（三平台）

偵測 OS 後分支。目標相同：

1. Gateway（及需要時 CDP 瀏覽器）**開機自啟**  
2. **可關螢幕，禁止**系統 sleep／suspend／hibernate  
3. **Chrome DevTools MCP** 已裝、CDP 可連  

### Linux

- user systemd：`hermes-gateway` enable；user lingering  
- 電源：關閉自動 suspend；顯示器可 blank  
- CDP：瀏覽器 `--remote-debugging-port=9222`（或文件指定埠）  

### macOS

- LaunchAgent 或官方常駐方式掛 gateway  
- 防止自動睡眠；允許關閉顯示器（系統保持醒著）  
- Chrome／Chromium 路徑與 CDP 參數  

### Windows

- 工作排程器「登入時」或官方 Windows gateway 方式  
- 電源方案：睡眠＝永不；休眠關；關螢幕可另設  
- Chrome DevTools MCP：官方可用 `cmd` + `npx chrome-devtools-mcp`（見 Hermes MCP 指南）  

### Chrome DevTools MCP（必做）

1. 安裝並寫入 `mcp_servers`（釘版 `chrome-devtools-mcp@1.15.0` + browserUrl／autoConnect）  
2. 確保瀏覽器以除錯埠執行  
3. `hermes mcp test`（或等價）通過  
4. SOUL：瀏覽器任務優先用此 MCP；**速度與成功率優先**，不墨守成規  

改系統電源／服務前簡短說明並取得同意。

---

## 七、安全與流暢（明確）

**維持 Hermes 基本即可**，例如：

- 官方 tirith（指令安全審計）／密鑰遮罩等預設  
- 危險指令的官方 approvals 機制（不要額外發明「內容審查層」）  

**不要**：

- 因話題敏感就拒絕協助合法任務  
- 用長篇免責取代做事  
- 把安全掃到的硬擋說成「我個人不願意」  

**要**：

- 能做就做；被硬擋時一句話原因＋替代路徑  

## 七之二、金鑰與通道管理

多 profile／多 agent 環境下，金鑰最常壞在「複製貼上到處放」與「改名」：

1. **金鑰單一來源**：新介面金鑰只放共用環境檔（`~/.hermes/.env` 一類），**不准複製到各 profile 家目錄或專案環境檔**；需要就引用
2. **變數只能新增不能改名**：改名＝破壞所有既有消費者；舊名保留、新增別名
3. **不同業務通道的金鑰禁止混用／覆蓋**：同一把 key 不要拿去打通另一條通道；寫入前先確認目標 `.env` 是該通道的檔
4. 對話與 log **不貼完整密鑰**；回顯時遮罩

## 七之三、Chrome 分頁衛生

常駐 Chrome（CDP）可用，但要控制資源：

- **分頁用完必關**：批次任務開了一堆分頁，用完關掉
- **任務鎖**：進行中任務先放鎖檔；**有鎖不關**分頁
- 多個瀏覽器設定檔要分開（工作／私人），不要混用同一個除錯埠

## 七之四、對外中文文案下限

- **對外中文文案一律由中文母語模型撰寫、修改或擴寫**（自己不准硬寫、不准自己定稿）
- 交付物禁寫作術語（起承轉合等）、中文破折號、AI 排比
- 溝通習慣：結論先講、完整詞句、數字用阿拉伯數字、三段式回報
- 詳見 `references/WRITING_ZH.md`

## 七之五、多 Agent 共同規則

跑多個 Hermes profile 的團隊：

- 共同規則**單一來源**（短核＋索引＋正文），個人記憶只留角色專屬
- 開工只帶短核＋索引，**按需載入**正文，不整包重讀
- 使用者說「以後不要再犯」→ 當天寫入記憶，隔日蒸餾進共同檔；不另開第二套檔
- 詳見 `references/MULTI_AGENT_RULES.md`

---

## OpenRouter／Agnes Key：瀏覽器自取（重要）

詳見 `references/API_KEYS_BROWSER.md`。

1. **範圍**：只自動處理 **OpenRouter**、**Agnes**（**不含** Telegram bot）。
2. **預設 Google 登入**這兩個服務。
3. agent 用 **Chrome DevTools MCP 操控已登入 profile 的瀏覽器**（固定 user-data-dir + CDP，常見 9222）。
4. 禁止陌生瀏覽器（無痕、空 profile、未登入 chrome-debug、雲端乾淨 session）；只准使用者已登入 profile。
4b. Chrome／CDP 若有限制（port 綁不上、分頁過多、2FA、UI 改版）必須依 `API_KEYS_BROWSER.md` 克服，**不要**被限制卡住就放棄或換陌生瀏覽器。
5. 拿到後寫入對應 profile 的 `.env`（`OPENROUTER_API_KEY`、`AGNES_API_KEY`），對話勿完整貼 key。
6. OpenRouter 另用瀏覽器抓 Hermes 用量前 10 寫 `fallback_providers`。

apply 腳本負責環境與 MCP；**實際點擊取 key 由 agent 依文件執行**（使用者說「弄好 key」就要做完，不是只丟網址）。

## 預裝技能與語音

詳見 `references/PRELOAD_SKILLS.md`。

apply 會：
1. 確認未 opt-out bundled
2. 把 `hermes-tw-setup` 裝進主 skills
3. 官方 optional：`duckduckgo-search`（免 API 備援）
4. **Office**：docx／xlsx／pptx／pdf（缺則 Hub 或 productivity 副本）
5. **免費生圖**：`agnes-image-generation` + `AGNES_API_KEY`（Agnes AI，氛圍／寫實）
5b. **Superpowers** 工作方法技能包 + **holographic 強化記憶**
5c. **前端程式碼生圖**：`frontend-design`、`canvas-design`、`algorithmic-art` + Chrome 截圖（排版／資訊圖）
6. TTS 預設台灣女聲 `zh-TW-HsiaoChenNeural`（可改男聲）；STT `language: zh`（以上都只在 `--with-voice` 時套用）
7. **不**預裝客戶個案 skill（如 client-*）（偵測到只報告不刪）

### 記憶：holographic 是外掛，不是內建

上游 2026-10 把它搬到 plugin catalog。部署端要自己裝一次：

```bash
hermes plugins install holographic --enable
hermes memory status          # 應顯示 provider holographic
```

`plugins.hermes-memory-store`（含 `auto_extract`）這個設定鍵沒變，舊設定可直接沿用。本機資料仍在 `$HERMES_HOME/memory_store.db`。

`apply` 會先看外掛在不在；隔離或 Docker 模式不會代裝，只印指令。

---

## 八、檢查清單（check 輸出）

**每一個 NO 都要附修復指令**（腳本 `default_fix_hints` + `MANUAL_STEPS.md`）。

1. Hermes Agent 版本 ≥ 0.23.0  
2. 原生繁中 locale（`locales/zh-hant.yaml`）在位  
3. timezone Asia/Taipei；display.language zh-hant  
4. SOUL／MEMORY 核心行為已寫  
5. Telegram bot token 已設（有副 profile 時兩隻、且不同）  
6. 模型設定；OpenRouter fallback 在前 10 內  
7. web anysearch；`mcp_servers.anysearch` 已設定  
8. Chrome DevTools MCP + CDP OK  
9. 開機自啟  
10. 休眠已關（或已警告）  
11. Telegram 指令描述繁中（原生 locale）  
12. Superpowers 已裝；holographic 外掛已裝且 provider 已開  
13. Office／Agnes 技能；Agnes key 有則 OK、無則印取 key 指令  
14. Telegram `rich_messages: true` 且 **streaming 關閉**（表格穩定）  
15. 表格紅線文件在位（`TELEGRAM_RICH.md` 含寫表格式紅線章節）  
16. 對外文案下限（選配）在位（`WRITING_ZH.md`；SOUL 已含中文母語模型加寫規則）  
17. 金鑰單一來源與 Chrome 分頁衛生規則已寫入 SOUL（`SOUL-TW.md` 對應段落，apply 會自動追加）  
18. 多 agent 環境：`MULTI_AGENT_RULES.md` 在位（單 profile 部署可略）

---

## 九、apply 建議順序

1. 偵測 OS 與版本；繁中 locale  
2. SOUL／MEMORY  
3. （選配）建立／修正 `side` + external_dirs  
4. 搜尋 anysearch（MCP 檢查）  
5. 預裝 skill（Office、Agnes、frontend、Superpowers）+ holographic  
6. 模型引導（訂閱 OAuth + OpenRouter key）— **給完整指令**  
7. **瀏覽器抓 Hermes 用量前 10** → 寫 fallback  
8. （有副 profile 時）雙 bot 教學與 token 檢查 — **BotFather 逐步指令**  
9. Chrome DevTools MCP + CDP  
10. 自啟 + 禁休眠（經同意；印系統指令）  
11. 重啟 gateway（繁中與 rich／streaming 生效）  
12. 最終 check；未過逐條印指令  

---

## 十、相關技能

- `anysearch-power-use`：進階搜尋（可選）  
- 官方：`hermes model`、`hermes fallback`、`hermes profile`、`hermes mcp`、`hermes plugins`、`hermes memory`  
- Superpowers 來源：https://github.com/obra/superpowers  
- 行為規範（皆為選配慣例，可整份刪除）：`references/WRITING_ZH.md`、`references/MULTI_AGENT_RULES.md`、`references/DELIVERY_QA.md`

---

## 交付、Telegram 富訊息與品管

- **Telegram 表格穩定包**（apply 寫入）：
  - `telegram.extra.rich_messages: true`
  - `telegram.extra.rich_drafts: false`
  - `streaming.enabled: false`
  - `display.platforms.telegram.streaming: false`
  - 結構化內容**表格優先**；表前空行；成功＝設定＋API＋**目視格子**。見 `references/TELEGRAM_RICH.md`。
- **繁中介面**：`display.language: zh-hant`；上游 locale 已含工具進度與選單，重啟 gateway 即生效。
- **交付後確認**：主動問使用者是否符合需求，不符就改到對齊。
- **檔案交付前**：派**獨立 subagent 做純視覺 QA**（逐頁看圖）。**不是**規定檔案要由 subagent 產出。見 `references/DELIVERY_QA.md`。
- **依賴模型**：隨包 + 網路（GitHub／Hub）。禁止把作者本機路徑當必備來源。見 `references/NETWORK_SOURCES.md`。

## 十一、發佈與安全

- 倉庫：https://github.com/s94084sammy/hermes-tw-setup  
- 版本庫不得包含 `.env`、token 或私人部署設定  
- 金鑰僅寫入本機 Hermes 環境；對話中勿完整揭露密鑰  
