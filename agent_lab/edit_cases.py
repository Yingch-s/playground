"""Frozen public fixtures for the edit-only benchmark. These assertions never reach a model."""
from pathlib import Path
from hashlib import sha256
import json

from cases import check

ROOT=Path(__file__).resolve().parents[1]
BASES={
    "grove":"9a553b68a7f078734f7df5e2cd015b196aa2978d6854b69c679e0c87b9bc71cd",
    "reef":"aa1c9d1610f21c924e5d3f9918ca8a6e86fa355ed417ce3a21df6c8d418b7cd2",
    "kite":"70365bb2651aa89f98fff438287571f741d5b989e74f4b131500abc99a15c8bc",
}
PROMPTS={
    "grove-color":"只把竹林棋盘中央禁格小方块的填色 #933d31 改为亮紫色 #8251E8，其他颜色和玩法保持不变。",
    "grove-difficulty":"把滑动走一格的最短距离从 80 像素减至 40 像素，含 40，更新对应提示。保留方向键、得分和禁格。",
    "grove-rule":"到达出口时把通关得分从 4 改为 7，途中和失败仍为 0 分。其他规则不变。",
    "grove-input":"保留方向键和滑动，增加键盘 WASD，每次 W、A、S、D 分别走上、左、下、右一格。保持全部原有规则。",
    "reef-color":"只把右上角得分框的填色 #144e5b 换成紫色 #7142B8。其他画面和规则全部保持不变。",
    "reef-difficulty":"增加一次喂食。红鱼仍吃一次，黄鱼要吃三次。顺序不限，每次 1 分，两鱼都刚好吃够共 4 分时才通关，多喂立即失败。同步提示、进度和得分上限。",
    "reef-rule":"交换两条鱼所需的份数，红鱼两次、黄鱼一次。顺序不限，每次 1 分，刚好喂满共 3 分通关，多喂立即失败。提示和进度也要更新。",
    "reef-input":"在原来点左右两边喂鱼之外，增加按键盘左方向键喂红鱼一次、右方向键喂黄鱼一次。保留原来的顺序、得分和胜负规则。",
    "kite-color":"只把风筝纸面渐变的中间色 #e44a3e 改成蓝色 #2778EF，其他颜色、尾巴、布局、玩法不变。",
    "kite-difficulty":"上滑放飞的距离改为严格超过 60 像素。下滑超过 100 像素仍坠落。同步修改提示和拖动中的判断，保留计分。",
    "kite-rule":"只把风筝放飞成功的得分从 1 改为 3，结算文字同步，失败仍然 0 分。保留原来的滑动距离。",
    "kite-input":"保留原来的上下滑动。额外支持按一次键盘上方向键直接放飞成功得 1 分，按一次下方向键直接坠落得 0 分。"
}
COLORS={"grove":("#933d31","#8251e8"),"reef":("#144e5b","#7142b8"),"kite":("#e44a3e","#2778ef")}


def base(name):
    folder=ROOT/"api/examples"/name
    source=(folder/"game.js").read_text("utf8")
    if sha256(source.encode()).hexdigest()!=BASES[name]:
        raise ValueError("changed fixture "+name)
    return source,json.loads((folder/"details.json").read_text("utf8"))


def steps(case):
    game,kind=case.split("-")
    start=check("start","ready",0)
    reset=[["press","KeyR"],check("reset","ready",0)]
    desktop=[start]
    def key(name):
        return ["press",name]
    def drag(dx=0,dy=0):
        return ["swipe",480,270,480+dx,270+dy,6]
    if game=="grove":
        score=7 if kind=="rule" else 4
        desktop+=[key("ArrowRight"),key("ArrowUp"),check("loss","lost",0),*reset]
        desktop+=[key("ArrowUp")]*2+[key("ArrowRight")]*2+[check("win","won",score)]
        if kind=="input":
            desktop+=[key("KeyR"),key("KeyD"),key("KeyA"),key("KeyW"),key("KeyS"),key("KeyW"),
                      key("KeyW"),key("KeyD"),key("KeyD"),check("keys","won",score)]
        # A ignored short swipe keeps the player on the bottom row. Exactly two up and two right win.
        threshold=40 if kind=="difficulty" else 80
        touch=[drag(threshold-1),drag(0,-threshold),drag(0,-threshold),drag(threshold),drag(threshold),
               check("touch","won",score)]
    elif game=="reef":
        red=["click",240,273]
        yellow=["click",720,273]
        r,y={"rule":(2,1),"difficulty":(1,3)}.get(kind,(1,2))
        desktop+=[red]*(r+1)+[check("loss","lost",r),*reset]
        desktop+=[yellow]*(y+1)+[check("over","lost",y),key("KeyR")]
        desktop+=[red]*r+[yellow]*(y-1)+[check("before","playing",r+y-1),yellow,check("win","won",r+y)]
        if kind=="input":
            desktop+=[key("KeyR"),key("ArrowRight"),key("ArrowRight"),key("ArrowLeft"),check("keys","won",3),
                      key("KeyR"),key("ArrowLeft"),key("ArrowLeft"),check("badkeys","lost",1)]
        touch=[yellow]*y+[red]*r+[check("touch","won",r+y)]
    else:
        score=3 if kind=="rule" else 1
        threshold=60 if kind=="difficulty" else 100
        desktop+=[drag(0,100),check("downlimit","playing",0),drag(0,101),check("loss","lost",0),*reset,
                  drag(0,-threshold),check("uplimit","playing",0),drag(0,-threshold-1),check("win","won",score)]
        if kind=="input":
            desktop+=[key("KeyR"),key("ArrowUp"),check("keys","won",1),key("KeyR"),
                      key("ArrowDown"),check("badkeys","lost",0)]
        touch=[drag(0,-82 if kind=="difficulty" else -135),check("touch","won",score)]
    return desktop,touch


def oracle(case,source):
    """A manually specified positive control for each test, never part of the model input."""
    name,kind=case.split("-")
    if kind=="color":
        old,new=COLORS[name]
        return source.replace(old,new)
    edits={
      "grove-rule":[("score=4;","score=7;")],
      "grove-input":[("const dirs={","const dirs={KeyW:[-1,0],KeyA:[0,-1],KeyS:[1,0],KeyD:[0,1],")],
      "grove-difficulty":[(">=6400",">=1600"),("滑动 80 像素","滑动 40 像素")],
      "reef-rule":[("redFed===1:yellowFed===2","redFed===2:yellowFed===1"),("redFed,1","redFed,2"),("yellowFed,2","yellowFed,1"),
                   ("红鱼喂一次 · 黄鱼喂两次","红鱼喂两次 · 黄鱼喂一次")],
      "reef-difficulty":[("yellowFed===2","yellowFed===3"),("score===3","score===4"),("yellowFed,2","yellowFed,3"),
                         ("黄鱼喂两次","黄鱼喂三次"),(" / 3'"," / 4'")],
      "reef-input":[("function event(e){","function event(e){if(e.type==='keydown'&&['ArrowLeft','ArrowRight'].includes(e.code))e={type:'down',x:e.code==='ArrowLeft'?240:720,y:270};")],
      "kite-rule":[("score=1;","score=3;"),("得 1 分","得 3 分")],
      "kite-difficulty":[("shift < -100","shift < -60"),("上滑超过100","上滑超过60"),("Math.abs(shift)/101","Math.abs(shift)/(shift<0?61:101)")],
      "kite-input":[("if(e.type==='down'){","if(e.type==='keydown'&&['ArrowUp','ArrowDown'].includes(e.code)){phase=e.code==='ArrowUp'?'won':'lost';score=phase==='won'?1:0;endTime=time;return;}if(e.type==='down'){")],
    }
    for old,new in edits[case]:
        if old not in source:
            raise ValueError(case+" stale control")
        source=source.replace(old,new)
    return source
