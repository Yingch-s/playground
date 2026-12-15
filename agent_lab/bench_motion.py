"""Measure displacement after browser coordinate conversion. Does not alter candidate code."""
import argparse
from copy import deepcopy

from benchmark import trial_folder
from run import read,save
from verify import bundle,sandbox,validate

RULER="""function createGame(){
  let x=0,y=0,dx=0,dy=0,phase='ready';
  return {draw(c){c.fillRect(0,0,960,540)},step(){},
    event(e){if(e.type==='down'){x=e.x;y=e.y}
             if(e.type==='up'){dx=e.x-x;dy=e.y-y;phase='won'}},
    state(){return {score:dx,power:dy,phase}}};
}"""


def run(root):
    folder=root/"cloud"/"graph"
    result=folder/"motion"
    result.mkdir(exist_ok=True)
    measurement={}
    for distance in (80,81):
        path=[["swipe",120,360,120+distance,360,12],["check","horizontal",{}],
              ["press","KeyR"],["swipe",780,300,780,300-distance,12],["check","vertical",{}]]
        report=sandbox({"files":bundle(RULER),"desktop":path,"touch":path})
        if len(report["observations"])!=4 or report["issues"]:
            raise RuntimeError("Unable to measure simulated input")
        row={}
        for k,items in enumerate(("desktop","touch")):
            observations=report["observations"][2*k:2*k+2]
            row[items]=[observations[0]["score"],-observations[1]["power"]]
        measurement[str(distance)]=row
    spec=read(folder/"spec.json")
    candidate=(folder/"0/game.js").read_bytes().decode()
    # Only repeat this diagnostic for the exact 80 px test plan that motivated it.
    if (spec["win_path"]==[["swipe",120,360,200,360,12],["swipe",780,300,780,220,12]]
        and spec["loss_path"]==[["swipe",120,360,200,360,12],["swipe",780,300,780,221,12]]
        and not spec.get("touch_win_path") and not spec.get("touch_loss_path")):
        variant=deepcopy(spec)
        variant["win_path"][0][3]+=1
        variant["loss_path"][0][3]+=1
        variant["win_path"][1][4]-=1
        measurement["baseline"]=read(folder/"0/checks.json")["verdict"]
        measurement["plus_one"]=validate("custom",result,candidate,variant)["verdict"]
    # Confirm other threshold effects on the same candidate, without changing the published score.
    for name,x,y,delta in (("grove",160,360,80),("loom",380,270,120)):
        other=root/name/"graph"
        if not (other/"0/checks.json").exists():
            continue
        plan=read(other/"spec.json")
        seq=[["swipe",x,y,x+(delta if name=="loom" else 0),y-(delta if name=="grove" else 0),12],
             ["check","distance",{}]]
        probe=sandbox({"files":bundle(RULER),"desktop":seq,"touch":seq})
        if probe["issues"] or len(probe["observations"])!=2:
            raise RuntimeError("Missing coordinate observations")
        values=[-obs["power"] if name=="grove" else obs["score"] for obs in probe["observations"]]
        test=deepcopy(plan)
        if name=="grove":
            right=["swipe",160,360,240,360,12]
            up=["swipe",160,360,160,280,12]
            if (plan.get("touch_loss_path")!=[right,up]
                or plan.get("touch_win_path")!=[up,up,right,right]):
                continue
            for key in ("touch_win_path","touch_loss_path"):
                for action in test[key]:
                    if action[3]==240:
                        action[3]+=1
                    else:
                        action[4]-=1
        else:
            if plan["loss_path"]!=[["swipe",580,270,380,270,12],["swipe",380,270,500,270,12]]:
                continue
            test["loss_path"][1][3]-=1
        variant_dir=result/name
        variant_dir.mkdir(exist_ok=True)
        original=(other/"0/game.js").read_bytes().decode()
        measurement[name]={"desktop":values[0],"touch":values[1],
            "baseline":read(other/"0/checks.json")["verdict"],
            "offset":validate("custom",variant_dir,original,test)["verdict"]}
    save(result/"motion.json",measurement)
    print(measurement)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("name")
    run(trial_folder(parser.parse_args().name))
