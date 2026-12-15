"""Public briefs and independent deterministic grading paths, fixed before generation."""
from dataclasses import dataclass

@dataclass(frozen=True)
class Case:
    name: str
    kind: str
    level: str
    brief: str
    desktop: list
    touch: list


CASES = []
INTRO = "原创中文横屏小游戏，960×540，60帧每秒，开局0分，首次输入直接操作。"
def add(name,kind,level,brief,win,loss,points,*,alt=None,bad=None,miss=0,extra=()):
    def grade(prefix,success,fail,retry):
        def check(label,phase,score):
            return ["check",prefix+label,{"phase":phase,"score":score}]
        path=[check("start","ready",0), *fail, check("loss","lost",miss),
              retry,check("reset","ready",0)]
        if not prefix:
            for i,(trace,won) in enumerate(extra):
                path += [*trace,check("edge"+str(i),"won" if won else "lost",points if won else miss),retry]
        return path+[*success,check("win","won",points)]
    CASES.append(Case(name,kind,level,INTRO+brief,
                      grade("",win,loss,["press","KeyR"]),
                      grade("touch_",alt or win,bad or loss,["click",465,250])))


def taps(*xs):
    return [["click",x,280] for x in xs]


def hold(n):
    return [["down",430,320],["wait",n],["up"],["wait",155]]


def keyhold(n):
    return [["hold","Space"],["wait",n],["release","Space"],["wait",155]]


def drag(start,end,n=18):
    return ["drag",*start,*end,n]


def keys(sequence):
    return [["press",{"L":"ArrowLeft","R":"ArrowRight","U":"ArrowUp","D":"ArrowDown"}[k]] for k in sequence]


def swipes(sequence):
    dirs={"L":(240,275),"R":(720,275),"U":(480,90),"D":(480,460)}
    return [["swipe",480,275,*dirs[k],12] for k in sequence]


add("tea","tap","easy","《山茶小铺》两杯茶中心(260,280)、(700,280)，仅右杯有花瓣。点右杯立即获胜得2分，点左杯立即失败0分。",
    taps(695),taps(265),2)
add("kiln","hold","easy","《陶窑》按住任意处蓄力烧制青瓷，松开立刻结算。蓄力30到60帧含边界成功得1分，否则失败0分。显示火候刻度。",
    hold(42),hold(12),1,extra=[(hold(30),True),(hold(61),False)])
add("nest","drag","easy","《归巢》从(160,280)拖小鸟到(800,280)的窝，松手时落点距窝中心不超过60像素立即获胜得2分，其余落点失败0分。",
    [drag((160,280),(775,280))],[drag((160,280),(600,280))],2)
add("ferry","keys","easy","《渡口》按右方向键或点屏幕右半边让船去右岸，立即获胜得1分。按左键或点左半边走错，立即失败0分。",
    keys("R"),keys("L"),1,alt=taps(820),bad=taps(130))
add("kite","swipe","easy","《放风筝》从任意处向上滑超过100像素，松手立即获胜得1分。下滑超过100像素松手立即失败0分。显示风向。",
    swipes("U"),swipes("D"),1)
add("bells","tap","medium","《钟楼》三口钟的中心从左到右是(200,280)、(480,280)、(760,280)，半径65。按中、右、左敲响，每次正确加1分，连续3次即通关。敲错立即失败并清零。",taps(476,749,195),taps(480,200),3)
add("dew","hold","medium","《晨露》按住屏幕任意处或空格蓄力，松开后水珠飞行60帧结算。蓄力第40帧至第55帧含首尾落在叶子上成功得3分，过早或过晚都失败0分。",keyhold(50),keyhold(30),3,alt=hold(53),bad=hold(80),extra=[(hold(39),False),(hold(55),True)])
add("post","drag","medium","《彩色信箱》依次拖动两枚信封，先从(140,160)拖至(780,360)，再从(140,380)拖至(780,160)。落点容差50像素。每次正确加2分，两次后立即获胜。放错立即失败，保留已得分。",
    [drag((140,160),(770,356)),drag((140,380),(790,166))],
    [drag((140,160),(780,360)),drag((140,380),(520,230))],4,miss=2)
add("stones","keys","medium","《溪上石》按方向键左、右、右三步到彼岸。点屏幕左半边等价左键，右半边等价右键。每步正确加1，第三步立刻获胜。走错立即失败，分数归零。",
    keys("LRR"),keys("LL"),3,alt=taps(110,733,770),bad=taps(811))
add("cloud","swipe","medium","《云朵信使》从任意位置依次右滑、上滑，每次松手按主方向判断，至少80像素。每步加2，完成两步立即获胜。错一步立刻失败并清零。",
    swipes("RU"),swipes("RD"),4)
add("reef","tap","medium","《珊瑚礁》点击左半边喂红鱼一次、右半边喂黄鱼两次，顺序不限。每次加1分，三次恰好就立即通关。任一鱼超量立刻失败，保留上一步分数。",
    taps(710,230,690),taps(210,260),3,alt=taps(230,660,780),bad=taps(260,150),miss=1)
add("lift","hold","hard","《升空》长按空格或屏幕任意处，热气球垂直升起。松开后惯性滑行90帧停住。蓄力56至64帧含边界停在云门内，成功得5分。过高过低都失败0分。显示目标区。",
    keyhold(61),keyhold(74),5,alt=hold(60),bad=hold(44),extra=[(hold(55),False),(hold(56),True),(hold(64),True),(hold(65),False)])
add("river","drag","hard","《运河》从(140,270)拖船到(820,270)，半径55内松手获胜得3分。河中礁石是中心(480,270)半径75的圆。拖动途中船中心碰到礁石即失败0分，松手未到目标也失败。可以折线绕行。",
    [["down",140,270],["move",360,110],["move",610,110],["move",820,270],["up"]],
    [drag((140,270),(820,270),24)],3)
add("grove","keys","hard","《竹林小径》在三行三列方格从左下角出发。用方向键或在任意处滑动80像素以上，松手走一格。碰中央格或越界立即失败0分。右上角是出口，到达获胜得4分。未到出口一直是0分。",
    keys("UURR"),keys("RU"),4,alt=swipes("RRUU"),bad=swipes("UR"))
add("loom","swipe","medium","《织霞》从任意处做水平滑动，以松手位移为准。第一次向左超过120像素，第二次向右超过120像素，第三次向左超过120像素。每步正确加1，三次立即获胜。方向错或距离不足就失败并保留此前得分。",
    swipes("LRL"),swipes("LL"),3,miss=1,bad=swipes("L")+[["swipe",400,260,450,260,10]])
add("lantern","tap","hard","《萤光锁》三盏灯位于(240,280)、(480,280)、(720,280)，初始全灭。点一盏会反转自己和相邻的灯。全亮立即获胜得3分。两次点击后仍未全亮则立即失败0分，之前保持0分。",taps(480),taps(240,720),3)
add("tide","hold","hard","《潮汐钟》按下任意处开始计时，松开判定，连续完成两次充能。第一段需按住20至35帧，第二段需按住55至70帧，均含边界。第一段成功加1分并等待下一次按下，第二段成功加1分立即获胜。任意一段出错立即失败并清零。",hold(28)+hold(61),hold(29)+hold(25),2)
add("orbit","drag","medium","《月球归位》从(480,280)拖月亮到(480,100)，到终点半径40内放下就立即获胜得4分。拖到其他位置放下失败0分。不能只检查方向。", [drag((480,280),(500,100))],[drag((480,280),(545,100))],4)
add("track","keys","hard","《雪原变道》三轨滑雪，从中轨出发。按空格或点屏幕中间三分之一区域起跑，之后左右键各移动一轨，或点屏幕左、右三分之一区域各移动一轨。起跑第60帧必须在左轨，第120帧必须在中轨，判定各加1分，全对获胜。错过任意判定立即失败，保留已得分。",[["press","Space"],["wait",20],*keys("L"),["wait",55],*keys("R"),["wait",55]],
    [["press","Space"],["wait",75]],2,alt=taps(480)+[["wait",20]]+taps(120)+[["wait",55]]+taps(800)+[["wait",55]],bad=taps(480)+[["wait",75]])
add("wind","swipe","hard","《风向标》按上、右、下、左顺序在任意位置滑动，每次松手按位移最大的轴判定，至少90像素。每次正确加2分，完成四次获胜。滑错立刻失败并保留已得分。",swipes("URDL"),swipes("URU"),8,miss=4)
