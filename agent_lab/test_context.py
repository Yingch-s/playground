"""Local compression, tool protocol and edit regression tests. Never use a live provider."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from PIL import Image

from agent_tools import ToolBox
from context_window import SourceIndex, Budget, BudgetExceeded, wire
from edit_policy import color_only, compare_palette, constrain, remember, requested_rgb, same_code
from gateway import LabError, Responses, Turn, decode_turn, response_error, MAX_MODEL_CALLS


def design(score=5):
    return dict(title="花园", goal="点亮五朵花", controls="依次点按", art="夜空",
                checks=["按序通关", "失败重置"], rules=["获胜规则", "每次加一分"],
                win_score=score, loss_score=0, charge_frames=None,
                win_path=[["click", 100, 100]], loss_path=[["click", 200, 200]])


def content(payload):
    return json.loads(payload["input"][0]["content"][0]["text"])


def tool(name="read_source", query='{"block":0}', call_id="A"):
    return Turn("", {}, None, [{"type": "function_call", "call_id": call_id,
                               "name": name, "arguments": query}])


FINAL = Turn("done", {}, "fixture", [])


class Compression(unittest.TestCase):
    def test_pinned_fields_and_exact_sections(self):
        source = "const hidden = '晴';\n" + "x".join(["花"*230 for _ in range(95)]) + "\nfunction draw(c){c.fillStyle='#336699'}"
        index = SourceIndex(source)
        self.assertEqual("".join(index.parts), source)
        data = {"brief":"把颜色改成 #776655", "source":source,
                "plan":design(), "observations":["wrong"]*4}
        budget = Budget(16384, "repair")
        body, stats = budget.fit("model", "repair", "guide", data, index, [], [])
        self.assertLessEqual(len(body)+budget.output+budget.overhead, 16384)
        self.assertEqual(stats["mode"], "blocks")
        self.assertLess(stats["after"], stats["before"])
        result = content(json.loads(body))
        self.assertNotIn("source", result)
        self.assertEqual(result["brief"], data["brief"])
        self.assertEqual(result["plan"]["win_score"], 5)
        self.assertEqual(result["plan"]["rules"], data["plan"]["rules"])
        self.assertEqual(result["observations"], ["wrong"])
        self.assertEqual(len(data["observations"]), 4)
        self.assertIn("#336699", result["source_blocks"][-1]["text"])
        for section in result["source_blocks"]:
            self.assertTrue(source.startswith(section["text"], section["start"]))

    def test_exact_literal_beats_many_generic_color_hits(self):
        source = ("palette.gradient.fillStyle='#664422';\n" * 1200
                  + "function title(c) { c.fillText('潮汐花园', 30, 30); }")
        index = SourceIndex(source)
        data = {"brief": "修改「潮汐花园」的字体颜色为蓝色", "source": source}
        body, _ = Budget(16384, "edit").fit("m", "edit", "guide", data, index, [], [])
        self.assertIn("潮汐花园", "".join(x["text"] for x in content(json.loads(body))["source_blocks"]))

    def test_small_window_keeps_the_best_match_ahead_of_a_short_tail(self):
        source = "X" * 960 * 30 + "const targetSymbol='蓝花';".ljust(960, "y") + "// end"
        index = SourceIndex(source)
        data = {"brief": "修改 targetSymbol", "source": source, "plan": design()}
        budget = Budget(16384, "edit")
        declarations = ToolBox("edit", data).declarations()
        # Leave just enough space for the best match to use part of the soft tool reserve.
        guide = "g" * 4300
        raw, stats = budget.fit("m", "edit", guide, data, index, declarations, [])
        view = content(json.loads(raw))
        self.assertEqual(stats["mode"], "blocks")
        self.assertIn(index.block(30), view["source_blocks"])
        self.assertLessEqual(len(raw), budget.limit)
        self.assertGreater(len(raw), budget.limit - budget.limit // 4)
        with self.assertRaises(BudgetExceeded):
            budget.fit("m", "edit", guide, data, index, declarations, [], retry_limit=len(raw)-1)

    def test_summary_and_reserved_capacity_for_every_role(self):
        for role in ("plan", "implement", "repair", "edit", "edit_source"):
            with self.subTest(role=role):
                field = "existing_design" if role == "plan" else "plan"
                data = {"brief":"按住 38 帧", field:{**design(),"checks":["不改变"*3000]}}
                budget = Budget(16384, role)
                raw, stats = budget.fit("m", role, "safe", data, None, [], [])
                payload = json.loads(raw)
                self.assertLessEqual(len(raw)+payload["max_output_tokens"]+budget.overhead, 16384)
                self.assertEqual(stats["mode"], "summary")
                self.assertEqual(content(payload)[field]["controls"], "依次点按")
                self.assertEqual(content(payload)["brief"], data["brief"])
                self.assertIn("checks", data[field])

    def test_never_cut_a_required_field_or_send_partial_replacement(self):
        budget = Budget(16384, "edit_source")
        body = {"brief":"keep", "source":"a"*40000}
        with self.assertRaises(BudgetExceeded):
            budget.fit("m", "edit_source", "guide", body, SourceIndex(body["source"]), [], [])
        with self.assertRaises(BudgetExceeded):
            budget.fit("m", "plan", "guide", {"brief":"长"*30000}, None, [], [])

    def test_memory_is_bounded_and_branch_local(self):
        original = remember(None,"start","v0",design())
        branch = remember(original,"仅这个分支","fork",design())
        latest = original
        for n in range(1,101):
            latest = remember(latest,"改成蓝色"+str(n),"v"+str(n),design())
        self.assertEqual(latest["turns"],101)
        self.assertEqual(latest["older"],{"create":1,"palette":96})
        self.assertEqual(len(latest["recent"]),4)
        self.assertNotIn("fork",wire(latest))
        self.assertEqual(len(original["recent"]),1)
        self.assertEqual(branch["recent"][-1]["version"],"fork")
        self.assertEqual(latest["recent"][-1]["version"],"v100")

    def test_old_decisions_are_retrievable_without_replaying_the_log(self):
        history = remember(None, "点击让花朵依次发光", "v0", design())
        history = remember(history, "通关得7分", "v1", design(7))
        for n in range(2, 102):
            history = remember(history, "花朵改成蓝色" + "点" * 400, f"v{n}", design(7))
        self.assertEqual(history["milestones"]["score"], {"version": "v1", "request": "通关得7分"})
        self.assertEqual(history["milestones"]["palette"]["version"], "v97")
        self.assertLess(len(wire(history).encode()), 4700)
        lookup = ToolBox("edit", {"source": "abc", "history": history})
        recalled = json.loads(lookup.run("read_history", "{}"))
        self.assertEqual(recalled["milestones"]["create"]["version"], "v0")
        self.assertEqual(recalled["recent"][-1]["version"], "v101")
        self.assertTrue(all(len(entry["request"]) <= 73 for entry in recalled["milestones"].values()))

    def test_tool_scope_does_not_cross_sources(self):
        for data in ({"source":"abc"}, {"source":"xyz"}):
            lookup = ToolBox("edit",data)
            self.assertEqual(json.loads(lookup.run("read_source",'{"block":0}'))["text"],data["source"])
            for name, args in [("read_source",'{"block":true}'),("read_source",'{"block":-1}'),
                               ("read_source",'{"block":0,"version":"other"}'),("publish","{}"),
                               ("read_source","{}"),("find_source",'{"literal":""}')]:
                self.assertIn("invalid_tool_request",lookup.run(name,args))
            self.assertIn("already_read",lookup.run("read_source",'{"block":0}'))
        self.assertFalse(ToolBox("plan",{"source":"not_for_planner"}).names)
        index=SourceIndex("a"*959+"onTarget"+"b"*500)
        self.assertEqual(index.find("onTarget")["matches"][0]["at"],959)


class Protocol(unittest.TestCase):
    def setUp(self):
        with patch("gateway.credentials",return_value=(None,"fixture","private")):
            self.client=Responses(None)
        self.client.window=32768
        self.client.tools_enabled=True
        self.sent=[]
        self.events=[]
        self.client.on_trace=lambda name,metrics:self.events.append((name,metrics))
        self.data={"brief":"换颜色","source":"function createGame(){ return 'private-example'; }","plan":design()}

    def script(self,*replies):
        seq=iter(replies)
        def request(role,body):
            self.sent.append(json.loads(body))
            self.client.usage.append({"node":role})
            result=next(seq)
            if isinstance(result,Exception):
                raise result
            return result
        self.client._request=request

    def test_native_tools_and_opaque_reasoning(self):
        item = {"type":"reasoning","encrypted_content":"opaque","summary":[]}
        turn = tool()
        turn.items.insert(0,item)
        self.script(turn,tool("find_source",'{"literal":"return"}',"B"),FINAL)
        self.assertEqual(self.client.ask("edit","guide",self.data),"done")
        self.assertEqual(len(self.sent),3)
        self.assertEqual(self.sent[1]["input"][1],item)
        last=self.sent[-1]
        self.assertNotIn("tools",last)
        answers=[
            i for i in last["input"] if i.get("type")=="function_call_output"]
        self.assertEqual([a["call_id"] for a in answers],["A","B"])
        self.assertEqual(json.loads(answers[0]["output"])["text"],self.data["source"])
        self.assertNotIn("private-example",wire(self.events))
        self.assertNotIn("opaque",wire(self.events))

    def test_untrusted_tool_and_extra_iteration(self):
        self.script(tool("arbitrary","{}"),tool())
        with self.assertRaisesRegex(LabError,"model_unexpected_tool"):
            self.client.ask("edit","guide",self.data)
        self.assertIn("invalid_tool_request",self.sent[-1]["input"][-1]["output"])
        self.assertNotIn("arbitrary",wire(self.events))
        self.assertEqual(self.events[1][1]["name"],"unknown")

    def test_compact_transactions_as_pairs(self):
        turn=tool()
        turn.items.insert(0,{"type":"reasoning","encrypted_content":"opaque"*8000})
        self.script(turn,FINAL)
        self.client.ask("edit","guide",self.data)
        self.assertEqual(len(self.sent[1]["input"]),1)
        self.assertEqual(content(self.sent[1])["retrieved_evidence"][0]["name"],"read_source")
        self.assertNotIn("opaque",wire(self.sent[1]))

    def test_folded_read_keeps_the_exact_requested_block(self):
        source = "function draw(c){c.fillStyle='#abccba'}\n" * 1600 + "const finalMarker=123;"
        index = SourceIndex(source)
        last = len(index.parts) - 1
        turn = tool(query=wire({"block": last}))
        turn.items.insert(0, {"type": "reasoning", "encrypted_content": "large"*8000})
        self.script(turn, FINAL)
        self.client.ask("edit", "guide", {**self.data, "source": source})
        folded = content(self.sent[1])
        self.assertEqual(folded["source_blocks"][-1], index.block(last))
        self.assertEqual(wire(folded).count("finalMarker"), 1)
        self.assertEqual(folded["retrieved_evidence"][0]["block"], last)

    def test_unsupported_gateway_retries_without_tools_once(self):
        self.script(LabError("model_tools_unsupported"),FINAL)
        self.client.ask("edit","guide",self.data)
        self.assertIn("tools",self.sent[0])
        self.assertNotIn("tools",self.sent[1])
        self.assertFalse(self.client.tools_enabled)
        self.assertEqual(response_error("tools not supported",400),"model_tools_unsupported")
        self.assertEqual(response_error("",401),"model_http_401")

    def test_overflow_retry_is_smaller_and_bounded(self):
        data={**self.data,"source":"function draw(c){c.fillStyle='#abccba'}\n"*1800}
        self.script(LabError("model_context_limit"),LabError("model_context_limit"))
        with self.assertRaisesRegex(LabError,"model_context_limit"):
            self.client.ask("repair","guide",data)
        self.assertEqual(len(self.sent),2)
        self.assertLess(len(wire(self.sent[1]).encode()),len(wire(self.sent[0]).encode()))
        self.assertEqual(content(self.sent[0])["brief"],content(self.sent[1])["brief"])
        self.assertEqual(content(self.sent[1])["plan"]["win_score"],5)
        self.assertEqual(response_error("",413),"model_context_limit")
        self.assertEqual(response_error({"error":{"code":"context_length_exceeded"}},400),"model_context_limit")

    def test_all_attempts_share_one_request_cap(self):
        self.script(tool(),FINAL)
        self.client.usage=[{}]*(MAX_MODEL_CALLS-1)
        with self.assertRaisesRegex(LabError,"model_unexpected_tool"):
            self.client.ask("edit","guide",self.data)
        self.assertNotIn("tools",self.sent[0])
        self.assertEqual(len(self.sent),1)
        with self.assertRaisesRegex(LabError,"model_request_budget"):
            self.client.ask("plan","guide",{})
        self.assertEqual(len(self.sent),1)

    def test_preflight_denial_does_not_call_provider(self):
        self.script(FINAL)
        with self.assertRaisesRegex(LabError,"model_context_limit"):
            self.client.ask("plan","guide",{"brief":"花"*20000})
        self.assertFalse(self.sent)

    def test_sse_tool_and_incomplete_output(self):
        item=tool().items[0]
        event={"type":"response.completed","response":{"status":"completed","output":[item]}}
        self.assertEqual(decode_turn(("data: "+wire(event)+"\n\n").encode(),"text/event-stream").items,[item])
        for status,reason,code in [("incomplete","max_output_tokens","model_output_limit"),
                                   ("failed","context_length_exceeded","model_context_limit")]:
            body={"output":[{"type":"message","content":[{"type":"output_text","text":"stop"*6000}]}],
                  "status":status,"incomplete_details":{"reason":reason}}
            with self.assertRaisesRegex(LabError,code):
                decode_turn(wire(body).encode(),"application/json")


class EditProtection(unittest.TestCase):
    def test_old_score_and_paths_survive_erroneous_plan(self):
        original=design()
        plan={**design(6),"rules":["wrong"],"win_path":[["click",10,40]],"loss_score":3}
        locked=constrain(plan,"把第一朵花的亮色改为薄荷绿。",{"design":original})
        for key in ("win_score","win_path","loss_score","rules"):
            self.assertEqual(locked[key],original[key])
        self.assertEqual(plan["win_score"],6)
        updated=constrain(plan,"获胜得分改为 7 分",{"design":original})
        self.assertEqual(updated["win_score"],7)

    def test_repeated_scores_and_destination_colors(self):
        self.assertTrue(color_only("背景颜色换成粉色，通关仍为 5 分", 5))
        self.assertFalse(color_only("背景换成粉色，胜利改为 8 分", 5))
        self.assertFalse(color_only("背景换成粉色，降低难度", 5))
        self.assertTrue(color_only("改为蓝色，分数不变", 5))
        self.assertEqual(requested_rgb("颜色从 #ffcc55 改为 #334455")[0], (51, 68, 85))
        self.assertEqual(requested_rgb("换成天蓝色")[0], (115, 191, 245))
        self.assertIsNone(requested_rgb("换成 #334455 和 #abcdef")[0])

    def test_formatting_only_and_string_spaces(self):
        self.assertTrue(same_code("function a(){ }","function a()  {}"))
        self.assertFalse(same_code("return 'hi there'","return 'hithere'"))

    def test_color_requires_pixels_in_the_requested_direction(self):
        with tempfile.TemporaryDirectory() as d:
            ref=Path(d)/"before"
            now=Path(d)/"after"
            ref.mkdir()
            now.mkdir()
            Image.new("RGB",(30,30),"#ef9fbc").save(ref/"win.png")
            for color,expected in [("#ef9fbc",False),("#aa1567",False),("#64e7be",True)]:
                Image.new("RGB",(30,30),color).save(now/"win.png")
                self.assertEqual(compare_palette(ref,now,"花瓣改为薄荷绿")["visible"],expected)
