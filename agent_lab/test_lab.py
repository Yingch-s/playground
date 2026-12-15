"""Offline regression tests. No Docker, API requests or credentials required."""
import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from agents import OpenSpec, apply_edits
from cases import BRIEFS, probes
from gateway import LabError, Responses, decode, transport, credentials
from run import graph
from verify import validate


class Checks(unittest.TestCase):
    def test_gateway_mode_without_calling_provider(self):
        from os import environ
        demo="http://demo.example.com/v1"
        with patch.dict(environ,{"PLAYGROUND_MODEL_BASE_URL":demo,"PLAYGROUND_MODEL":"stub",
                        "PLAYGROUND_MODEL_API_KEY":"fixture","PLAYGROUND_REQUIRE_HTTPS":"0",
                        "PLAYGROUND_ALLOW_HTTP_FOR":""}):
            self.assertEqual(transport(),"blocked")
            environ["PLAYGROUND_ALLOW_HTTP_FOR"]=demo
            self.assertEqual(transport(),"demo_http")
            environ["PLAYGROUND_REQUIRE_HTTPS"]="1"
            with self.assertRaisesRegex(LabError,"plaintext_requires_explicit_endpoint"):
                credentials(demo)
            self.assertEqual(transport(),"blocked")
            environ["PLAYGROUND_MODEL_BASE_URL"]="https://demo.example.com/v1"
            self.assertEqual(transport(),"https")
            environ["PLAYGROUND_MODEL_API_KEY"]=""
            self.assertEqual(transport(),"unconfigured")

    def test_transport(self):
        result = {"status":"completed","output":[{"type":"message","content":[
            {"type":"output_text","text":"done"}]}],"usage":{"input_tokens":8}}
        event = {"type":"response.completed","response":result}
        raw = ("data: "+json.dumps(event)+"\r\n\r\ndata: [DONE]\r\n\r\n").encode()
        self.assertEqual(decode(raw,"text/event-stream")[:2], ("done",{"input_tokens":8}))
        self.assertEqual(decode(json.dumps(result).encode(),"application/json")[0],"done")
        with self.assertRaises(LabError):
            decode(b"data: [DONE]\n\n","text/event-stream")

    def test_cancel_during_response(self):
        import threading
        from http.server import BaseHTTPRequestHandler, HTTPServer
        from urllib.parse import urlsplit

        started,finish=threading.Event(),threading.Event()
        class Waiting(BaseHTTPRequestHandler):
            def do_POST(self):
                self.rfile.read(int(self.headers["Content-Length"]))
                started.set()
                finish.wait(8)

        with HTTPServer(("127.0.0.1",0),Waiting) as server:
            url=urlsplit(f"http://127.0.0.1:{server.server_port}/v1")
            with patch("gateway.credentials",return_value=(url,"test","no-credential")):
                client=Responses(None)
            errors=[]
            def request():
                try:
                    client.ask("plan","",{})
                except LabError as exc:
                    errors.append(str(exc))
            reader=threading.Thread(target=request)
            listener=threading.Thread(target=server.handle_request,daemon=True)
            listener.start()
            reader.start()
            try:
                self.assertTrue(started.wait(4))
                client.interrupt()
                reader.join(2)
                self.assertFalse(reader.is_alive())
                self.assertEqual(len(errors),1)
                with self.assertRaisesRegex(LabError,"lease_lost"):
                    client.ask("plan","",{})
                self.assertEqual(len(client.usage),1)
            finally:
                finish.set()
                listener.join(2)
                reader.join(2)

    @patch("gateway.time.sleep")
    def test_transient_and_permanent_failures(self,sleep):
        with patch("gateway.credentials",return_value=(None,"test","no-credential")):
            client=Responses(None)
        with patch.object(client,"_request",side_effect=[LabError("model_http_503"),"done"]) as call:
            self.assertEqual(client.ask("plan","",{}),"done")
            self.assertEqual(call.call_count,2)
            sleep.assert_called_once_with(2)
        for code,expected in (("model_http_401",1),("model_http_429",1),("model_http_502",2)):
            with patch.object(client,"_request",side_effect=LabError(code)) as call:
                with self.assertRaises(LabError):
                    client.ask("plan","",{})
                self.assertEqual(call.call_count,expected)
        client.usage=[{}]*6
        with self.assertRaisesRegex(LabError,"model_request_budget"):
            client.ask("plan","",{})

    def test_patch_scope(self):
        raw = json.dumps({"edits":[{"before":"x","after":"y"}]})
        self.assertEqual(apply_edits("ax",raw),"ay")
        for src in ("none","xx"):
            with self.assertRaises(LabError):
                apply_edits(src,raw)

    def test_plan_actions(self):
        self.assertEqual(OpenSpec.actions([["click",1,2]]),[["click",1,2]])
        for actions in ([["eval","js"]],[["wait",2]],[["click",960,500]],
                        [["click",1,2],["wait",1000],["wait",1000]]):
            with self.assertRaises(ValueError):
                OpenSpec.actions(actions)
        d,t = probes("custom",{"win_path":[["click",1,5]],"loss_path":[["click",1,7]],"win_score":5,"loss_score":0})
        self.assertEqual(d[-1][-1],{"phase":"won","score":5})
        self.assertEqual(t[-1][-1],{"phase":"won","score":5})

    def test_api_guard(self):
        with patch("verify.sandbox") as runner:
            for word in ["fetch","window","import","postMessage","document","__labClock"]:
                report=validate("garden",None,"function createGame(){"+word+"()}")
                self.assertEqual(report["verdict"],"blocked")
            runner.assert_not_called()

    def exercise(self, verdict, stale=False):
        class Client:
            usage = []
        events=[]
        with tempfile.TemporaryDirectory() as tmp:
            def result(case,path,source,spec):
                digest=hashlib.sha256(source.encode()).hexdigest()
                return {"issues":["mismatch"],"verdict":verdict,"source_hash":"bad" if stale else digest}
            with patch("run.plan", return_value={}), patch("run.generate",side_effect=["one","two","three"]), \
                    patch("verify.validate",side_effect=result):
                g=graph(Client(),"garden",BRIEFS["garden"],Path(tmp),events.append)
                final=g.invoke({"attempt":0})
        return final,[e["step"] for e in events]

    def test_repair_budget(self):
        final,steps=self.exercise("fixable")
        self.assertEqual((final["status"],steps.count("verify"),steps.count("repair")),("failed",3,2))

    def test_no_repair_on_block_or_stale(self):
        for status,stale in (("blocked",False),("pass",True)):
            final,steps=self.exercise(status,stale)
            self.assertEqual(final["status"],"failed")
            self.assertNotIn("repair",steps)

    def test_accept(self):
        self.assertEqual(self.exercise("pass")[0]["status"],"verified")


if __name__=="__main__":
    unittest.main()
