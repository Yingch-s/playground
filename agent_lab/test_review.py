"""Local regression checks for the two independent decisions made during verification."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from PIL import Image
from gateway import LabError
from run import graph
from visual import inspect_frame, review


class ReviewTests(TestCase):
    def test_layout_and_contrast(self):
        image=Image.new("RGB",(640,360),"navy")
        a=[-12,100,140,140,16,5]
        b=[25,107,184,138,28,6]
        stats=inspect_frame(image,[a,a,b,[None],["bad"]*6])
        self.assertEqual(stats["texts"],2)
        result=review({"touch":stats,"win":stats})
        self.assertEqual(result["status"],"review")
        self.assertCountEqual([f["kind"] for f in result["findings"]],["clipped","overlap","small","contrast"])
        self.assertEqual(result["findings"][0]["bounds"],a[:4])

    def test_no_text_is_not_a_pass(self):
        image=Image.new("RGB",(960,540),"white")
        self.assertEqual(review({"start":inspect_frame(image,[])})["status"],"unmeasured")

    def test_lost_browser_never_requests_a_patch(self):
        for error in ("isolated_runner_failed","browser_timeout","runner_response_limit",None):
            client=Mock(usage=[])
            with self.subTest(error=error), TemporaryDirectory() as root, patch("verify.sandbox") as sandbox:
                if error:
                    sandbox.side_effect=LabError(error)
                else:
                    def mismatch(request):
                        from verify import sha
                        return {"source_hash":sha(request["files"]["game.js"].encode()),"shots":{},
                                "issues":["wrong score"],"resources":[],"ready":0,
                                "driverErrors":["touch pointer delivery mismatch"]}
                    sandbox.side_effect=mismatch
                result=graph(client,"custom","score",Path(root),lambda _:None,entry="package").invoke({
                    "source":"function createGame(){}","attempt":0,"spec":{"win_score":1,"loss_score":0,
                    "win_path":[["click",100,100]],"loss_path":[["click",200,100]]}})
                self.assertEqual(result["status"],"failed")
                self.assertEqual(result["report"]["category"],"environment")
                client.ask.assert_not_called()
