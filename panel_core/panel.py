"""panel_core 主流程 — 對應 MCP 五工具的純邏輯層。

create / build_prompts(panel_run mode="prompts") / ingest / score / report / compare
一切 LLM、embedding 由 adapter 注入；本層零網路。
"""

from . import elicit, report as report_mod, ssr, stats
from .anchors import all_anchor_texts
from .personas import build_panel


def create(topic: str, audience: str, variants: list, panel_size: int = 100):
    """variants: 2–3 條鉤子文案，id 取 'A','B','C'…"""
    if not (1 < len(variants) <= 3):
        raise ValueError("帶 2–3 條文案來；只有 1 條請先寫出對照版")
    letters = "ABCDEFGHIJ"
    return {
        "topic": topic,
        "audience": audience,
        "variants": {letters[i]: v for i, v in enumerate(variants)},
        "panel": build_panel(topic, audience, panel_size),
        "utterances": {},  # variant_id -> [str] 對齊 panel 順序
        "pmfs": {},        # variant_id -> [5維PMF]
    }


def build_prompts(project: dict):
    """mode="prompts"：產出所有 prompt，由 adapter 去 LLM 執行。預設不燒 token。"""
    out = []
    for vid, copy_text in project["variants"].items():
        for persona in project["panel"]:
            out.append({
                "variant_id": vid,
                "pid": persona["pid"],
                "prompt": elicit.build_prompt(persona, copy_text),
            })
    return out


def ingest(project: dict, variant_id: str, utterances: list):
    """adapter 餵回每個人的台詞（順序 = panel 順序）。"""
    if len(utterances) != len(project["panel"]):
        raise ValueError(f"需要 {len(project['panel'])} 條台詞，收到 {len(utterances)}")
    project["utterances"][variant_id] = utterances


def score(project: dict, embed_fn) -> dict:
    """embed_fn: str -> vector（adapter 注入，例如 MiniLM）。

    流向嚴格是「台詞 → 比錨定句 → PMF」，與原型反向的錯在此根除。
    """
    anchors = [(g, s, t) for g, s, t in all_anchor_texts()]
    anchor_vecs = [(g, s, t, embed_fn(t)) for g, s, t in anchors]

    per_variant = []
    for vid, utterances in project["utterances"].items():
        pmfs = [elicit.pmf_from_vectors(embed_fn(u), anchor_vecs) for u in utterances]
        project["pmfs"][vid] = pmfs
        summary = ssr.summarize(pmfs)
        ci = stats.bootstrap_top2box_ci(pmfs)
        per_variant.append({"variant_id": vid, **summary, "top2box_ci": ci})

    summaries = {e["variant_id"]: e for e in per_variant}
    ranking = stats.rank(summaries)
    result = {
        "ranking": ranking,
        "per_variant": per_variant,
        "margin": stats.margin(ranking[0]["top2box"],
                               ranking[1]["top2box"]) if len(ranking) > 1 else None,
        "panels_validated": False,  # anchors.VALIDATED 未實測前一律 False
    }
    return result


def report(result: dict):
    return report_mod.render(result)


def compare(result: dict, a: str, b: str):
    """head-to-head：回 A 勝/B 勝/難分，含人話票數。"""
    by_id = {e["variant_id"]: e for e in result["per_variant"]}
    if a not in by_id or b not in by_id:
        raise KeyError("variant_id 不存在")
    ta, tb = by_id[a]["top2box"], by_id[b]["top2box"]
    diff = ta - tb
    if abs(diff) < 0.05:
        return {"verdict": "難分", "detail": f"{report_mod.human_votes(ta)} vs {report_mod.human_votes(tb)}，差距太小別急著下廣告"}
    win, lose = (a, b) if diff > 0 else (b, a)
    return {"verdict": f"第 {win} 條勝", "detail": f"{report_mod.human_votes(max(ta, tb))} vs {report_mod.human_votes(min(ta, tb))}"}
