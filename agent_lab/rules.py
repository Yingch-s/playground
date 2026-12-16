"""Bounded input language and independent checks compiled before code generation."""
import re

KEYS = {"ArrowLeft","ArrowRight","ArrowUp","ArrowDown","Space","KeyA","KeyD","KeyW","KeyS"}
KEY_OPS = {"hold","release","press"}


def point(x, y):
    return type(x) is int and type(y) is int and 0 <= x < 960 and 0 <= y < 540


def actions(path, *, touch=False):
    frames = moves = 0
    pointer = used = False
    held = set()
    for a in path:
        match a:
            case ["wait", n] if type(n) is int and 1 <= n <= 1200:
                frames += n
                continue
            case ["click" | "down", x, y] if not pointer and point(x,y):
                pointer = a[0] == "down"
            case ["up"] if pointer:
                pointer = False
            case ["move", x, y] if pointer and point(x,y):
                moves += 1
            case ["drag" | "swipe", x, y, u, v, n] if (
                not pointer and point(x,y) and point(u,v) and (x,y)!=(u,v)
                and type(n) is int and 1 <= n <= 120):
                frames += n
                moves += min(n, 24)
            case ["hold" | "release" | "press", str(key)] if (
                not touch and key in KEYS and (key in held) == (a[0] == "release")):
                if a[0] == "hold":
                    held.add(key)
                elif a[0] == "release":
                    held.remove(key)
            case _:
                raise ValueError("invalid or unpaired input action")
        used = True
    if not used or pointer or held or frames > 1500 or moves > 96 or len(path) > 30:
        raise ValueError("unsupported trace")
    return path


TERMINAL_SCORE = re.compile(
    r"(?:通关|胜利|成功|获胜|最终|满分)\s*(?:时|后)?\s*"
    r"(?:总计|总分|获得|得分|得|为|是|达到|应为|仍为|保持|改为|改成|[:：]){0,3}\s*"
    r"(\d{1,6})\s*分(?!钟|之)|(?<![\d.])(\d{1,6})\s*分\s*(?:即|就|才)?(?:通关|获胜|胜利)")


def score_in_brief(brief):
    # Only adopt an unambiguous, explicitly named terminal score. Never treat time as points.
    hits = TERMINAL_SCORE.findall(brief)
    values = {int(a or b) for a,b in hits}
    if len(values)==1:
        return values.pop()


def freeze(spec, brief):
    """Only numbers and typed paths enter the runner. A code patch cannot change them."""
    target = score_in_brief(brief)
    if target is not None:
        spec = {**spec, "win_score":target}
    # Honor explicit inclusive frame intervals even when the example program or plan disagrees.
    match = re.search(r"第?\s*(\d{1,4})\s*帧?\s*(?:至|到|[-–~])\s*第?\s*(\d{1,4})\s*帧", brief)
    if match and (spec.get("charge_frames") or "蓄力" in brief):
        lo,hi=map(int,match.groups())
        if 2 <= lo <= hi <= 1199:
            spec={**spec,"charge_frames":[lo,hi]}
    return spec


def checks(spec):
    def check(name, phase, score):
        return ["check",name,{"phase":phase,"score":score}]
    reset = ["press","KeyR"]
    win, loss = spec["win_path"], spec["loss_path"]
    goal, miss = spec["win_score"], spec["loss_score"]
    desktop = [check("start","ready",0), *loss, check("loss","lost",miss),
               reset, check("reset","ready",0)]
    # Derive two near-misses independently of the planner's example loss.
    if spec.get("charge_frames"):
        low, high = spec["charge_frames"]
        for label,n in (("short",low-1),("long",high+1)):
            desktop += [["down",480,270],["wait",n],["up"],["wait",180],
                        check(label,"lost",miss),reset]
        for label,n in (("lower",low),("upper",high)):
            desktop += [["down",480,270],["wait",n],["up"],["wait",180],
                        check(label,"won",goal),reset]
    desktop += [*win,check("win","won",goal)]
    touch = [*(spec.get("touch_loss_path") or loss),check("touch_loss","lost",miss),
             ["click",480,270],check("touch_reset","ready",0),
             *(spec.get("touch_win_path") or win),check("touch","won",goal)]
    return desktop,touch
