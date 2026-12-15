"""Opt-in, deterministic Responses substitute. Never selected by the default worker."""
import json
import os
import time
from unittest.mock import patch


def main():
    if os.getenv("PGDATABASE") != "playground_walkthrough" or any(
            os.getenv(k) for k in ("PLAYGROUND_MODEL_API_KEY", "PLAYGROUND_MODEL", "PLAYGROUND_MODEL_BASE_URL")):
        raise SystemExit("Use the isolated walkthrough stack with no provider credentials.")
    import worker
    from bench_diagnostics import FAULTS
    from gateway import LabError

    fault=FAULTS[0]
    _,broken=fault.script()
    title="星夜信使"
    brief="从左到右点亮五朵花，每朵加1分，通关得5分。"
    amendment="把第一朵花的亮色改成薄荷绿。"
    print("OFFLINE REHEARSAL · fixed planning, code and patch responses only",flush=True)
    print(brief,amendment,flush=True)

    class Replies:
        def __init__(self,*args):
            pass

        def interrupt(self):
            pass

        def ask(self,role,instructions,data):
            start=time.monotonic()
            self.reserve()
            record={"node":role,"ok":False}
            self.usage.append(record)
            try:
                request=data["brief"].splitlines()[0].strip()
                if request not in (brief,amendment):
                    raise LabError("walkthrough_prompt")
                if role=="plan":
                    design=dict(fault.design(),title=title,controls="从左到右依次点按五朵花，点错顺序就要重来。",
                                goal="跟着夜空中的星光，按顺序让五朵花绽放。")
                    response=json.dumps(design)
                elif role=="implement" and request==brief:
                    # This controlled error should be detected by the independent score assertion.
                    response=broken.replace("月光花匠",title)
                    if "createGame(sprite)" in instructions:
                        response=response.replace("function createGame()","function createGame(sprite)")
                        response=response.replace("    hud(c);","""    hud(c);
    c.drawImage(sprite,Math.min(next,5)*160-58,138+4*Math.sin(frame/22),116,70);""")
                elif role=="repair":
                    response=json.dumps({"edits":[{"before":fault.change,"after":fault.target}]})
                elif role=="edit" and request==amendment:
                    response=json.dumps({"edits":[{"before":"'#fff0c9','#ef9fbc','#a94780'",
                                                   "after":"'#adffdf','#64e7be','#21706b'"}]})
                else:
                    raise LabError("walkthrough_prompt")
                record["ok"]=True
                return response
            finally:
                record["ms"]=round(1000*(time.monotonic()-start))
                self.on_finish(record)

    with patch.object(worker,"Responses",Replies):
        worker.main()


if __name__=="__main__":
    main()
