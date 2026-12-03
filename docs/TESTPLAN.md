# 測試計劃

> 原則：面板只驗「相對排名」，永不驗絕對值（憲法第 6 條）。

## 驗證階梯

1. ✅ 錨定句極端句測試 10/10（已過，見腦庫 anchor-peak-test-round3）
2. ✅ 真 LLM 100 人版端到端（ROADMAP M4）：`gpt-oss-120b` + `MiniLM-L12-v2` 完成 100 人 × 3 條文案與負評追問，Top2Box 落於 0.41–0.46（`offer` 面向 `VALIDATED = True`）
3. ✅ 多面向擴展回歸與不變量對抗測試（2026-12-03）：`reels_hook`（短影音前 3 秒留存）與 `workflow_funnel`（人因漏斗 + Early Drop-off）30 句錨定庫通過 MiniLM 單調性與全譜系不變量測試（`validated = False`，誠實標記待真實數據校準）
4. ⏳ 真實成效校準：面板排名 vs 實際投放／短影音留存／SOP 實測結果，Spearman ρ ≥ 0.5 過關

## 誠實邊界
- 校準只驗相對排名，不驗絕對值
- 案例來源侷限時，跨產業外推性未驗證
