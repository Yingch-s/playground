"""Public activity is derived from stored states. Diagnostic text stays in the console."""

NOTES = {
    "queued": "已加入队列。",
    "asset": "已读取你选择的图片。",
    "planner": "已规划目标、操作方式和胜负条件。",
    "review": "已确定要试玩的操作与计分规则。",
    "implement": "已制作场景和互动玩法。",
    "edit": "已在原版基础上应用修改。",
    "package": "已准备好可以试玩的版本。",
    "visual": "已检查游戏画面中的文字。",
    "repair": "已针对试玩发现的问题进行调整。",
    "resume": "已接续上次保存的进度。",
    "reuse": "已找回通过试玩的版本，准备重新保存。",
    "backoff": "服务暂时繁忙，正在自动重试。",
    "upload": "已保存此版本。",
    "cancelled": "已停止这次创作。",
    "fail": "本次试玩未通过。",
    "accept": "试玩检查已通过。",
    "done": "已完成。",
    "restore": "已将选中的历史版本另存为草稿。",
}

ERRORS = {
    "patch_format": "本次修改格式有误，请重试或把需求拆成几步。原版已保留。",
    "patch_context_not_unique": "没能确定要修改的部分，请描述具体的对象和动作。",
    "edit_source_format": "这次修改未完成，请重试。原版已保留。",
    "edit_unchanged": "这次修改没有改变游戏，请补充具体要求。",
    "repair_unchanged": "自动修复未能解决问题，请调整要求后重试。",
    "rewrite_not_allowed": "修改范围较大，请拆分改动或选择重新生成。",
    "source_size": "游戏内容过多，请精简玩法后重试。",
    "invalid_checkpoint": "上次进度已失效，请重新生成。",
    "spec_invalid": "暂时无法确定玩法，请简化操作和计分要求。",
    "content_rejected": "请调整创意或素材，移除不适合公开展示的内容。",
    "upload_failed": "游戏未能保存，请稍后重试。",
    "job_timeout": "本次生成超时，请稍后重试。",
    "version_unavailable": "原版本暂不可用，请选择其他版本。",
    "package_too_large": "游戏内容过多，请简化玩法或减少素材。",
    "recovery_missing": "上次的临时版本已过期，请重新生成。",
    "platform_budget": "今日生成服务已达上限，请在北京时间零点后重试。",
    "platform_paused": "平台已暂停生成，已有作品仍可查看。",
    "model_request_budget": "这次未能完成所有步骤，请简化玩法后重试。",
    "model_http_429": "生成服务暂时繁忙，请稍后重试。",
    "isolated_runner_failed": "试玩服务暂时不可用，请稍后重试。",
    "browser_timeout": "试玩检查超时，请稍后重试。",
    "verification_failed": "试玩没有通过，请简化操作或明确胜负条件后重试。",
}


def activity(event):
    step = event.get("step")
    raw = str(event.get("message") or "")
    state = "done"
    if step not in NOTES and step != "verify":
        step = "progress"
    text = NOTES.get(step, "已记录这一步的进度。")
    if step == "verify":
        if raw.startswith("桌面和触屏"):
            text = "桌面和触屏的胜负、计分和重玩检查已通过。"
        elif raw.startswith("验证环境"):
            text, state = "试玩服务暂时不可用，已停止自动修改。", "problem"
        elif raw.startswith("试玩未通过"):
            text, state = "试玩发现问题，需要调整后再检查。", "problem"
        else:
            text = "已完成一轮试玩。"
    if step == "fail" or raw in ("这一步未完成", "策划未通过内容检查"):
        state, text = "failed", "这一步未能完成。"
    elif step == "backoff":
        state = "problem"
    return dict(step=step, state=state, message=text,
                ms=event.get("ms", 0), revision=event.get("revision", 0))


def creator_detail(item):
    code = item.pop("error_code", None)
    item["error"] = None
    if item["status"] == "failed":
        item["error"] = ("游戏已通过试玩，但保存失败。可重新保存，不扣次数。" if item["retry_upload"]
                         else ERRORS.get(code, "生成服务暂时不可用，请稍后重试。"))
    item["events"] = [activity(event) for event in item.get("events") or [] if isinstance(event, dict)]
    report = item.get("visual")
    if report:
        advice = {"clipped": "有些文字可能超出画面", "overlap": "文字可能相互遮挡",
                  "small": "手机上的文字可能偏小", "contrast": "文字与背景颜色较接近"}
        item["visual"] = {"has_text": bool(report.get("texts")), "findings": [
            {"kind": f["kind"], "message": advice[f["kind"]], "frame": f.get("frame", "")}
            for f in report.get("findings", []) if f.get("kind") in advice]}
    return item
