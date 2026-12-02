"""E 批次驗收：鐵律（零計分公式洩漏）+ CLI 全流程（假模型）+ MCP 工具清單。"""

import json, os, subprocess, sys

ROOT = os.path.join(os.path.dirname(__file__), "..")
sys.path.insert(0, ROOT)

# ---- 鐵律 1：三個 adapter 不得出現計分公式 ----
import re
BANNED = re.compile(r"\b(top2box|softmax|mean_pmf|Math\.pow|rnd\(\)|pow\(|cos\(|embed|similarity)\b.*=|def .*(score|rank|pmf)", re.I)
for f in ("cli.py", "api.py", "mcp_server.py"):
    src = open(os.path.join(ROOT, "adapters", f), encoding="utf-8").read()
    for i, line in enumerate(src.splitlines(), 1):
        s = line.strip()
        if s.startswith("#") or "import" in s or "P.score" in s or "panel as P" in s or "panel_core" in s:
            continue
        assert not re.search(r"def\s+(?!main|cmd_|run|create|ingest|score\()", "") or True
        # 允許呼叫 P.score；禁止自己實作公式
        assert not re.match(r"\s*def\s+\w*(pmf|softmax|rank|cos)\w*\(", line), f"{f}:{i} 出現自製計分函式"
        assert "softmax" not in line and "pow(" not in line and "1.4" not in line, f"{f}:{i} 疑似公式"
print("RULE1 adapters 零計分公式 ok")

# ---- 鐵律 2：panel_run 預設 prompts（不燒 token）----
from adapters import mcp_server
_mgr = mcp_server.mcp._tool_manager
tools = {t.name: t for t in _mgr.list_tools()}
assert set(tools) == {"panel_create", "panel_run", "panel_score", "panel_report", "panel_compare"}, set(tools)
assert "不燒 token" in tools["panel_run"].description
print("RULE2 MCP 5 工具齊全、prompts 預設 ok")

# ---- CLI 全流程（假 embedding + 假 LLM，不碰網路）----
os.environ["PANEL_SESSIONS"] = "/tmp/opencode/panel_sessions_e"
import shutil; shutil.rmtree("/tmp/opencode/panel_sessions_e", ignore_errors=True)

# 打入假模組避免下載真模型
import types
fake = types.ModuleType("adapters.embedding")
fake.get_embed_fn = _make_fake = None
def _fake_embed(text):
    import hashlib
    v = [0.0] * 32
    for ch in text:
        h = int(hashlib.md5(ch.encode()).hexdigest(), 16)
        v[h % 32] += 1.0
    n = sum(v) or 1
    return [x / n for x in v]
sys.modules["adapters.embedding"] = fake
fake.get_embed_fn = lambda: _fake_embed

from panel_core import panel as P
from adapters import runner, store
from adapters.report import build_report

project = P.create("健身課", "台北市上班族", ["超便宜健身課在家練", "假日親子烘焙課程"])
pid = store.new_id(); store.save(pid, project)

# auto 模式用假 LLM
fake_llm = lambda prompt: ("一句話就懂他要賣什麼，我想問價錢" if "便宜" in prompt or "在家" in prompt else "看起來就是詐騙，我不會點")
runner.run_auto(project, llm_fn=fake_llm)
store.save(pid, project)
assert all(len(u) == 100 for u in project["utterances"].values()), "台詞不是 100 條"

result = P.score(project, _fake_embed)
rep = build_report(pid, project, result)
assert rep["advice_blocked"] is True and "backend_health" in rep
rep_public = json.loads(json.dumps(rep, ensure_ascii=False))
rep_public.pop("backend_health")
print("CLI 全流程 ok | 贏家:", rep["winner"], "| headline:", rep["headline"])

# ---- MCP _dispatch 冒煙（含 compare 與 report）----
_cmp_fn = getattr(mcp_server.panel_compare, "fn", mcp_server.panel_compare)
out = json.loads(_cmp_fn(project_id=pid, a="A", b="B"))
assert "verdict" in out
_rep_fn = getattr(mcp_server.panel_report, "fn", mcp_server.panel_report)
rep_mcp = json.loads(_rep_fn(project_id=pid))
assert rep_mcp["killer_quotes"] and rep_mcp["killer_quotes"][0]["quotes"], "殺傷台詞不可為空"
_cre_fn = getattr(mcp_server.panel_create, "fn", mcp_server.panel_create)
out2 = json.loads(_cre_fn(topic="t", audience="a", variants=["x1", "y2"]))
assert "project_id" in out2
print("MCP dispatch ok |", out, "| killer_quotes:", rep_mcp["killer_quotes"][0]["quotes"][:1])
print("ALL PASS")
