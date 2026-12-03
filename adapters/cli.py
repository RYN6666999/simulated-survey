"""cli.py — 鐵律：本檔不出現任何計分公式，一切呼叫 panel_core。"""

import argparse
import json
import re
import sys
import uuid

sys.path.insert(0, __file__.rsplit("/", 2)[0])  # panel_core/ 根

from panel_core import funnel as F, panel as P  # noqa: E402
from panel_core.profiles import get_profile, list_profiles  # noqa: E402
from adapters import runner, store  # noqa: E402
from adapters.embedding import get_embed_fn  # noqa: E402


def _load_project(project_id: str) -> dict:
    try:
        return store.load(project_id)
    except FileNotFoundError:
        sys.exit(f"找不到專案 {project_id}")


def _parse_funnel_file(path: str):
    """讀取漏斗步驟檔：支援 JSON（dict/list）或以 `---` 分隔方案、每行一步驟的純文字檔。"""
    with open(path, encoding="utf-8") as f:
        raw = f.read().strip()
    if not raw:
        raise ValueError("漏斗步驟檔案不可為空")
    if path.lower().endswith(".json"):
        return json.loads(raw)
    if raw.startswith("{") or raw.startswith("["):
        try:
            return json.loads(raw)
        except json.JSONDecodeError:
            pass
    blocks = re.split(r"(?m)^\s*---\s*$", raw)
    variants_steps = [
        [line.strip() for line in block.splitlines() if line.strip()]
        for block in blocks
    ]
    return [steps for steps in variants_steps if steps]


def cmd_create(args):
    pid = str(uuid.uuid4())[:8]
    try:
        prof = get_profile(args.profile)
        if prof.mode == "funnel":
            variants_steps = _parse_funnel_file(args.file)
            project = F.create_funnel(
                args.topic,
                args.audience,
                variants_steps,
                panel_size=args.panel_size,
                context=args.context or "",
                profile=args.profile,
            )
        else:
            with open(args.file, encoding="utf-8") as f:
                variants = [line.strip() for line in f if line.strip()]
            project = P.create(
                args.topic,
                args.audience,
                variants,
                panel_size=args.panel_size,
                context=args.context or "",
                profile=args.profile,
            )
    except (ValueError, TypeError, json.JSONDecodeError, FileNotFoundError) as e:
        sys.exit(str(e))
    store.save(pid, project)
    print(
        json.dumps(
            {
                "project_id": pid,
                "profile": project.get("profile", "offer"),
                "mode": project.get("mode", "single"),
                "variants": list(project["variants"]),
            },
            ensure_ascii=False,
        )
    )


def cmd_run(args):
    project = _load_project(args.project_id)
    if args.mode == "prompts":
        if runner.is_funnel_project(project):
            out = runner.run_funnel_prompts(project)
        else:
            out = runner.run_prompts(project)
        if args.out:
            with open(args.out, "w", encoding="utf-8") as f:
                json.dump(out, f, ensure_ascii=False, indent=1)
        print(f"{len(out)} prompts → {args.out or '(stdout 未印，用 --out 存檔)'}")
    else:
        progress = lambda d, n: print(f"{d}/{n}", file=sys.stderr)
        if runner.is_funnel_project(project):
            runner.run_funnel_auto(project, get_embed_fn(), progress=progress)
        else:
            runner.run_auto(project, progress=progress)
        store.save(args.project_id, project)
        print("utterances 已收齊並存檔")


def cmd_score(args):
    project = _load_project(args.project_id)
    if runner.is_funnel_project(project):
        step_results = project.get("step_results") or {}
        if not any(step_results.values()):
            sys.exit("還沒跑 run --mode auto，沒有步驟評分資料")
        result = F.summarize_funnel(project)
        for row in result["ranking"]:
            pct = round(row["final_retention"] * 100)
            print(
                f"第 {row['variant_id']} 方案 | {result['panel_size']} 人裡 {row['completed_count']} 人走完（{pct}%）"
            )
        return
    if not project.get("utterances"):
        sys.exit("還沒跑 run --mode auto，沒有台詞不能計分")
    result = P.score(project, get_embed_fn())
    for row in result["ranking"]:
        print(f"第 {row['variant_id']} 條 | 100 人裡 {round(row['top2box']*100)} 人選它")
    store.save(args.project_id, project)


def cmd_report(args):
    project = _load_project(args.project_id)
    if runner.is_funnel_project(project):
        step_results = project.get("step_results") or {}
        if not any(step_results.values()):
            sys.exit("還沒跑 run --mode auto，沒有台詞不能出報告")
        rep = F.summarize_funnel(project)
        print(json.dumps(rep, ensure_ascii=False, indent=2))
        return
    if not project.get("utterances"):
        sys.exit("還沒跑 run --mode auto，沒有台詞不能出報告")
    result = P.score(project, get_embed_fn())
    rep = runner.build_report(args.project_id, project, result)
    rep.pop("backend_health", None)  # CLI 使用者面 = 憲法；後台指標不印
    print(json.dumps(rep, ensure_ascii=False, indent=2))


def cmd_compare(args):
    project = _load_project(args.project_id)
    if runner.is_funnel_project(project):
        sys.exit("多步驟漏斗專案請查看 score / report 的相對排名與每步留存比較")
    if not project.get("utterances"):
        sys.exit("還沒跑 run --mode auto，沒有台詞不能比較")
    result = P.score(project, get_embed_fn())
    try:
        print(json.dumps(P.compare(result, args.a, args.b), ensure_ascii=False))
    except KeyError as e:
        sys.exit(str(e))


def cmd_followup(args):
    project = _load_project(args.project_id)
    if runner.is_funnel_project(project):
        sys.exit("多步驟漏斗報告已列出各步驟流失原因與代表原話")
    if not project.get("utterances"):
        sys.exit("還沒跑 run --mode auto，沒有台詞不能追問")
    result = P.score(project, get_embed_fn())
    try:
        out = runner.run_followups(project, result, args.variant, limit=args.limit)
    except (KeyError, ValueError, RuntimeError) as e:
        sys.exit(str(e))
    print(json.dumps(out, ensure_ascii=False, indent=2))


def cmd_fetch(args):
    from adapters.social_fetch import fetch_url
    items = fetch_url(args.url, limit=args.limit)
    if args.out:
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(items, f, ensure_ascii=False, indent=2)
        print(f"已擷取 {len(items)} 則真實聲音 → {args.out}")
    else:
        print(json.dumps(items, ensure_ascii=False, indent=2))


def main():
    ap = argparse.ArgumentParser(prog="panel")
    sub = ap.add_subparsers(required=True)
    profile_names = [p["name"] for p in list_profiles()]
    c = sub.add_parser("create"); c.add_argument("--topic", required=True); c.add_argument("--audience", required=True); c.add_argument("--file", required=True); c.add_argument("--context", default=""); c.add_argument("--profile", choices=profile_names, default="offer"); c.add_argument("--panel-size", type=int, default=100); c.set_defaults(fn=cmd_create)
    r = sub.add_parser("run"); r.add_argument("project_id"); r.add_argument("--mode", choices=["prompts", "auto"], default="prompts"); r.add_argument("--out"); r.set_defaults(fn=cmd_run)
    s = sub.add_parser("score"); s.add_argument("project_id"); s.set_defaults(fn=cmd_score)
    rp = sub.add_parser("report"); rp.add_argument("project_id"); rp.set_defaults(fn=cmd_report)
    cp = sub.add_parser("compare"); cp.add_argument("project_id"); cp.add_argument("--a", required=True); cp.add_argument("--b", required=True); cp.set_defaults(fn=cmd_compare)
    fu = sub.add_parser("followup"); fu.add_argument("project_id"); fu.add_argument("--variant", required=True); fu.add_argument("--limit", type=int, default=5); fu.set_defaults(fn=cmd_followup)
    ft = sub.add_parser("fetch"); ft.add_argument("url"); ft.add_argument("--limit", type=int, default=20); ft.add_argument("--out"); ft.set_defaults(fn=cmd_fetch)
    args = ap.parse_args()
    args.fn(args)


if __name__ == "__main__":
    main()
