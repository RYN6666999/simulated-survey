# 模擬市調（synthetic-panel）

100 個 AI 虛擬消費者，在花錢前篩文案鉤子。輸出「候選之間的相對排名」，不預測絕對成績。

## 架構（模組化：core 純邏輯，adapters 零計分公式）

```
panel_core/          # 純邏輯，不碰網路、不載模型
├── rng.py           # seed 吃完整內容雜湊（不可用長度）
├── personas.py      # 100 人檔，決定論生成
├── anchors_v2.py    # 中文錨定句 60 句長口語（極端句測試 10/10 過關）
├── elicit.py        # 台詞 → 錨定句比對 → PMF（先寫話再比，方向不可反）
├── ssr.py           # PMF 聚合（絕不整數化）
├── stats.py         # 排名只認 Top2Box + bootstrap CI
├── report.py        # 憲法輸出（人話數字、藥方打碼、AI建議標「假設」）
└── panel.py         # create / build_prompts / ingest / score / compare

adapters/            # 只做 IO，計分一律呼叫 panel_core
├── embedding.py     # paraphrase-multilingual-MiniLM-L12-v2（定案）
├── runner.py        # create→prompts→(LLM)→ingest→score 流程
├── store.py         # 專案 JSON 存取
├── report.py        # 報告組裝
├── cli.py           # panel fetch/create/run/score/report/compare/followup
├── api.py           # FastAPI /api/*（HTML 前端走這裡）
├── social_fetch.py  # Threads / YouTube 單篇真實留言擷取（正常瀏覽量，零計分）
└── mcp_server.py    # MCP 5 工具（stdio 先行，2.x MCPServer）
```

## 鐵律（違反 = 數字分家 = 產品死亡）
1. adapters 不准出現任何計分公式，一切呼叫 panel_core
2. seed 必須吃完整內容雜湊，不是長度
3. 先寫台詞，再比錨定句——不准先算 intent 再抽台詞
4. SSR 輸出 PMF 五維，絕不整數化
5. panel_run 預設 mode="prompts"，不預設燒 token
6. 對外永不講絕對值，只講相對排名
7. AI 建議永遠標「假設，未經面板驗證」，綠燈只由面板給

## 驗證狀態
- ✅ D 批次：三個致命錯誤修復皆有測試鎖住（tests/test_d_batch.py）
- ✅ E 批次：CLI 全流程 + MCP 冒煙（tests/test_e_batch.py）
- ✅ 錨定句第三輪：極端句 10/10、LLM 風格長台詞 4/4（mem/2026-11-26/anchor-peak-test-round3）
- ⏳ 最終關：真 LLM 100 人版全流程（需 OPENAI_BASE_URL + key）
- ⚠️ anchors_v2.VALIDATED = False（等最終關通過才設 True）

## 快速開始
```bash
pip install -r requirements.txt
python -m tests.test_d_batch
python -m tests.test_e_batch
python adapters/cli.py fetch "https://www.threads.com/@raymond0917/post/DXenwoQkQwK" --limit 15 --out refs.json
python adapters/cli.py create --topic "健身課" --audience "台北市上班族" --file hooks.txt --context "品牌背景小卡"
python adapters/cli.py run <project_id> --mode prompts   # 不燒 token
python adapters/cli.py report <project_id>
python adapters/cli.py followup <project_id> --variant B --limit 5
```
