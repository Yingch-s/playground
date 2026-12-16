"""Run with the Compose worker and network-disabled runner. No model credentials required."""
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock

from agents import OpenSpec, generate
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
        self.assertGreaterEqual(result["visual"]["texts"],8)
        self.assertEqual(result["visual"]["status"],"clear")

    def test_edit_fallback_runs_the_same_checks(self):
        win = [["drag",150,200,820,200,12]]
        loss = [["drag",150,200,410,200,12]]
        for source, expected in (
            (GESTURE.replace("#28b6b1","#8479e5"), "pass"),
            (GESTURE.replace("?5:0","?8:0"), "fixable"),
            (GESTURE.replace('let phase=', 'window.name;let phase='), "blocked"),
        ):
            with self.subTest(expected=expected):
                model = Mock(usage=[])
                model.ask.side_effect = ["{", "{}", source]
                edited = generate(model, "Change color", {}, GESTURE, editing=True)
                self.assertEqual(model.ask.call_args.args[0], "edit_source")
                result = self.run_case(edited, win, loss)
                self.assertEqual(result["verdict"], expected, result["issues"])

    def test_color_edit_checks_the_selected_version_and_repairs_invisible_patch(self):
        from run import graph

        base = OpenSpec(
            title="Gesture", goal="Reach the right", controls="Move",
            rules=["Right", "12 frames"], checks=["Win", "Lose"], art="Blue",
            win_score=5, loss_score=0, win_path=[["drag", 150, 200, 820, 200, 12]],
            loss_path=[["drag", 150, 200, 410, 200, 12]],
        ).model_dump()
        model = Mock(usage=[])
        model.ask.side_effect = [
            json.dumps({**base, "win_score": 6, "win_path": [["click", 100, 100]]}),
            json.dumps({"edits": [{"before": "let phase=", "after": 'const unused="#f2bd82";let phase='}]}),
            json.dumps({"edits": [{"before": "#28b6b1", "after": "#f2bd82"}]}),
        ]
        with tempfile.TemporaryDirectory() as folder:
            job = graph(model, "custom", "将背景颜色从 #28b6b1 改为 #f2bd82，通关得5分。",
                        Path(folder), lambda event: None, base={"source": GESTURE, "design": base})
            result = job.invoke({"attempt": 0})
            initial = json.loads((Path(folder) / "0" / "checks.json").read_text())
        self.assertEqual(initial["verdict"], "fixable")
        self.assertFalse(initial["palette"]["visible"])
        self.assertEqual([call.args[0] for call in model.ask.call_args_list], ["plan", "edit", "repair"])
        self.assertEqual(result["status"], "verified")
        self.assertEqual(result["spec"]["win_score"], 5)
        self.assertEqual(result["spec"]["win_path"], base["win_path"])
        self.assertGreaterEqual(result["report"]["palette"]["toward_color"], 12)

    def test_logical_pixels_and_same_frame_delivery(self):
        # Each event has to reach the *game* at its precise integer position.
        path=[["click",n,200-n] for n in (79,80,81,119,120,121)]
        design=OpenSpec(title="Input",goal="Read points",controls="Tap",rules=["Points","No frame"],
            checks=["Win","Lose"],art="Blue",win_score=5,loss_score=0,win_path=path,
            loss_path=[["click",78,122]]).model_dump()
        source=GESTURE[:GESTURE.index("  function event")]+"""
  const points=[79,80,81,119,120,121];let index=0;
  function event(e){
    if(e.type!=="down")return;
    if(ticks!==0 || e.x!==points[index++] || e.x+e.y!==200){phase="lost";return;}
    phase=index===points.length?"won":"playing"; score=phase==="won"?5:0;
  }
"""+GESTURE[GESTURE.index("  function draw"):]
        with tempfile.TemporaryDirectory() as folder:
            result=validate("custom",Path(folder),source,design)
            self.assertEqual(result["verdict"],"pass",result["issues"])
            self.assertFalse(result["driverErrors"])

    def test_js_comments_are_not_api_calls(self):
        note="// A round workshop window looks out on the distant hills.\n/* document */\n"
        win=[["drag",150,200,820,200,12]]
        loss=[["drag",150,200,410,200,12]]
        result=self.run_case(note+GESTURE,win,loss)
        self.assertEqual(result["verdict"],"pass",result["issues"])
        for extra in ("window.name;", "const t='//'; document.title;", "/* unterminated"):
            self.assertEqual(self.run_case(note+GESTURE+extra,win,loss)["verdict"],"blocked")

    def test_wrong_score_is_repairable(self):
        report=self.run_case(GESTURE.replace("?5:0","?6:0"),[["drag",100,210,800,210,12]],
                             [["down",100,210],["wait",12],["up"]])
        self.assertEqual(report["verdict"],"fixable")
        for label in ("win","touch"):
            self.assertIn(label+" score expected 5 observed 6",report["issues"])
