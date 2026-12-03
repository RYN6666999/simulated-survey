"""panel_core 主流程 — 對應 MCP 五工具的純邏輯層。

create / build_prompts(panel_run mode="prompts") / ingest / score / report / compare
一切 LLM、embedding 由 adapter 注入；本層零網路。
"""

from . import elicit, report as report_mod, ssr, stats
from .personas import build_panel
from .profiles import get_profile


def create(
    topic: str,
    audience: str,
    variants: list,
    panel_size: int = 100,
    context: str = "",
    profile: str = "offer",
):
    """variants: 2–3 條鉤子文案，id 取 'A','B','C'…"""
    prof = get_profile(profile)
    if prof.mode != "single":
        raise ValueError(f"profile {profile!r} 的 mode 為 {prof.mode!r}，請改用 funnel.create_funnel")
    if isinstance(panel_size, bool) or not isinstance(panel_size, int) or panel_size < 1:
        raise ValueError(f"panel_size 必須為正整數，收到 {panel_size!r}")
    if not (1 < len(variants) <= 3):
        raise ValueError("帶 2–3 條文案來；只有 1 條請先寫出對照版")
    letters = "ABCDEFGHIJ"
    return {
        "topic": topic,
        "audience": audience,
        "context": context,
        "profile": profile,
        "variants": {letters[i]: v for i, v in enumerate(variants)},
        "panel": build_panel(topic, audience, panel_size),
        "utterances": {},  # variant_id -> [str] 對齊 panel 順序
        "pmfs": {},        # variant_id -> [5維PMF]
    }


def build_prompts(project: dict):
    """mode="prompts"：產出所有 prompt，由 adapter 去 LLM 執行。預設不燒 token。"""
    ctx = project.get("context", "")
    prof_name = project.get("profile", "offer")
    out = []
    for vid, copy_text in project["variants"].items():
        for persona in project["panel"]:
            out.append({
                "variant_id": vid,
                "pid": persona["pid"],
                "prompt": elicit.build_prompt(
                    persona, copy_text, context=ctx, profile=prof_name
                ),
            })
    return out


def build_followup_prompts(project: dict, result: dict, variant_id: str, limit: int = 5):
    """針對指定文案挑出最負向的 limit 位受訪者，產生追問 Prompt（純邏輯不碰網路）。"""
    by_id = {e["variant_id"]: e for e in result["per_variant"]}
    if variant_id not in by_id:
        raise KeyError(f"variant_id {variant_id} 不存在")
    quotes = by_id[variant_id].get("quotes", [])
    neg = [q for q in quotes if q.get("is_negative")]
    picks = (neg or quotes)[:limit]
    copy_text = project["variants"][variant_id]
    ctx = project.get("context", "")
    prof_name = project.get("profile", "offer")
    panel_by_pid = {p["pid"]: p for p in project["panel"]}
    return [
        {
            "variant_id": variant_id,
            "pid": q["pid"],
            "original_quote": q["text"],
            "prompt": elicit.build_followup_prompt(
                panel_by_pid[q["pid"]],
                copy_text,
                q["text"],
                context=ctx,
                profile=prof_name,
            ),
        }
        for q in picks
        if q["pid"] in panel_by_pid
    ]


def ingest(project: dict, variant_id: str, utterances: list):
    """adapter 餵回每個人的台詞（順序 = panel 順序）。"""
    if variant_id not in project["variants"]:
        raise KeyError(f"variant_id {variant_id!r} 不存在")
    if len(utterances) != len(project["panel"]):
        raise ValueError(f"需要 {len(project['panel'])} 條台詞，收到 {len(utterances)}")
    project["utterances"][variant_id] = utterances


def score(project: dict, embed_fn) -> dict:
    """embed_fn: str -> vector（adapter 注入，例如 MiniLM）。

    流向嚴格是「台詞 → 比錨定句 → PMF」，與原型反向的錯在此根除。
    """
    if not project.get("utterances"):
        raise ValueError("尚未收集任何台詞，無法計分")
    prof = get_profile(project.get("profile", "offer"))
    anchors = [(g, s, t) for g, s, t in prof.anchors()]
    anchor_vecs = [(g, s, t, embed_fn(t)) for g, s, t in anchors]

    per_variant = []
    for vid, utterances in project["utterances"].items():
        pmfs = [elicit.pmf_from_vectors(embed_fn(u), anchor_vecs) for u in utterances]
        project["pmfs"][vid] = pmfs
        summary = ssr.summarize(pmfs)
        ci = stats.bootstrap_top2box_ci(pmfs)
        quotes = sorted(
            [
                {
                    "pid": pid_idx,
                    "text": u,
                    "bottom2box": round(ssr.bottom2box(pmf), 4),
                    "is_negative": ssr.bottom2box(pmf) > ssr.top2box(pmf),
                }
                for pid_idx, (u, pmf) in enumerate(zip(utterances, pmfs))
            ],
            key=lambda q: (-q["bottom2box"], q["pid"]),
        )
        per_variant.append({"variant_id": vid, **summary, "top2box_ci": ci, "quotes": quotes})

    summaries = {e["variant_id"]: e for e in per_variant}
    ranking = stats.rank(summaries)
    vids = list(project["pmfs"].keys())
    pairwise_ci = {}
    for i, va in enumerate(vids):
        for vb in vids[i + 1:]:
            pairwise_ci[f"{va}:{vb}"] = stats.paired_top2box_diff_ci(
                project["pmfs"][va], project["pmfs"][vb]
            )
    margin_ci = None
    if len(ranking) > 1:
        w_id, s_id = ranking[0]["variant_id"], ranking[1]["variant_id"]
        margin_ci = stats.paired_top2box_diff_ci(project["pmfs"][w_id], project["pmfs"][s_id])
    result = {
        "ranking": ranking,
        "per_variant": per_variant,
        "margin": stats.margin(ranking[0]["top2box"],
                               ranking[1]["top2box"]) if len(ranking) > 1 else None,
        "margin_ci": margin_ci,
        "pairwise_ci": pairwise_ci,
        "panels_validated": prof.validated,
    }
    return result


def report(result: dict):
    return report_mod.render(result)


def compare(result: dict, a: str, b: str):
    """head-to-head：回 A 勝/B 勝/難分，優先採成對信賴區間判斷，含人話票數。"""
    by_id = {e["variant_id"]: e for e in result["per_variant"]}
    if a not in by_id or b not in by_id:
        raise KeyError("variant_id 不存在")
    ta, tb = by_id[a]["top2box"], by_id[b]["top2box"]
    diff = ta - tb
    pw = result.get("pairwise_ci") or {}
    ci = pw.get(f"{a}:{b}") or pw.get(f"{b}:{a}")
    too_close = (not ci["significant"] or abs(diff) < 0.02) if ci else (abs(diff) < 0.05)
    if too_close:
        return {"verdict": "難分", "detail": f"{report_mod.human_votes(ta)} vs {report_mod.human_votes(tb)}，差距太小別急著下廣告"}
    win = a if diff > 0 else b
    return {"verdict": f"第 {win} 條勝", "detail": f"{report_mod.human_votes(max(ta, tb))} vs {report_mod.human_votes(min(ta, tb))}"}
