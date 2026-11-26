"""報告組裝 — 核心輸出 + 憲法展示層。計分全部來自 panel_core。"""

import panel_core.report as report_mod  # 模組本體，不是 __init__ 導出的函式


def build_report(project_id: str, project: dict, result: dict) -> dict:
    user_report = report_mod.render(result)
    user_report.update({
        "project_id": project_id,
        "topic": project["topic"],
        "variants": project["variants"],
        "panel_size": len(project["panel"]),
        "panels_validated": result.get("panels_validated", False),
        # 憲法第 6 條：Top2Box/CI 只進後台欄位，前端不准渲染
        "backend_health": {
            e["variant_id"]: {"top2box": e["top2box"], "top2box_ci": e.get("top2box_ci")}
            for e in result["per_variant"]
        },
    })
    return user_report