# 階段化路線圖（Muse 動工依據）

## 已完成（本輪 Genspark session，2026-11-26）
- [x] D 批次：panel_core 八模組（rng/personas/anchors_v2/elicit/ssr/stats/report/panel）
- [x] E 批次：三 adapter（cli/api/mcp_server）+ runner/store/embedding
- [x] 錨定句三輪實測：4/10 → 8/10 → 10/10（極端句關卡通過）
- [x] 文案憲法 7 條（mem/2026-11-26/synthetic-panel-pitch-grilling）

## Muse 待做（按優先序，模組間互不依賴，可並行）
### M1: extern/base_rates（半天）
- 來源：data.gov.tw 主計總處家庭收支調查（CC BY 4.0，免費可商用）
- 產出：`extern/base_rates/2025_家庭收支.yaml`（可支配所得分組戶數、消費結構）
- 鐵律：外部資料只當 prior，不得進計分公式
- 每筆必帶：來源 URL / 抓取日 / 版本
### M2: personas.py 真實分布抽樣（半天，依賴 M1）
- 改寫 `build_panel()`：年齡/所得按真實分布抽樣
- 保持決定論（seed 綁 audience），現有測試不得 break
### M3: MCP stdio 過 Inspector（1 小時）
- `mcp dev adapters/mcp_server.py` 或 npx @modelcontextprotocol/inspector
- 5 工具逐一呼叫測試，通過後上 streamable-http
### M4: 真 LLM 端到端（2 小時，需 OPENAI_BASE_URL + key）
- 跑 2-3 條真文案 × 100 人 → 台詞 → V2 池評分
- 對照真人基準：Top2Box 約 7 成；長期 <50% = 錨定句錯
- 通過 → anchors_v2.VALIDATED = True
### M5: HTML 前端接 /api/*（依 M4 後）
- 遵守文案憲法 7 條（一個畫面一個按鈕、數字換人話、藥方打碼）

## 驗收規則
每個 M 做完跑 `python -m tests.test_d_batch && python -m tests.test_e_batch`，全綠才算完。M4 完成加跑 100 人版真文案測試。
