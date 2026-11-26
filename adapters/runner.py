"""runner — create → prompts → (LLM) → ingest → score 的共用流程。

LLM 呼叫是 adapter 的責任：core 只收 callable。
llm_fn(prompt) -> str，一次一句台詞。
"""

import json
import os
from concurrent.futures import ThreadPoolExecutor

from panel_core import panel as P
from . import store


def ensure_llm_fn(llm_fn=None):
    """沒注入就找 OpenAI 相容環境變數；都沒有 → 明確失敗，不假裝。"""
    if llm_fn is not None:
        return llm_fn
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

    def call(prompt: str) -> str:
        resp = client.chat.completions.create(
            model=model,
            messages=[{"role": "user", "content": prompt}],
            temperature=1.0, max_tokens=60,
        )
        return resp.choices[0].message.content.strip()

    return call


def run_prompts(project: dict):
    """mode="prompts"：只產 prompt 檔，不燒 token。"""
    items = P.build_prompts(project)
    return [{"variant_id": it["variant_id"], "pid": it["pid"], "prompt": it["prompt"]} for it in items]


def run_auto(project: dict, llm_fn=None, workers: int = 8, progress=None):
    """mode="auto"：實際呼叫 LLM 收台詞 → ingest。"""
    llm = ensure_llm_fn(llm_fn)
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
    return P.score(project, embed_fn)


def full_report(project_id: str, embed_fn, llm_fn=None, mode: str = "prompts") -> dict:
    from .report import build_report
    project = store.load(project_id)
    if mode == "auto":
        run_auto(project, llm_fn)
    result = score(project, embed_fn)
    return build_report(project_id, project, result)
