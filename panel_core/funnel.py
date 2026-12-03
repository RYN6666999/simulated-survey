"""純邏輯漏斗步進引擎（workflow_funnel）。

實作多步驟工作程序測試、同 pid 同 variant 歷史隔離（INV-4）、
單步 SSR 評分、Early Drop-off 提前棄單截斷，以及相對排名與卡關報告彙整。

純邏輯層：不碰網路、不載入模型；embedding 由呼叫端注入。
"""

from . import elicit, profile_workflow, ssr  # noqa: F401 (載入 profile_workflow 以確保註冊)
from .personas import build_panel
from .profiles import get_profile

_LETTERS = "ABCDEFGHIJ"
_MIN_STEPS = 2
_MAX_STEPS = 6


def _normalize_variants_steps(
    variants_steps: dict[str, list[str]] | list[list[str]],
) -> dict[str, list[str]]:
    if isinstance(variants_steps, dict):
        items = list(variants_steps.items())
    elif isinstance(variants_steps, (list, tuple)):
        if len(variants_steps) > len(_LETTERS):
            raise ValueError(f"以列表傳入時最多支援 {len(_LETTERS)} 個方案")
        items = [(_LETTERS[i], steps) for i, steps in enumerate(variants_steps)]
    else:
        raise TypeError("variants_steps 必須為 dict[str, list[str]] 或 list[list[str]]")

    if not items:
        raise ValueError("variants_steps 不可為空，至少需提供 1 個方案")

    normalized: dict[str, list[str]] = {}
    for vid, steps in items:
        if not isinstance(vid, str) or not vid.strip():
            raise ValueError(f"方案 ID 必須為非空字串，收到 {vid!r}")
        if not isinstance(steps, (list, tuple)):
            raise ValueError(f"方案 {vid} 的步驟必須為序列")
        if not (_MIN_STEPS <= len(steps) <= _MAX_STEPS):
            raise ValueError(
                f"方案 {vid} 步驟數必須為 {_MIN_STEPS}–{_MAX_STEPS} 步，收到 {len(steps)} 步"
            )
        clean_steps: list[str] = []
        for idx, step_text in enumerate(steps):
            if not isinstance(step_text, str) or not step_text.strip():
                raise ValueError(f"方案 {vid} 第 {idx + 1} 步文案不可為空")
            clean_steps.append(step_text)
        normalized[vid] = clean_steps
    return normalized


def _validate_variant_step(project: dict, variant_id: str, step_idx: int) -> list[str]:
    variants = project.get("variants") or {}
    if variant_id not in variants:
        raise KeyError(f"variant_id {variant_id!r} 不存在")
    steps = variants[variant_id]
    if isinstance(step_idx, bool) or not isinstance(step_idx, int) or not (0 <= step_idx < len(steps)):
        raise ValueError(
            f"step_idx={step_idx} 超出方案 {variant_id} 步驟範圍（0..{len(steps) - 1}）"
        )
    return steps


def _get_pid_state(project: dict, variant_id: str, pid: int) -> dict:
    v_state = project["funnel_state"][variant_id]
    key = str(pid)
    if key in v_state:
        return v_state[key]
    if pid in v_state:
        return v_state[pid]
    raise KeyError(f"方案 {variant_id} 找不到受訪者 pid={pid}")


def create_funnel(
    topic: str,
    audience: str,
    variants_steps: dict[str, list[str]] | list[list[str]],
    panel_size: int = 100,
    context: str = "",
    profile: str = "workflow_funnel",
) -> dict:
    """建立工作程序漏斗測試專案，驗證每個方案步驟數為 2–6 步。"""
    prof = get_profile(profile)
    if prof.mode != "funnel":
        raise ValueError(f"profile {profile!r} 的 mode 為 {prof.mode!r}，不適用於漏斗")
    if not isinstance(panel_size, int) or isinstance(panel_size, bool) or panel_size < 1:
        raise ValueError(f"panel_size 必須為正整數，收到 {panel_size!r}")

    normalized_variants = _normalize_variants_steps(variants_steps)
    panel = build_panel(topic, audience, panel_size)

    # 嚴格依 (variant_id, pid) 隔離漏斗狀態，確保 INV-4
    funnel_state = {
        vid: {
            str(persona["pid"]): {
                "status": "active",
                "dropped_at": None,
                "step_statuses": ["pending"] * len(steps),
                "history": [],
            }
            for persona in panel
        }
        for vid, steps in normalized_variants.items()
    }
    step_results = {vid: {} for vid in normalized_variants}

    return {
        "topic": topic,
        "audience": audience,
        "context": context,
        "profile": profile,
        "mode": "funnel",
        "variants": normalized_variants,
        "panel": panel,
        "funnel_state": funnel_state,
        "step_results": step_results,
    }


def build_step_prompts(project: dict, variant_id: str, step_idx: int) -> list[dict]:
    """為尚未 dropped 的活躍受訪者產出第 step_idx 步（0-based）的 Prompt。

    嚴格遵守 INV-4：僅帶入同 pid 同 variant 的前 step_idx 步反應，
    已判定 Early Drop-off 的受訪者不再產生 Prompt。
    """
    steps = _validate_variant_step(project, variant_id, step_idx)
    prof = get_profile(project.get("profile", "workflow_funnel"))
    ctx = project.get("context", "")
    step_text = steps[step_idx]
    total_steps = len(steps)

    prompts: list[dict] = []
    for persona in project["panel"]:
        pid = persona["pid"]
        state = _get_pid_state(project, variant_id, pid)
        if (
            state["status"] == "dropped"
            or state["dropped_at"] is not None
            or state["step_statuses"][step_idx] == "dropped"
        ):
            continue

        prior_history = [
            {
                "step": h["step"],
                "step_text": h["step_text"],
                "utterance": h["utterance"],
            }
            for h in state["history"]
            if h["step_idx"] < step_idx
        ]
        prompt = prof.build_prompt(
            persona,
            step_text,
            context=ctx,
            step_index=step_idx + 1,
            total_steps=total_steps,
            prior_history=prior_history,
        )
        prompts.append(
            {
                "variant_id": variant_id,
                "pid": pid,
                "step_idx": step_idx,
                "step": step_idx + 1,
                "step_text": step_text,
                "prior_history": prior_history,
                "prompt": prompt,
            }
        )
    return prompts


def ingest_and_score_step(
    project: dict,
    variant_id: str,
    step_idx: int,
    utterances_by_pid: dict[int, str],
    embed_fn,
    drop_threshold: float = 0.5,
) -> dict:
    """收齊並評分某方案第 step_idx 步台詞，並判定 Early Drop-off。

    若 bottom2box(pmf) > top2box(pmf) 且 bottom2box(pmf) >= drop_threshold，
    則該 pid 於此步標為 dropped，後續步驟亦標為 "dropped" 且不再產出 Prompt。
    """
    steps = _validate_variant_step(project, variant_id, step_idx)
    if not (0.0 <= drop_threshold <= 1.0):
        raise ValueError(f"drop_threshold 必須介於 0 與 1 之間，收到 {drop_threshold!r}")

    v_results = project["step_results"][variant_id]
    if str(step_idx) in v_results:
        raise ValueError(f"方案 {variant_id} 第 {step_idx + 1} 步已評分，不可重複寫入")
    if step_idx > 0 and str(step_idx - 1) not in v_results:
        raise ValueError(f"請先完成方案 {variant_id} 第 {step_idx} 步評分，再進第 {step_idx + 1} 步")

    norm_utterances = {int(k): v for k, v in utterances_by_pid.items()}
    prof = get_profile(project.get("profile", "workflow_funnel"))
    total_steps = len(steps)
    step_text = steps[step_idx]
    panel_size = len(project["panel"])

    active_personas = []
    for persona in project["panel"]:
        state = _get_pid_state(project, variant_id, persona["pid"])
        if (
            state["status"] == "active"
            and state["dropped_at"] is None
            and state["step_statuses"][step_idx] != "dropped"
        ):
            active_personas.append(persona)

    anchor_vecs = (
        [(g, s, t, embed_fn(t)) for g, s, t in prof.anchors()]
        if active_personas
        else []
    )

    step_pmfs: list[list[float]] = []
    step_quotes: list[dict] = []
    dropped_count = 0

    for persona in active_personas:
        pid = persona["pid"]
        if pid not in norm_utterances:
            raise ValueError(f"缺少活躍受訪者 pid={pid} 於方案 {variant_id} 第 {step_idx + 1} 步的台詞")
        utterance = norm_utterances[pid]
        if not isinstance(utterance, str):
            raise ValueError(f"pid={pid} 的台詞必須為字串")

        pmf = elicit.pmf_from_vectors(embed_fn(utterance), anchor_vecs)
        b2b = ssr.bottom2box(pmf)
        t2b = ssr.top2box(pmf)
        is_dropped = (b2b > t2b) and (b2b >= drop_threshold)

        state = _get_pid_state(project, variant_id, pid)
        state["history"].append(
            {
                "step_idx": step_idx,
                "step": step_idx + 1,
                "step_text": step_text,
                "utterance": utterance,
                "pmf": pmf,
                "top2box": round(t2b, 4),
                "bottom2box": round(b2b, 4),
                "dropped": is_dropped,
            }
        )
        if is_dropped:
            dropped_count += 1
            state["status"] = "dropped"
            state["dropped_at"] = step_idx
            for future_idx in range(step_idx, total_steps):
                state["step_statuses"][future_idx] = "dropped"
        else:
            state["step_statuses"][step_idx] = "passed"
            if step_idx == total_steps - 1:
                state["status"] = "completed"

        step_pmfs.append(pmf)
        step_quotes.append(
            {
                "pid": pid,
                "text": utterance,
                "bottom2box": round(b2b, 4),
                "top2box": round(t2b, 4),
                "is_negative": b2b > t2b,
                "dropped": is_dropped,
            }
        )

    entered_count = len(active_personas)
    active_count = entered_count - dropped_count
    retention_rate = active_count / panel_size
    summary = (
        ssr.summarize(step_pmfs)
        if step_pmfs
        else {"mean_pmf": None, "top2box": None, "bottom2box": None, "n": 0}
    )
    sorted_quotes = sorted(
        step_quotes,
        key=lambda q: (-int(q["dropped"]), -q["bottom2box"], q["pid"]),
    )
    killer_quotes = [
        q for q in sorted_quotes if q["dropped"] or q["is_negative"]
    ][:3]

    step_record = {
        "variant_id": variant_id,
        "step_idx": step_idx,
        "step": step_idx + 1,
        "step_text": step_text,
        "scored": True,
        "entered_count": entered_count,
        "active_count": active_count,
        "dropped_count": dropped_count,
        "retention_rate": retention_rate,
        "killer_quotes": killer_quotes,
        "quotes": sorted_quotes,
        **summary,
    }
    v_results[str(step_idx)] = step_record
    return step_record


def _summarize_variant(project: dict, vid: str, steps: list[str]) -> dict:
    panel_size = len(project["panel"])
    if panel_size <= 0:
        raise ValueError("panel 不可為空")
    v_results = project["step_results"].get(vid, {})
    step_entries: list[dict] = []
    variant_killer_quotes: list[dict] = []

    for idx, step_text in enumerate(steps):
        rec = v_results.get(str(idx)) or v_results.get(idx)
        if rec is None:
            step_entries.append(
                {
                    "step_idx": idx,
                    "step": idx + 1,
                    "step_text": step_text,
                    "scored": False,
                    "entered_count": 0,
                    "active_count": None,
                    "dropped_count": 0,
                    "retention_rate": None,
                    "killer_quotes": [],
                    "mean_pmf": None,
                    "top2box": None,
                    "bottom2box": None,
                }
            )
            continue

        entry = {
            "step_idx": idx,
            "step": idx + 1,
            "step_text": step_text,
            "scored": True,
            "entered_count": rec["entered_count"],
            "active_count": rec["active_count"],
            "dropped_count": rec["dropped_count"],
            "retention_rate": rec["retention_rate"],
            "killer_quotes": list(rec.get("killer_quotes", [])),
            "mean_pmf": rec.get("mean_pmf"),
            "top2box": rec.get("top2box"),
            "bottom2box": rec.get("bottom2box"),
        }
        step_entries.append(entry)
        if entry["killer_quotes"]:
            variant_killer_quotes.append(
                {
                    "step_idx": idx,
                    "step": idx + 1,
                    "step_text": step_text,
                    "quotes": [q["text"] for q in entry["killer_quotes"]],
                    "details": entry["killer_quotes"],
                }
            )

    scored_steps = [s for s in step_entries if s["scored"]]
    if scored_steps:
        completed_count = scored_steps[-1]["active_count"]
        final_retention = completed_count / panel_size
    else:
        completed_count = 0
        final_retention = 0.0

    total_dropped = sum(s["dropped_count"] for s in scored_steps)
    dropped_steps = [s for s in scored_steps if s["dropped_count"] > 0]
    bottleneck = (
        max(dropped_steps, key=lambda s: (s["dropped_count"], -s["step_idx"]))
        if dropped_steps
        else None
    )

    return {
        "variant_id": vid,
        "total_steps": len(steps),
        "steps": step_entries,
        "retention_curve": [s["retention_rate"] for s in scored_steps],
        "step_drop_counts": [s["dropped_count"] for s in scored_steps],
        "completed_count": completed_count,
        "total_dropped": total_dropped,
        "final_retention": final_retention,
        "bottleneck_step": bottleneck["step"] if bottleneck else None,
        "bottleneck_detail": (
            {
                "step_idx": bottleneck["step_idx"],
                "step": bottleneck["step"],
                "step_text": bottleneck["step_text"],
                "dropped_count": bottleneck["dropped_count"],
            }
            if bottleneck
            else None
        ),
        "killer_quotes": variant_killer_quotes,
    }


def _build_headline(
    ranking: list[dict],
    variants_summary: dict[str, dict],
    panel_size: int,
    validated: bool,
    prof_name: str = "workflow_funnel",
) -> list[str]:
    if not ranking:
        return []
    lines: list[str] = []
    winner = ranking[0]
    wid = winner["variant_id"]

    if len(ranking) > 1:
        second = ranking[1]
        sid = second["variant_id"]
        if winner["final_retention"] == second["final_retention"]:
            lines.append(
                f"相對比較下，第 {wid} 與第 {sid} 方案全程留存表現接近（皆走完 {winner['completed_count']}/{panel_size} 人），建議檢視卡關步驟再改版重測。"
            )
        else:
            lines.append(
                f"相對比較下，第 {wid} 方案勝出（全程走完 {winner['completed_count']}/{panel_size} 人，優於第 {sid} 方案的 {second['completed_count']}/{panel_size} 人）。"
            )
    else:
        lines.append(
            f"第 {wid} 方案於 {panel_size} 人模擬面板中有 {winner['completed_count']} 人全程走完，可優先排查主要流失步驟。"
        )

    for vid, vsum in variants_summary.items():
        b_detail = vsum.get("bottleneck_detail")
        if b_detail:
            lines.append(
                f"第 {vid} 方案最大流失點為第 {b_detail['step']} 步「{b_detail['step_text']}」（流失 {b_detail['dropped_count']} 人）。"
            )

    if not validated:
        lines.append(f"注意：{prof_name} 尚未經真實樣本實測驗證，結果僅供方案間相對比較參考。")
    return lines


def summarize_funnel(project: dict) -> dict:
    """彙整所有方案的每步留存率、流失人數、全程完走率、卡關台詞與相對排名。"""
    prof_name = project.get("profile", "workflow_funnel")
    prof = get_profile(prof_name)
    panel_size = len(project["panel"])
    if panel_size <= 0:
        raise ValueError("panel 不可為空")

    variants_summary = {
        vid: _summarize_variant(project, vid, steps)
        for vid, steps in project["variants"].items()
    }
    ordered = sorted(
        variants_summary.items(),
        key=lambda kv: (-kv[1]["final_retention"], kv[1]["total_dropped"], kv[0]),
    )
    ranking = [
        {
            "rank": i + 1,
            "variant_id": vid,
            "final_retention": vsum["final_retention"],
            "completed_count": vsum["completed_count"],
            "total_dropped": vsum["total_dropped"],
            "bottleneck_step": vsum["bottleneck_step"],
        }
        for i, (vid, vsum) in enumerate(ordered)
    ]

    return {
        "topic": project["topic"],
        "audience": project["audience"],
        "profile": prof_name,
        "panels_validated": prof.validated,
        "panel_size": panel_size,
        "ranking": ranking,
        "variants": variants_summary,
        "headline": _build_headline(ranking, variants_summary, panel_size, prof.validated, prof_name),
    }
