"""Per-version memory and independent edit constraints for one game's ancestry."""
from __future__ import annotations

import re

from gateway import LabError
from rules import TERMINAL_SCORE, freeze, score_in_brief


COLOR = re.compile(r"配色|改色|颜色|色调|[亮底背]色|薄荷绿|[红橙黄绿蓝紫黑白粉青灰]色|#[a-f0-9]{6}(?![a-f0-9])|\b(colou?r|palette|recolou?r)\b", re.I)
MECHANICS = re.compile(
    r"难度|加速|减速|移动速度|加分|扣分|得[0-9一二三四五六七八九十]+分|通关条件|"
    r"增加.*(按键|操作|键盘|玩法|时间)|(?:修改|改成|调整|改变|新增|改为).{0,6}(?:规则|操作方式|顺序|时限)|"
    r"蓄力区间|(?:第)?\d+\s*帧|(?:win|lose|score)\s*(?:at|to|by)\s*\d", re.I)
CHANGE_SCORE = re.compile(
    r"(?:计分|得分|分数|满分|加分|扣分|奖励分|得点).{0,6}(?:改|调|加倍|翻倍|增|减|提高|降低)|"
    r"(?:改|调|改变|重做|增加|提高|降低|翻倍).{0,5}(?:计分|得分|分数|满分|积分|扣分)|"
    r"(?:每|得|加|扣|赢|输|成功|失败|总计|目标|奖励).{0,8}\d+\s*分(?!钟)|"
    r"\b(?:score|points?)\b", re.I)
CHARGE = re.compile(r"帧|蓄力时间|窗口|区间|范围|难度|计时|时长|秒|(?:frames?|duration|window)\b", re.I)
PROTECTED = ("win_score", "loss_score", "charge_frames")
PATHS = ("win_path", "loss_path", "touch_win_path", "touch_loss_path")
HISTORY_LENGTH = 4


def color_only(brief, original_score=None):
    if not COLOR.search(brief):
        return False
    # Restating an unchanged score should not disable the original action paths or visual checks.
    if TERMINAL_SCORE.search(brief):
        if original_score is None or score_in_brief(brief) != original_score:
            return False
        brief = TERMINAL_SCORE.sub("", brief)
    brief = re.sub(r"(?:分数|得分|计分|操作|规则|难度)(?:保持)?不变|(?:保留|不改变|不改)(?:原有|原版)?(?:分数|得分|计分|操作|规则|难度)", "", brief)
    return not (MECHANICS.search(brief) or CHANGE_SCORE.search(brief))


def intent(brief):
    if color_only(brief):
        return "palette"
    if CHANGE_SCORE.search(brief) or score_in_brief(brief) is not None:
        return "score"
    if CHARGE.search(brief):
        return "timing"
    if re.search(r"键盘|按键|操作|拖动|滑动|长按|input|control", brief, re.I):
        return "input"
    return "other"


def remember(previous, request, version, design):
    """Keep recent edits, plus the last archived excerpt of each kind on this branch."""
    history = previous or {}
    older = dict(history.get("older", {}))
    recent = list(history.get("recent", []))
    milestones = dict(history.get("milestones", {}))
    brief = " ".join(request.split())
    item = {"version": version, "kind": intent(brief) if previous else "create",
            "request": brief[:180] + ("…" if len(brief) > 180 else ""),
            "win_score": design.get("win_score")}
    if design.get("charge_frames"):
        item["charge_frames"] = design["charge_frames"]
    recent.append(item)
    for entry in recent[:-HISTORY_LENGTH]:
        k = entry["kind"]
        older[k] = older.get(k, 0) + 1
        text = entry["request"]
        milestones[k] = {"version": entry["version"], "request": text[:72] + ("…" if len(text) > 72 else "")}
    return {"origin": history.get("origin", version), "turns": history.get("turns", 0) + 1,
            "older": older, "milestones": milestones, "recent": recent[-HISTORY_LENGTH:]}


def constrain(proposed, brief, base=None):
    """An edit may change only the rules implicated by the author, before code is generated."""
    design = freeze(proposed, brief)
    if not base:
        return design
    old = base["design"]
    keep = set()
    if color_only(brief, old.get("win_score")):
        # In particular, don't let the new planner substitute a different example action script.
        keep.update((*PROTECTED, *PATHS, "rules", "checks", "goal", "controls", "title"))
    else:
        if score_in_brief(brief) is None and not CHANGE_SCORE.search(brief):
            keep.add("win_score")
        if not re.search(r"(?:失败|输掉|失败时|lose|loss).{0,12}(?:分|score|point)|扣分", brief, re.I):
            keep.add("loss_score")
        if not CHARGE.search(brief):
            keep.add("charge_frames")
    return {**design, **{key: old[key] for key in keep if key in old}}


def same_code(old, new):
    """Cheap no-op test for JS formatting outside quoted strings and templates."""
    tokens = r"""(?:'(?:\\.|[^'\\])*'|"(?:\\.|[^"\\])*"|\x60(?:\\.|[^\x60\\])*\x60|[\w$]+|[^\s])"""
    return old == new or re.findall(tokens, old) == re.findall(tokens, new)


def requested_rgb(brief):
    tail = re.split(r"改成|改为|换成|换为|变为|变成|调整为|替换为|\bto\b", brief, flags=re.I)[-1]
    colors = re.findall(r"#([0-9a-f]{6})(?![0-9a-f])", tail, re.I)
    if colors:
        return (tuple(bytes.fromhex(colors[0])), 30) if len(set(colors)) == 1 else (None, 0)
    palette = {"薄荷绿": (105, 230, 188), "天蓝色": (115, 191, 245), "粉色": (253, 155, 186),
               "红色": (232, 54, 60), "绿色": (62, 199, 85), "蓝色": (58, 119, 230),
               "紫色": (150, 88, 210), "黄色": (243, 217, 67), "橙色": (244, 141, 52)}
    # Match the destination, not the old colour in "from X to Y".
    hits = []
    for name, rgb in palette.items():
        if name in tail:
            hits.append(rgb)
            tail = tail.replace(name, "")
    return (hits[0], 92) if len(hits) == 1 else (None, 0)


def _measure(before, after, target, tolerance):
    from PIL import Image, ImageChops
    def maximum(image):
        red, green, blue = image.split()
        return ImageChops.lighter(red, ImageChops.lighter(green, blue))
    with Image.open(before) as a, Image.open(after) as b:
        if a.size != b.size:
            raise LabError("edit_reference_missing")
        left, right = a.convert("RGB"), b.convert("RGB")
        delta = maximum(ImageChops.difference(left, right))
        changed = delta.point(lambda p: 255 if p >= 14 else 0)
        count = changed.histogram()[255]
        if target is None:
            return count, count
        ref = Image.new("RGB", a.size, target)
        old_distance = maximum(ImageChops.difference(left, ref))
        new_distance = maximum(ImageChops.difference(right, ref))
        nearer = ImageChops.subtract(old_distance, new_distance).point(lambda p: 255 if p >= 12 else 0)
        near = new_distance.point(lambda p: 255 if p <= tolerance else 0)
        mask = ImageChops.darker(changed, ImageChops.darker(nearer, near))
        return count, mask.histogram()[255]


def compare_palette(reference, candidate, brief):
    """Only compare deterministic, matched gameplay frames, never the wall-clock cover."""
    best = {"changed_pixels": 0, "toward_color": 0}
    rgb, tolerance = requested_rgb(brief)
    pairs = 0
    for name in ("start", "win", "loss", "touch", "touch_loss"):
        left, right = reference / f"{name}.png", candidate / f"{name}.png"
        if not (left.is_file() and right.is_file()):
            continue
        pairs += 1
        changed, toward = _measure(left, right, rgb, tolerance)
        if toward > best["toward_color"] or (toward == 0 and changed > best["changed_pixels"]):
            best = {"changed_pixels": changed, "toward_color": toward, "frame": name}
    if not pairs:
        raise LabError("edit_reference_missing")
    return {**best, "checked_frames": pairs, "color_target": rgb is not None,
            "visible": best["toward_color"] >= 12}
