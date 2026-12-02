"""cli.py — 鐵律：本檔不出現任何計分公式，一切呼叫 panel_core。"""

import argparse
import json
import sys
import uuid

sys.path.insert(0, __file__.rsplit("/", 2)[0])  # panel_core/ 根

from panel_core import panel as P  # noqa: E402
from adapters import runner, store  # noqa: E402
from adapters.embedding import get_embed_fn  # noqa: E402


def cmd_create(args):
    variants = [line.strip() for line in open(args.file, encoding="utf-8") if line.strip()]
    pid = str(uuid.uuid4())[:8]
    project = P.create(args.topic, args.audience, variants, context=args.context or "")
    store.save(pid, project)
    print(json.dumps({"project_id": pid, "variants": list(project["variants"])}, ensure_ascii=False))


def cmd_run(args):
    project = store.load(args.project_id)
    if args.mode == "prompts":
        out = runner.run_prompts(project)
        if args.out:
            with open(args.out, "w", encoding="utf-8") as f:
                json.dump(out, f, ensure_ascii=False, indent=1)
        print(f"{len(out)} prompts → {args.out or '(stdout 未印，用 --out 存檔)'}")
    else:
        runner.run_auto(project, progress=lambda d, n: print(f"{d}/{n}", file=sys.stderr))
        store.save(args.project_id, project)
        print("utterances 已收齊並存檔")


def cmd_score(args):
    project = store.load(args.project_id)
    result = P.score(project, get_embed_fn())
    for row in result["ranking"]:
        print(f"第 {row['variant_id']} 條 | 100 人裡 {round(row['top2box']*100)} 人選它")
    store.save(args.project_id, project)


def cmd_report(args):
    project = store.load(args.project_id)
    if not project["utterances"]:
        sys.exit("還沒跑 run --mode auto，沒有台詞不能出報告")
    result = P.score(project, get_embed_fn())
    rep = runner.build_report(args.project_id, project, result)
    rep.pop("backend_health", None)  # CLI 使用者面 = 憲法；後台指標不印
    print(json.dumps(rep, ensure_ascii=False, indent=2))


def cmd_compare(args):
    project = store.load(args.project_id)
    result = P.score(project, get_embed_fn())
    print(json.dumps(P.compare(result, args.a, args.b), ensure_ascii=False))


def cmd_followup(args):
    project = store.load(args.project_id)
    result = P.score(project, get_embed_fn())
    out = runner.run_followups(project, result, args.variant, limit=args.limit)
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
    c = sub.add_parser("create"); c.add_argument("--topic", required=True); c.add_argument("--audience", required=True); c.add_argument("--file", required=True); c.add_argument("--context", default=""); c.set_defaults(fn=cmd_create)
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
