# 預裝技能政策（台灣通用基線）

## 來源原則

優先：**發行包 bundled** 與 **網路（釘版 git／官方 optional）**。不依賴開發者本機 `~/.hermes/skills` 其它目錄。詳見 `NETWORK_SOURCES.md` 與 `PINNED_SOURCES.md`。

## 原則

1. 保留 Hermes **官方 bundled** 技能（不要 `.no-bundled-skills` 除非使用者明確 opt-out）。
2. 加裝少量**中性、高頻**技能；不預裝任何客戶／公司個案 skill。
3. 副 profile 透過 `external_dirs` 共用主 skills，不必重複大包複製。

## A. 官方 bundled

- 新建 profile：`hermes profile create` 預設會 seed。
- check：主 skills 目錄存在，且**沒有**根目錄 `.no-bundled-skills` 標記（除非使用者刻意）。
- 若 opt-out 過又想恢復：`hermes skills opt-in`（見官方）。

## B. 台灣基線建議（apply 會確保）

| 技能 | 用途 | 安裝方式 |
|------|------|----------|
| `hermes-tw-setup` | 本基線 check／apply | 複製本 skill 目錄到 `$HERMES_HOME/skills/hermes-tw-setup` |
| `duckduckgo-search` | 免 API 搜尋備援 | `hermes skills repair-official duckduckgo-search --restore --yes` |
| `agnes-image-generation` | **免費生圖預設**（Agnes AI） | **發行包** `bundled/agnes-image-generation`；`.env` 設 `AGNES_API_KEY` |

### B2. 常見 Office 檔案（**預裝、缺則自動裝**）

| 能力 | 接受技能名 | 優先來源 |
|------|-----------|----------|
| Word | `docx` | 釘版 `anthropics/skills`（`skills/docx`）；備援：本機 `hermes-agent/skills/productivity/docx` |
| Excel | `xlsx` / `spreadsheet` | 釘版 `anthropics/skills`（`skills/xlsx`） |
| PowerPoint | `pptx` / `powerpoint` | 釘版 `anthropics/skills`（`skills/pptx`）；備援：本機 `productivity/powerpoint` |
| PDF | `pdf` / `nano-pdf` | 釘版 `anthropics/skills`（`skills/pdf`）；備援：本機 `productivity/pdf` |

check 四類各至少一個；apply 呼叫 `ensure_office_skills`。


## C. 禁止預裝（通用包）

- 任何客戶個案 skill（client-* 等）、公司內部 skill
- 沒有金鑰就必定失敗、且無免 key 路徑的付費專用包

## 檢查項 ID

- `default.skills.bundled_ok`
- `default.skills.preload.hermes_tw_setup`
- `default.skills.preload.duckduckgo`
- `default.skills.client_detected`（僅提示：偵測到個案 skill 不刪，通用基線不負責）


## B4. 前端程式碼生圖（與 Agnes 互補）

**路線**：HTML／CSS／SVG／Canvas／p5 寫畫面 → Chrome DevTools MCP 截圖成 PNG。  
適合：資訊圖、圖卡、封面、UI 示意、文字要清楚的圖。  
Agnes：寫實／氛圍／插畫感點陣圖。

| 技能 | 釘版來源 | 用途 |
|------|-----------|------|
| `frontend-design` | 釘版 `anthropics/skills`（`skills/frontend-design`） | 高質感前端版面 |
| `canvas-design` | 釘版 `anthropics/skills`（`skills/canvas-design`） | Canvas 視覺構圖 |
| `algorithmic-art` | 釘版 `anthropics/skills`（`skills/algorithmic-art`） | p5.js 生成藝術 |
| `p5js`（bundled 若有） | Hermes creative | 互動／生成圖 |

check：上述三項（`frontend-design`、`canvas-design`、`algorithmic-art` 或 `p5js`）各自檢查是否安裝。  
apply：從釘版 `anthropics/skills` 複製；失敗則報告，不回落到未釘的 Hub。


## B5. Superpowers（工作方法）

- 來源：**網路** 釘 tag 的 `git clone`（見 `PINNED_SOURCES.md`；可選 vendoring 到 `bundled/superpowers`）
- apply：核對提交後安裝到 `$HERMES_HOME/skills/superpowers/`
- **不**依賴作者或其它機器上的本機 skill 目錄
- 用途：計畫、驗證、少犯錯
- **不**做 skill 裁剪（一般人太難）；bundled 全留

## B6. 強化記憶（免額外套件費優先）

- 內建 MEMORY.md／USER.md 維持開啟（`memory.memory_enabled: true`）
- 外部 provider 預設開 **holographic**（catalog 外掛、本機 SQLite、免 API key）
- 2026-10 起已搬出核心，先 `hermes plugins install holographic --enable` 再設 provider
  ```yaml
  memory:
    provider: holographic
    memory_enabled: true
  ```
- 進階（不預設強制）：Hindsight／ByteRover／Honcho 等需額外帳號或服務
- check：`memory.memory_enabled` 未關閉、`memory.provider` 非空，且若為 `holographic` 時外掛已於 `hermes plugins list` 註冊（已有其他外部 provider 也算強化通過）
