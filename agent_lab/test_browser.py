"""Run with the Compose worker and network-disabled runner. No model credentials required."""
import os
from pathlib import Path
import tempfile
import unittest

from agents import OpenSpec
from rules import freeze
from verify import validate

# One intentionally small fixture. A release only works after actual movement, or a paired key hold.
GESTURE = """
function createGame(){
  let phase="ready",score=0,x=0,ticks=0;
  function event(e){
    if(e.type==="down"||e.type==="keydown"){phase="playing";x=e.x||0;}
    if(phase!=="playing")return;
    if(e.type==="move")x=e.x;
    if(e.type==="keydown"&&e.code==="ArrowRight")x=810;
    if(e.type==="up"||e.type==="keyup"){
      phase=x>=650&&ticks===12?"won":"lost";score=phase==="won"?5:0;
    }
  }
  function draw(c){
    let g=c.createLinearGradient(0,0,960,540);
    g.addColorStop(0,"#28b6b1");g.addColorStop(1,"#193c76");
    c.fillStyle=g;c.fillRect(0,0,960,540);
    c.fillStyle="#fff";c.font="bold 36px sans-serif";c.fillText(phase+" "+score,100,100);
    c.fillRect(x,200,70,100);
  }
  return {event,draw,step(){if(phase==="playing")ticks++},state(){return {phase,score}}};
}
"""


@unittest.skipUnless(os.getenv("PLAYGROUND_EXCHANGE"),"requires isolated Compose runner")
class BrowserChecks(unittest.TestCase):
    def run_case(self,source,win,loss):
        design=OpenSpec(
            title="Gesture",goal="Reach the right",controls="Move",rules=["Right","12 frames"],
            checks=["Win","Lose"],art="Blue",win_score=6,loss_score=0,win_path=win,loss_path=loss,
            touch_win_path=[["swipe",150,200,820,200,12]],
            touch_loss_path=[["drag",150,200,410,200,12]]).model_dump()
        with tempfile.TemporaryDirectory() as folder:
            return validate("custom",Path(folder),source,freeze(design,"成功得5分"))

    def test_gestures(self):
        result=self.run_case(GESTURE,[["hold","ArrowRight"],["wait",12],["release","ArrowRight"]],
                             [["down",120,220],["move",430,220],["wait",12],["up"]])
        self.assertEqual(result["verdict"],"pass",result["issues"])

    def test_wrong_score_is_repairable(self):
        report=self.run_case(GESTURE.replace("?5:0","?6:0"),[["drag",100,210,800,210,12]],
                             [["down",100,210],["wait",12],["up"]])
        self.assertEqual(report["verdict"],"fixable")
        for label in ("win","touch"):
            self.assertIn(label+" score expected 5 observed 6",report["issues"])
