# 模擬市調（synthetic-panel）To Do List

> 本清單整合自 `README.md`、`docs/ROADMAP.md`、`docs/TESTPLAN.md` 與目前程式碼實際盤點結果（2026-11-29）。

---

## 已完成（Done）

- [x] **D 批次：核心純邏輯層 `panel_core/`（8 模組）**
  - `rng.py`：以完整內容雜湊產生決定論 seed
  - `personas.py`：100 位虛擬受訪者人檔生成
  - `anchors.py` / `anchors_v2.py`：中文 6 維度 × 1–5 分錨定句庫（`anchors_v2` 為 60 句長口語）
  - `elicit.py`：prompt 建置與「台詞向量 → 錨定句比對 → 5 維 PMF」
  - `ssr.py`：PMF 聚合與 Top2Box / Bottom2Box 統計（不整數化）
  - `stats.py`：Top2Box 排名與 bootstrap 信賴區間
  - `report.py`：憲法輸出（人話票數、藥方打碼、AI 建議標註「假設，未經面板驗證」）
  - `panel.py`：`create` / `build_prompts` / `ingest` / `score` / `compare` / `report`
- [x] **E 批次：外部介面層 `adapters/`**
  - `cli.py`：CLI 指令（`create` / `run` / `score` / `report` / `compare`）
  - `api.py`：FastAPI `/api/*` 端點
  - `mcp_server.py`：MCP 5 工具（stdio 模式）
  - `runner.py`、`store.py`、`report.py`、`embedding.py`
- [x] **錨定句極端句測試**：三輪實測通過（4/10 → 8/10 → 10/10）
- [x] **基礎測試與文件**
  - `tests/test_d_batch.py`（已可通過）
  - `tests/test_e_batch.py`（已撰寫）
  - `README.md`、`docs/ROADMAP.md`、`docs/TESTPLAN.md`

---

## 準備要做但還沒做（To Do）

### 0. 環境與接線整理（前置/技術債）
- [x] **建立 Python 虛擬環境並安裝依賴**：已建立 `.venv` 並安裝 `requirements.txt`（65 個套件），`tests/test_d_batch.py` 與 `tests/test_e_batch.py` 皆已全綠通過
- [x] **確認 `panel.py` / `elicit.py` 接線到 `anchors_v2`**：已將 `panel_core/panel.py` 與 `panel_core/elicit.py` 改為匯入 `anchors_v2`（並將 `panels_validated` 綁定 `anchors_v2.VALIDATED`）
- [x] **對齊 Embedding 模型文件描述**：已將 `README.md` 對齊 `adapters/embedding.py` 實作的 `paraphrase-multilingual-MiniLM-L12-v2`
- [x] **修復 P0 報告斷線與空殺傷台詞 Bug**：已於 `adapters/runner.py` 匯出 `build_report`，並於 `panel_core/panel.py` 串接 `quotes` 負向台詞排序，通過 `test_e_batch.py` 驗證

### 1. 核心改良與路線圖任務
- [x] **P1-1：升級 SSR 計分邏輯（扣減基底相似度 & 解決無關維度稀釋）**（已對齊 Maier et al. 2025 於 `elicit.py` 實作分組扣最低基底）
- [x] **P1-2：落實 `audience` 與 `topic` 輕量條件化**（已於 `personas.py` 推導年齡／性別／地區／職業約束，並將產品背景與話量 `verbosity` 寫入 `elicit.py` Prompt）
- [x] **P1-3：成對比較統計（Paired Bootstrap）與 API 重試韌性**（已於 `stats.py`/`panel.py`/`report.py` 實作 `paired_top2box_diff_ci`，並於 `runner.py` 加入 3 次退避重試）
- [~] ~~**M1 + M2：主計總處家庭收支調查母體抽樣**~~（**已決定跳過**：工程複雜度高、對細分廣告受眾投報率低，已由 P1-2 直接受眾條件化取代）
- [x] **M3：MCP stdio 過 Inspector / 真實協定實測**（已透過 MCP `stdio_client` 端到端實測 5 工具：`panel_create`、`panel_run`、`panel_report`、`panel_compare` 全數通過）
- [x] **M4：真 LLM 100 人版端到端實測**（已完成：`9d1db7fa`，`gpt-oss-120b` + `MiniLM-L12-v2` 跑完 100 人 × 3 條文案 + 5 人負評追問，Top2Box 落於 `0.41–0.46`，`anchors_v2.VALIDATED` 已設為 `True`）
- [x] **M5：HTML 前端接 `/api/*`**（已完成：`adapters/static/index.html` + `adapters/api.py` `/` 與 `/api/panel/{pid}/run`、`/api/panel/{pid}/followup`、`/api/fetch`，嚴格遵守文案憲法 7 條）
- [x] **多面向 Profile 擴展（`offer` / `reels_hook` / `workflow_funnel`）**：已完成 `panel_core/profiles.py`、`profile_reels.py`、`profile_workflow.py`、`funnel.py`（含 Early Drop-off 與歷史嚴格隔離），CLI / API / 前端選單已接線，7 項回歸與不變量對抗測試全數通過（`reels_hook` 與 `workflow_funnel` 之 `validated` 旗標維持 `False` 待真實資料校準）

### 2. 外部校準驗證（`docs/TESTPLAN.md`）
- [ ] **真實投放成效校準（`offer`）**：以舊行銷投放資料對比面板相對排名，目標 Spearman $\rho \ge 0.5$
- [ ] **真實 Reels 留存與 SOP 漏斗實測校準（`reels_hook` / `workflow_funnel`）**：以真實短影音 3 秒留存率與實際 SOP 流程測試通過後，再將對應面向 `validated` 設為 `True`
