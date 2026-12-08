# 釘死的第三方來源

apply 不抓「當下最新」。下列值與 `scripts/baseline.py` 常數同步；改一處就要改另一處。

| 來源 | 釘法 | 值 |
|------|------|------------------|
| PyYAML | pip 版本範圍 | `PyYAML>=6.0.1,<7` |
| Chrome DevTools MCP | npm 精確版本 | `chrome-devtools-mcp@1.15.0` |
| Superpowers | git tag + 提交 | `v7.0.2` / `22f0b463e7a5e579904dd6211a520321035526f7` |
| Office／前端技能 | `anthropics/skills` 提交 | `c82f95bc9d46711013adb11f692bcd915f559ce0` |
| holographic 記憶 | plugin catalog 條目 | catalog 內 `holographic.yaml`（v0.28.0，`4a794f86f3f9704b15752d702e425753047c5f9d`） |

Hermes Agent 本體版本另行閘門：`HERMES_MIN_VERSION = (0, 23, 0)`，對齊 `v0.23.2 (2026.9.24)`。

升級釘版：先核對上游發行與變更，改本表與 `baseline.py` 常數，再跑隔離測試。

不要：

- `git clone` 預設分支頭
- `npx …@latest`
- `hermes skills install … --yes` 當未釘來源的後門
- 把 `hermes plugins install <name>` 不加版本當成長期解法；catalog 條目自帶 sha，升級時要一起核對
