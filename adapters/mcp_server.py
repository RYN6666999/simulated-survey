"""mcp_server.py — stdio MCP，5 個工具，先過 Inspector 再上 streamable-http。

鐵律：本檔零計分公式。panel_run 預設 mode="prompts"，不預設燒 token。
啟動：python3 mcp_server.py   （stdio）
"""

import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from mcp.server.mcpserver import MCPServer

from panel_core import panel as P
from adapters import runner, store

mcp = MCPServer("panel-core")


@mcp.tool()
def panel_create(topic: str, audience: str, variants: list[str], context: str = "") -> str:
    """建立面板：2–3 條文案＋受眾（可選背景小卡 context），回 project_id。"""
    project = P.create(topic, audience, variants, context=context)
    pid = store.new_id()
    store.save(pid, project)
    return json.dumps({"project_id": pid, "variant_ids": list(project["variants"])}, ensure_ascii=False)


@mcp.tool()
def panel_run(project_id: str, mode: str = "prompts") -> str:
    """mode=prompts（預設，不燒 token）只回 100 份 prompt；mode=auto 才實際呼叫 LLM 收台詞。"""
    project = store.load_or_404(project_id)
    if mode == "prompts":
        return json.dumps({"mode": "prompts", "prompts": runner.run_prompts(project)}, ensure_ascii=False)
    runner.run_auto(project)
    store.save(project_id, project)
    return json.dumps({"mode": "auto", "utterances": {v: len(u) for v, u in project["utterances"].items()}}, ensure_ascii=False)


@mcp.tool()
def panel_score(project_id: str) -> str:
    """台詞 → 錨定句 → PMF → 排名。需先 panel_run mode=auto 或 ingest。"""
    project = store.load_or_404(project_id)
    if not project.get("utterances"):
        raise ValueError("沒有台詞：先 panel_run mode=auto")
    from adapters.embedding import get_embed_fn
    result = P.score(project, get_embed_fn())
    store.save(project_id, project)
    return json.dumps(result, ensure_ascii=False)


@mcp.tool()
def panel_report(project_id: str) -> str:
    """憲法報告：贏家＋人話票數＋殺傷台詞；藥方永遠標「假設，未經面板驗證」。"""
    project = store.load_or_404(project_id)
    if not project.get("utterances"):
        raise ValueError("沒有台詞：先 panel_run mode=auto")
    from adapters.embedding import get_embed_fn
    result = P.score(project, get_embed_fn())
    rep = runner.build_report(project_id, project, result)
    rep.pop("backend_health", None)  # 憲法第 6 條：後台指標不見客
    return json.dumps(rep, ensure_ascii=False)


@mcp.tool()
def panel_compare(project_id: str, a: str, b: str) -> str:
    """兩條 head-to-head，回誰勝＋人話票數。"""
    project = store.load_or_404(project_id)
    if not project.get("utterances"):
        raise ValueError("沒有台詞：先 panel_run mode=auto")
    from adapters.embedding import get_embed_fn
    result = P.score(project, get_embed_fn())
    return json.dumps(P.compare(result, a, b), ensure_ascii=False)


if __name__ == "__main__":
    mcp.run()  # stdio（預設）；streamable-http 之後換 mcp.run(transport="streamable-http")
