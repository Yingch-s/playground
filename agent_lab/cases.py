"""Original briefs and independent executable acceptance tests. No game implementations."""
BRIEFS = {
    "harbor": """《暮光靠岸》横版暮色海港。画出有结构的帆船、灯塔、层叠山影、倒影和浮标。
按住任意位置或空格蓄力，松开后船带惯性滑行约 1.4 秒，停在两个浮标之间才赢。
时间 0 到 2 秒线性蓄力，超过 2 秒封顶，不来回。蓄力 0.85 至 1.15 秒（含边界）成功，
其余为太短或太远。蓄力条清楚标出目标甜区，起手即可玩。成功得 1 分，失败 0 分。
按下即 playing，结算前不能二次施力。state 额外返回 boatX（真实船中心横坐标）和 power（0 到 1）。""",
    "garden": """《萤灯花园》月夜温室中的 3×3 发光花灯解谜，画出玻璃花瓣、藤蔓、萤火和亮暗反差。
九盏灯中心横坐标分别为 352、480、608，纵坐标 158、286、414。鼠标或手指点灯中心后，
该灯和上下左右邻居立即反转，斜角不变，界面空白处点按无效。
初始中央及其正上、正下、正左、正右五盏亮。四步之内全亮即赢，否则第四步结束失败。
score 等于亮灯数。state 额外返回 moves 步数和 lights（从左上按行读取的 9 位 0/1 字符串）。
不显示解法，只给清晰简短的点击规则。""",
    "chime": """《风铃轨道》一段山谷夜航的节奏小品，彩色纸鹤在三条有纵深的发光风带上接风铃。
初始在中轨，点第一下任意位置或按空格只开始，之后左右键每次移动一轨或点画面左中右三等分
直接选轨。按从左到右 0,1,2 编号。风铃要提前飞来，明确显示下一颗到达的轨道和时机。
从开始计时，第 1.5、3.0、4.5 秒依次在左、右、中轨到达判定线，那一刻在对应轨道即自动接住加 1 分，
漏一个立刻失败，三颗全接住获胜。开始前停在 ready，显示玩法和精美场景。state 额外返回 lane（数字）。""",
}

def check(label, phase, score, **extra):
    return ["check", label, {"phase": phase, "score": score, **extra}]


def lamp(i):
    return ["click", 352 + 128 * (i % 3), 158 + 128 * (i // 3)]


PROBES = {
    "harbor": [
        check("start", "ready", 0), ["down", 365, 268], ["wait", 60],
        check("charging", "playing", 0, power=[0.49, 0.51]), ["up"], ["wait", 32],
        check("coasting", "playing", 0), ["wait", 90], check("win", "won", 1),
        ["click", 456, 260], check("reset", "ready", 0),
        ["hold", "Space"], ["wait", 12], ["release", "Space"], ["wait", 130],
        check("short", "lost", 0), ["press", "KeyR"], ["down", 320, 250], ["wait", 145],
        ["up"], ["wait", 130], check("long", "lost", 0),
    ],
    "garden": [
        check("start", "ready", 5, moves=0, lights="010111010"),
        ["click", 32, 210], check("outside", "ready", 5, moves=0),
        lamp(4), check("center", "playing", 0, moves=1, lights="000000000"),
        lamp(4), lamp(4), lamp(4), check("loss", "lost", 5, moves=4),
        ["click", 210, 210], check("reset", "ready", 5, moves=0),
        lamp(0), check("corner", "playing", 4, moves=1, lights="100011010"),
        lamp(2), lamp(6), lamp(8), check("win", "won", 9, moves=4, lights="111111111"),
    ],
    "chime": [
        check("start", "ready", 0, lane=1), ["press", "Space"], ["wait", 93],
        check("miss", "lost", 0), ["press", "KeyR"], check("reset", "ready", 0, lane=1),
        ["click", 365, 200], ["press", "ArrowLeft"], ["wait", 75],
        check("before", "playing", 0, lane=0), ["wait", 20], check("first", "playing", 1, lane=0),
        ["press", "ArrowRight"], ["press", "ArrowRight"], ["wait", 90],
        check("second", "playing", 2, lane=2), ["click", 480, 260], ["wait", 90],
        check("win", "won", 3, lane=1),
    ],
}
TOUCH = {
    "harbor": [["down", 295, 250], ["wait", 60], ["up"], ["wait", 126], check("touch", "won", 1)],
    "garden": [lamp(8), lamp(6), lamp(2), lamp(0), check("touch", "won", 9, moves=4)],
    "chime": [["click", 100, 230], ["click", 100, 230], ["wait", 92], ["click", 822, 230],
              ["wait", 90], ["click", 460, 230], ["wait", 90], check("touch", "won", 3, lane=1)],
}


def probes(case, spec):
    if case != "custom":
        return PROBES[case], TOUCH[case]
    # The planner may supply only bounded actions. Expected outcomes are fixed here.
    test = lambda name, phase: ["check", name, {"phase": phase}]
    win, loss = spec["win_path"], spec["loss_path"]
    desktop = [check("start", "ready", 0), *loss, test("loss", "lost"),
               ["press", "KeyR"], check("reset", "ready", 0), *win, test("win", "won")]
    return desktop, [*win, test("touch", "won")]
