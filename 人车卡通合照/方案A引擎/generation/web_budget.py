"""Optional single-instance test site cap. Never shares a CLI evaluation grant."""
import re

from .trial_budget import TrialBudget
from .poster_prompts import LOCAL_PROMPTS


class WebBudgetBlocked(ValueError):
    """Do not submit or suggest a retry while this test site is out of quota."""


def configured_budget(env, route):
    if route == "comfyui":
        return None
    name, limit, unit = [env.get("HIMA_WEB_" + key) for key in ("BUDGET_ID", "BUDGET_FEN", "UNIT_FEN")]
    if all(v is None for v in (name, limit, unit)):
        return None  # Unchanged legacy configuration, never a consumer release.
    if (not re.fullmatch("[A-Za-z0-9_-]{1,64}", name or "") or
            not all(re.fullmatch("[1-9][0-9]{0,8}", v or "") for v in (limit, unit))):
        raise WebBudgetBlocked("请核对网页预算编号、总分额和单次上限")
    if int(unit) > int(limit) or (route == "seedream55_person" and int(unit) < 18):
        raise WebBudgetBlocked("网页预算无法覆盖单次费用")
    return {"id": name, "max_fen": int(limit), "unit_fen": int(unit)}


def reserve_submission(root, env, task_id, choice, req):
    route = choice["provider"]
    current = configured_budget(env, route)
    if choice.get("web_budget") != current:
        raise WebBudgetBlocked("网页预算已变化，旧任务不得跨额度提交")
    paired = choice.get("reference_mode") == "T03"
    if paired and (not current or current["unit_fen"] < 23 or route != "seedream55_person"
                   or choice.get("prompt_version") not in LOCAL_PROMPTS
                   or req.metadata["prompt_version"] != choice["prompt_version"]
                   or req.metadata["reference_mode"] != "T03"):
        raise WebBudgetBlocked("整人实验额度或版本不符")
    if not current:
        return
    unit = current["unit_fen"]
    limit = current["max_fen"]
    roles = ["identity", "style_pose"] if paired else ["identity"]
    if [r.role for r in req.references] != roles or req.output.get("size") != "1024x1536":
        raise WebBudgetBlocked("网页计费条件已变化")
    try:
        ledger = TrialBudget(root / "budgets" / current["id"], max_fen=limit, max_calls=limit // unit)
        ledger.reserve(task_id, unit)
    except ValueError as exc:
        raise WebBudgetBlocked("网页试用额度不可用") from exc
