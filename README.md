# 模擬市調（synthetic-panel）

> **一句話講完這個專案在幹嘛：**  
> 在你真正花錢投廣告、拍片或發貼文之前，先找 **100 個 AI 虛擬消費者** 幫你試看幾條候選文案，告訴你**「哪一條比較會贏」**以及**「輸的那幾條到底死在哪裡」**。

---

## 為什麼需要做這個專案？（要解決的痛點）

做行銷、拍短影音、寫社群貼文時，最常遇到的問題就是：手上有 2 到 5 個不同版本的開場白（文案鉤子），但不知道哪一條最吸引目標受眾。

以前只有兩種選擇，各有各的麻煩：
1. **直接花錢投廣告 A/B Test**：最準，但要燒預算、等數據，測試成本高。
2. **直接問單一 AI「哪條比較好？」**：AI 通常只會給很客套的評語，或是隨便打個「這條 85 分、那條 82 分」，參考價值很低。

**這個 repo 要完成的目標**，就是打造一個**「低成本、可重複、講真話的 100 人模擬市調面板」**：
- 不去猜這條文案上線後「一定會有幾 % 轉換率」（我們不預測絕對成績）。
- 而是穩定模擬出 100 位不同背景的目標受眾，讓他們分別看過候選文案、用自己的話反應，最後幫你排出**「候選文案之間的相對排名」**，把明顯會輸的淘汰掉，只把最有勝算的拿去花錢投放。

---

## 這個系統具體是怎麼運作的？

整個流程就像在電腦裡開一場「100 人的線上焦點團體座談（Focus Group）」，分成五個步驟：

### 1. 組建 100 位背景各異的虛擬受眾（`personas.py`）
只要輸入你的主題（例如：`健身課`）和目標客群（例如：`台北市上班族`），系統就會穩定生出 100 位年齡、性別、地區、職業與說話習慣都不同的虛擬消費者。  
同一組設定每次生出來的 100 個人都完全一致，不會這次找 A 群人測、下次換 B 群人，確保比較基準公平。

### 2. 先逼 AI「說人話」反應，不准直接打分數（`elicit.py`）
讓這 100 位虛擬消費者像平常滑手機一樣，逐一看到你的候選文案，並用他們自己的人設口吻寫出真實第一反應（例如：「這跟我有什麼關係，滑走」或「欸這個加班痛點有打到我，會想點進去看」）。  
**為什麼不直接叫 AI 打 1～5 分？** 因為語言模型直接打分數很容易全部給 4 分，根本分不出高下；先逼它寫出具體台詞，態度的好壞才會露餡。

### 3. 把「台詞」換算成客觀的傾向分布（`anchors_v2.py` + `embedding.py` + `ssr.py`）
收集到 100 句台詞後，系統不會人工亂猜誰喜歡、誰討厭，而是透過多語系語意向量模型（`paraphrase-multilingual-MiniLM-L12-v2`），把每句台詞拿去跟 **60 句事先校準過的標準中文口語錨定句**（涵蓋 6 個評估維度 × 1～5 分強度）做語意比對，算出一份機率分布（PMF），再彙整成這條文案的整體買單程度。

### 4. 只比相對名次，差距太小就直接叫停（`stats.py` + `report.py`）
系統用統計檢定（Top2Box + 成對 Bootstrap 信賴區間）判斷誰贏誰輸，並遵守**「人話報告原則」**：
- 不丟出艱澀統計名詞，直接告訴你：「**第 A 條會贏（100 個人裡 46 個人選它）**」。
- 如果第一名跟第二名差距太小、在統計上分不出勝負，報告會老實告訴你：「**兩條差距很小，先別選，跑改版再測一次**」，不讓你憑運氣盲選。
- 把落選文案最傷人的幾句**負評台詞（killer quotes）**抓出來給你看，讓你知道受眾到底被哪句話勸退。
- 如果 AI 順便給了修改建議，系統強制標註「**假設，未經面板驗證**」，必須把改好的文案重新丟進 100 人面板再測一次並勝出，才算真正過關。

### 5. 針對負評者深度追問（`followup`）
如果你看到某條文案被很多人嫌棄、想不通為什麼，可以像真實訪談一樣，指定針對「對某條文案給負評的前 N 位虛擬受眾」繼續追問細節，問出更具體的修改方向。

---

## 理論基礎：根據什麼論文做的？為什麼這樣做有效？

這套系統的核心計分方法（SSR），是實作自 2025 年 10 月由 **Benjamin F. Maier 等人（PyMC Labs 與 Colgate-Palmolive 團隊）** 發表的論文：  
> **《LLMs Reproduce Human Purchase Intent via Semantic Similarity Elicitation of Likert Ratings》**（[arXiv:2510.08338](https://arxiv.org/abs/2510.08338)）

### 為什麼這套原理會有效？

1. **直接叫 AI 打分數一定失準，但叫 AI「演人講話」很準**  
   論文指出，如果直接問大型語言模型「1 到 5 分你給幾分？」（Direct Likert Rating），LLM 會出現嚴重的「客套與居中偏誤」——分數常擠在 3 或 4 分，根本分不出兩條文案誰好誰壞。  
   相反地，讓虛擬角色先用自然語言說出「我為什麼想買／不想點」的自由感想，是語言模型最擅長、也最能反映人設差異的能力。

2. **用「語意距離」換算機率分布，避開人工或模型的打分偏見**  
   論文提出的 **SSR（Semantic Similarity Rating，語意相似度評分）**，做法是先把台詞轉成語意向量（Embedding），再去跟 1～5 分的標準參考句（錨定句）算相似度，最後轉成 5 維度的機率分布（PMF）。這樣既不用叫 LLM 硬選數字，又能把口語態度穩定量化。  
   在本專案的 [`panel_core/elicit.py`](panel_core/elicit.py) 中，也嚴格對齊論文的**扣基底法**：每個評估維度會先扣除該組最低相似度，消除所有句子共有的背景雜訊，讓台詞沒提到的無關維度自動靜音，不稀釋真正的態度訊號。

3. **大規模真人資料驗證過的效果**  
   論文團隊在 **57 份真實消費品市調、共 9,300 筆真人受訪資料** 上做對照測試，結果顯示 SSR 方法達到了**約 90% 的真人再測信度（test-retest reliability）**，且產出的分數分布高度貼近真實人類受眾（Kolmogorov-Smirnov 相似度 > 0.85），同時還附帶「為什麼買單／為什麼拒絕」的質性台詞，比單純看分數更有用。

---

## 最終想達成什麼里程碑？

1. **核心引擎與多種操作介面（已完成）**：
   - **純邏輯計分核心（`panel_core/`）**：不連網路、不載模型，確保無論從哪裡呼叫，算出來的分數與統計結果完全一致。
   - **多種使用方式（`adapters/`）**：支援命令列（CLI）、網頁視覺化介面（FastAPI + HTML 前端）以及給 AI Agent 呼叫的 MCP 工具，並可先擷取 Threads / YouTube 真實留言當作背景參考。
2. **真實語言模型 100 人端到端實測（已完成）**：
   - 已使用真實 LLM（`gpt-oss-120b`）搭配 Embedding 模型跑完 100 人 × 3 條文案與負評追問，確認分數分布合理、`anchors_v2.VALIDATED` 已通過驗證。
3. **真實投放成效校準（下一步目標，見 `docs/TESTPLAN.md`）**：
   - 拿過去已經實際投放過、有真實點擊／轉換成績的舊文案丟進面板跑排名，驗證「面板排出的相對名次」與「真實世界投放結果」是否高度相關（目標 Spearman $\rho \ge 0.5$）。

> **誠實邊界**：這個工具用來「低成本篩掉爛文案、挑出相對較好的候選」，不能取代真實市場的投放測試，也不保證跨產業的絕對轉換率。

---

## 架構（模組化：core 純邏輯，adapters 零計分公式）

```text
panel_core/          # 純邏輯，不碰網路、不載模型
├── rng.py           # seed 吃完整內容雜湊（不可用長度）
├── personas.py      # 100 人檔，決定論生成（支援 audience / topic 條件化）
├── profiles.py      # 多面向 Profile 註冊表（offer / reels_hook / workflow_funnel）
├── anchors_v2.py    # offer 預設面向中文錨定句 60 句長口語（極端句測試 10/10 過關）
├── profile_reels.py # reels_hook 短影音前 3 秒留存 30 句錨定句與提問模板
├── profile_workflow.py # workflow_funnel 人因工作程序 30 句錨定句與分步模板
├── funnel.py        # 輕量漏斗步進、歷史隔離與 Early Drop-off 流失統計
├── elicit.py        # 台詞 → 錨定句比對 → PMF（先寫話再比，方向不可反）
├── ssr.py           # PMF 聚合（絕不整數化）
├── stats.py         # 排名只認 Top2Box + 成對 bootstrap CI
├── report.py        # 憲法輸出（人話數字、藥方打碼、AI建議標「假設」）
└── panel.py         # create / build_prompts / ingest / score / compare

adapters/            # 只做 IO，計分一律呼叫 panel_core
├── embedding.py     # paraphrase-multilingual-MiniLM-L12-v2（定案）
├── runner.py        # create→prompts→(LLM)→ingest→score 流程（含漏斗與退避重試）
├── store.py         # 專案 JSON 存取
├── report.py        # 報告組裝
├── cli.py           # panel fetch/create/run/score/report/compare/followup（支援 --profile）
├── api.py           # FastAPI /api/*（含 /api/profiles）與網頁前端入口
├── static/          # HTML 前端介面（index.html，支援面向切換）
├── social_fetch.py  # Threads / YouTube 單篇真實留言擷取（零計分）
└── mcp_server.py    # MCP 5 工具（stdio 模式）
```

---

## 鐵律（違反 = 數字分家 = 產品死亡）

1. `adapters` 不准出現任何計分公式，一切呼叫 `panel_core`
2. `seed` 必須吃完整內容雜湊，不是長度
3. 先寫台詞，再比錨定句——不准先算 intent 再抽台詞
4. SSR 輸出 PMF 五維，絕不整數化
5. `panel_run` 預設 `mode="prompts"`，不預設燒 token
6. 對外永不講絕對值，只講相對排名
7. AI 建議永遠標「假設，未經面板驗證」，綠燈只由面板給

---

## 驗證狀態

- ✅ **D 批次**：核心邏輯與三個致命錯誤修復皆有測試鎖住（`tests/test_d_batch.py`）
- ✅ **E 批次**：CLI 全流程 + 報告串接驗證（`tests/test_e_batch.py`）
- ✅ **MCP 實測**：`stdio` 模式 5 工具端到端測試通過
- ✅ **錨定句第三輪**：極端句 10/10、LLM 風格長台詞 4/4
- ✅ **M4 真 LLM 100 人全流程**：已完成端到端實測（`anchors_v2.VALIDATED = True`）
- ✅ **M5 網頁前端**：`adapters/static/index.html` 已串接 `/api/*`（含 `/api/profiles` 多面向切換）
- ✅ **多面向 Profile 擴展（`reels_hook` / `workflow_funnel`）**：通過單調性、漏斗歷史隔離、Early Drop-off 與不變量對抗模擬 7 項全綠測試（新面向 `validated=False` 待真實資料校準）
- ⏳ **最終外部校準**：拿真實歷史投放成效／短影音留存／SOP 實測對比面板排名，目標 Spearman $\rho \ge 0.5$

---

## 快速開始

```bash
pip install -r requirements.txt
python -m tests.test_d_batch
python -m tests.test_e_batch

# 1. （選用）擷取真實社群貼文留言當作受眾參考
python adapters/cli.py fetch "https://www.threads.com/@raymond0917/post/DXenwoQkQwK" --limit 15 --out refs.json

# 2. 建立市調專案
python adapters/cli.py create --topic "健身課" --audience "台北市上班族" --file hooks.txt --context "品牌背景小卡"

# 3. 產生 100 位受眾的提問 Prompt（預設不燒 token）
python adapters/cli.py run <project_id> --mode prompts

# 4. 產出白話報告與負評追問
python adapters/cli.py report <project_id>
python adapters/cli.py followup <project_id> --variant B --limit 5
```

若要開啟網頁操作介面，可啟動 FastAPI 伺服器後打開瀏覽器：
```bash
uvicorn adapters.api:app --reload
```
