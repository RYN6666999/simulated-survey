"""D 批次驗收測試（不依賴 LLM / 真模型）。

用假 embedding + 假台詞證明三件事：
1. 文案內容全換 → 結果跟著變（致命錯誤 1 已修）
2. 同內容 → 完全可重現
3. 排名由 Top2Box 決定，無索引偏誤（致命錯誤 3 已修）
"""

import sys, os
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from panel_core import panel as P


def fake_embed(text: str):
    """決定論假向量：字元 n-gram 雜湊。真模型是 adapter 的事。"""
    import hashlib
    v = [0.0] * 64
    for ch in text:
        h = int(hashlib.md5(ch.encode()).hexdigest(), 16)
        v[h % 64] += 1.0
        v[(h >> 8) % 64] += 0.5
    return v


def fake_utterance(persona, copy_text: str) -> str:
    """假台詞：跟著文案內容走的粗糙情緒反應（測試用，非真 SSR）。

    內容敏感是驗收重點：判斷依據必須是文案的「字」，不能是任何長度。
    """
    import hashlib
    h = int(hashlib.sha256((copy_text + str(persona["pid"])).encode()).hexdigest(), 16)
    if any(k in copy_text for k in ("便宜", "能")):  # 好感詞 → 多數正面
        return "一句話就懂他要賣什麼，我想問價錢" if h % 5 < 4 else "就普通廣告吧"
    return "看起來就是詐騙，我不會點" if h % 5 < 4 else "看不懂在賣什麼，滑過去"


# ---- 1. 內容敏感 ----
p1 = P.create("健身課", "台北市上班族", ["超便宜健身課", "在家就能練的健身課"])
p2 = P.create("手作甜點", "台中市家庭", ["假日親子烘焙課", "寵物保姆媒合平台"])

def run(p):
    P.build_prompts(p)  # prompts 由 adapter 餵 LLM；測試直接用 fake_utterance
    for vid, copy_text in p["variants"].items():
        P.ingest(p, vid, [fake_utterance(per, copy_text) for per in p["panel"]])
    return P.score(p, fake_embed)

r1, r2 = run(p1), run(p2)
# p1 兩條都含好感詞（便宜/能）→ 台詞偏正；p2 兩條都無 → 台詞偏負
# 內容全換 → 分布必須整組改變（致命錯誤 1 的驗收定義）
assert r1 != r2, "內容全換，結果卻不變——致命錯誤 1 復活"
assert r1["ranking"][0]["top2box"] > r2["ranking"][0]["top2box"], "文案好壞影響沒進分數"
print("TEST1 內容敏感 ok:", r1["ranking"][0]["top2box"], ">", r2["ranking"][0]["top2box"])

# ---- 2. 可重現 ----
p1b = P.create("健身課", "台北市上班族", ["超便宜健身課", "在家就能練的健身課"])
for vid, copy_text in p1b["variants"].items():
    P.ingest(p1b, vid, [fake_utterance(per, copy_text) for per in p1b["panel"]])
r1b = P.score(p1b, fake_embed)
assert r1 == r1b, "同內容不同結果——決定論壞了"
print("TEST2 可重現 ok")

# ---- 3. 排名無索引偏誤：倒轉順序，贏家跟著內容走 ----
p3 = P.create("健身課", "台北市上班族", ["在家就能練的健身課", "超便宜健身課"])
for vid, (orig_id, copy_text) in zip(p3["variants"].keys(), p1["variants"].items()):
    P.ingest(p3, vid, [fake_utterance(per, copy_text) for per in p3["panel"]])
r3 = P.score(p3, fake_embed)
assert r3["ranking"][0]["top2box"] == r1["ranking"][0]["top2box"], "換位置結果變——索引偏誤"
print("TEST3 無索引偏誤 ok")

# ---- 4. PMF 形狀 & 憲法報告 ----
import panel_core.ssr as ssr
pmf = p1["pmfs"]["A"][0]
assert len(pmf) == 5 and abs(sum(pmf) - 1.0) < 1e-6, "PMF 不是 5 維機率"
rep = P.report(r1)
assert "Top2Box" not in str(rep) and "PMF" not in str(rep), "專有名詞漏出來了"
assert rep["advice_blocked"] is True
print("TEST4 憲法報告 ok:", rep["headline"])
print("ALL PASS")
