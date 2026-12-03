"""runner — create → prompts → (LLM) → ingest → score 的共用流程。

LLM 呼叫是 adapter 的責任：core 只收 callable。
llm_fn(prompt) -> str，一次一句台詞。
"""

import json
import os
from concurrent.futures import ThreadPoolExecutor

from panel_core import funnel as F, panel as P
from . import store
from .report import build_report


def is_funnel_project(project: dict) -> bool:
    """判斷專案是否為漏斗模式（單一判斷口徑，避免多處重複檢查）。"""
    return project.get("mode") == "funnel" or project.get("profile") == "workflow_funnel"


def _load_dotenv():
    env_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env")
    if not os.path.exists(env_path):
        return
    with open(env_path, encoding="utf-8") as f:
        for line in f:
            s = line.strip()
            if not s or s.startswith("#") or "=" not in s:
                continue
            k, v = s.split("=", 1)
            os.environ[k.strip()] = v.strip().strip('"').strip("'")


def ensure_llm_fn(llm_fn=None):
    """沒注入就找 OpenAI 相容環境變數；都沒有 → 明確失敗，不假裝。"""
    if llm_fn is not None:
        return llm_fn
    _load_dotenv()
    base = os.environ.get("OPENAI_BASE_URL") or os.environ.get("OPENAI_API_BASE")
    key = os.environ.get("OPENAI_API_KEY")
    model = os.environ.get("PANEL_LLM_MODEL", "gpt-4o-mini")
    if not (base and key):
        raise RuntimeError(
            "mode=auto 需要 LLM：傳入 llm_fn，或設 OPENAI_BASE_URL + OPENAI_API_KEY。"
            "不想燒 token 就用 mode=prompts（預設）。"
        )
    try:
        from openai import OpenAI
    except ImportError as e:
        raise RuntimeError("pip install openai") from e
    client = OpenAI(base_url=base, api_key=key)

    fallback_model = os.environ.get("PANEL_FALLBACK_MODEL", "").strip()

    def call(prompt: str) -> str:
        import random, time
        last_err = None
        for attempt in range(6):
            is_rate_limit = False
            use_model = fallback_model if (fallback_model and attempt >= 3) else model
            try:
                resp = client.chat.completions.create(
                    model=use_model,
                    messages=[{"role": "user", "content": prompt}],
                    temperature=1.0, max_tokens=1024,
                )
                text = (resp.choices[0].message.content or "").strip()
                if text:
                    return text
            except Exception as e:
                last_err = e
                is_rate_limit = "429" in str(e) or "RESOURCE_EXHAUSTED" in str(e)
            if is_rate_limit:
                wait_s = min(65.0, 15.0 * (attempt + 1) + random.uniform(1.0, 4.0))
            else:
                wait_s = min(20.0, (2 ** attempt) + random.uniform(0.2, 1.2))
            time.sleep(wait_s)
        raise RuntimeError(f"LLM 連續 6 次呼叫失敗: {last_err}")

    return call


def run_prompts(project: dict):
    """mode="prompts"：只產 prompt 檔，不燒 token。"""
    if is_funnel_project(project):
        return run_funnel_prompts(project)
    items = P.build_prompts(project)
    return [{"variant_id": it["variant_id"], "pid": it["pid"], "prompt": it["prompt"]} for it in items]


def run_funnel_prompts(project: dict, step_idx: int | None = None) -> list[dict]:
    """漏斗模式 prompts 輸出：依方案產出指定或下一未評分步驟的待測提示詞。"""
    out: list[dict] = []
    step_results = project.get("step_results") or {}
    for vid, steps in (project.get("variants") or {}).items():
        if step_idx is None:
            v_res = step_results.get(vid, {})
            target_idx = next((i for i in range(len(steps)) if str(i) not in v_res), None)
            if target_idx is None:
                continue
        else:
            if not (0 <= step_idx < len(steps)):
                continue
            target_idx = step_idx
        for it in F.build_step_prompts(project, vid, target_idx):
            out.append({
                "variant_id": it["variant_id"],
                "pid": it["pid"],
                "step_idx": it["step_idx"],
                "step": it["step"],
                "step_text": it["step_text"],
                "prompt": it["prompt"],
            })
    return out


def run_funnel_auto(
    project: dict,
    embed_fn,
    llm_fn=None,
    workers: int = 8,
    progress=None,
    drop_threshold: float = 0.5,
) -> dict:
    """漏斗模式 auto：逐關呼叫 LLM、交由 funnel.ingest_and_score_step 計分並跳過已 dropped 受訪者。"""
    llm = ensure_llm_fn(llm_fn)
    step_results = project.setdefault("step_results", {})

    for vid, steps in (project.get("variants") or {}).items():
        v_res = step_results.setdefault(vid, {})
        for step_idx in range(len(steps)):
            if str(step_idx) in v_res:
                continue
            items = F.build_step_prompts(project, vid, step_idx)
            utterances_by_pid: dict[int, str] = {}
            if items:
                def one(it):
                    return it["pid"], llm(it["prompt"])

                with ThreadPoolExecutor(max_workers=workers) as ex:
                    for idx, (pid, text) in enumerate(ex.map(one, items), 1):
                        utterances_by_pid[pid] = text
                        if progress:
                            progress(idx, len(items))

            F.ingest_and_score_step(
                project,
                vid,
                step_idx,
                utterances_by_pid,
                embed_fn,
                drop_threshold=drop_threshold,
            )

    return F.summarize_funnel(project)


def run_auto(project: dict, llm_fn=None, workers: int = 8, progress=None, embed_fn=None):
    """mode="auto"：實際呼叫 LLM 收台詞 → ingest。"""
    llm = ensure_llm_fn(llm_fn)
    if is_funnel_project(project):
        if embed_fn is None:
            from .embedding import get_embed_fn
            embed_fn = get_embed_fn()
        return run_funnel_auto(project, embed_fn, llm_fn=llm, workers=workers, progress=progress)

    items = P.build_prompts(project)
    done = 0
    def one(it):
        nonlocal done
        text = llm(it["prompt"])
        done += 1
        if progress:
            progress(done, len(items))
        return it["variant_id"], it["pid"], text

    by_variant = {}
    with ThreadPoolExecutor(max_workers=workers) as ex:
        for vid, _pid, text in ex.map(one, items):
            by_variant.setdefault(vid, []).append(text)

    for vid, utts in by_variant.items():
        P.ingest(project, vid, utts)


def score(project: dict, embed_fn) -> dict:
    if is_funnel_project(project):
        return F.summarize_funnel(project)
    return P.score(project, embed_fn)


def full_report(project_id: str, embed_fn, llm_fn=None, mode: str = "prompts") -> dict:
    project = store.load(project_id)
    if is_funnel_project(project):
        if mode == "auto":
            run_funnel_auto(project, embed_fn, llm_fn=llm_fn)
        return F.summarize_funnel(project)
    if mode == "auto":
        run_auto(project, llm_fn)
    result = score(project, embed_fn)
    return build_report(project_id, project, result)


def run_followups(project: dict, result: dict, variant_id: str, llm_fn=None, limit: int = 5) -> list[dict]:
    """對指定文案的負評代表受訪者進行 1 輪質性追問（預設僅 5 次呼叫）。"""
    prompts = P.build_followup_prompts(project, result, variant_id, limit=limit)
    llm = ensure_llm_fn(llm_fn)
    out = []
    for item in prompts:
        reply = llm(item["prompt"])
        out.append({
            "pid": item["pid"],
            "original_quote": item["original_quote"],
            "suggestion": reply,
        })
    return out
