"""PostgreSQL-backed generation worker. Generated code runs only inside runner."""
import difflib
import io
import json
import os
import signal
import time
import threading
from uuid import uuid4
from pathlib import Path

from psycopg.types.json import Jsonb

from gateway import DATA, LabError, Responses, transport
from jobs import OWNER, change, claim, event, finish_call, fingerprint, folder_for, heartbeat, reserve, restore, snapshot
from run import graph, read
from rules import score_in_brief
from edit_policy import remember
from policy import flagged
from services import BUCKET, EDIT_ERRORS, connect, digest, read_object, store
from verify import bundle, package_digest, raw_file

MIME = {".txt": "text/plain", ".js":"application/javascript", ".html":"text/html",
        ".json":"application/json", ".png":"image/png"}
NOTES = {"edit":"已应用局部修改","review":"已确定验收规则","planner":"策划已完成", "implement":"已生成游戏逻辑和场景绘制代码", "package":"已组装引擎与游戏文件",
         "verify":"浏览器检查结束", "repair":"已根据错误证据修复游戏代码", "accept":"通过试玩验证",
         "fail":"未通过验证", "upload":"文件已写入并回读校验"}


def stage(job, result, folder, sprite):
    spec, report = result["spec"], result["report"]
    files = bundle(result["source"], sprite)
    if report["verdict"]!="pass" or package_digest(files)!=report["bundle_hash"]:
        raise LabError("validation_mismatch")
    data = {k:raw_file(k,v) for k,v in files.items()}
    cover = (folder / str(result["attempt"]) / "live.png").read_bytes()
    if digest(cover) != report["frames"]["live"]["sha256"]:
        raise LabError("cover_mismatch")
    data["cover.png"] = cover
    # Offer extra frames only when their bytes match this run's browser evidence.
    for frame in ("start","win"):
        path=folder/str(result["attempt"])/(frame+".png")
        expected=report["frames"].get(frame,{}).get("sha256")
        if not expected or not path.is_file() or expected==digest(cover):
            continue
        alternative=path.read_bytes()
        if digest(alternative)!=expected:
            raise LabError("cover_mismatch")
        if len(data)<23 and sum(map(len,data.values()))+len(alternative)<8*1024*1024-16384:
            data["cover-"+frame+".png"]=alternative
    def describe(name, body):
        return {"type":MIME[Path(name).suffix],"size":len(body),"sha256":digest(body)}
    specs = {n:describe(n,b) for n,b in data.items()}
    if flagged(spec["title"],spec["goal"],spec["controls"],result["source"]):
        raise LabError("content_rejected")
    game = job.get("target") or "game-"+job["id"].hex
    manifest = {"schema":1,"game":game,"entry":"index.html","files":specs,"signals":2,
                "engine":{"path":"phaser.min.js","sha256":specs["phaser.min.js"]["sha256"]}}
    version = digest(json.dumps(manifest,sort_keys=True,ensure_ascii=False).encode())[:20]
    manifest["version"] = version
    prefix = f"games/{game}/{version}/"
    data["manifest.json"] = json.dumps(manifest,sort_keys=True,ensure_ascii=False).encode()
    specs["manifest.json"] = describe("manifest.json",data["manifest.json"])
    if len(data)>24 or sum(map(len,data.values()))>8*1024*1024:
        raise LabError("package_too_large")
    candidate={"revision":result["attempt"],"bundle":report["bundle_hash"],"run":job["run_id"].hex,
               "cover":digest(cover),"prefix":prefix,"manifest":digest(data["manifest.json"]),
               "design_hash":digest(json.dumps(spec,sort_keys=True).encode()),"files":specs}
    change(job,"evidence=%s",(Jsonb(candidate),))
    start = time.monotonic()
    client=store()
    for name,body in data.items():
        for retry in range(3):
            with connect() as db:
                if not db.execute("SELECT 1 FROM generation_jobs WHERE "+OWNER,
                                  (job["id"],job["run_id"])).fetchone():
                    raise LabError("lease_lost")
            try:
                client.put_object(BUCKET,prefix+name,io.BytesIO(body),len(body),content_type=specs[name]["type"])
                read_object(client,prefix+name,specs[name])
                break
            except LabError:
                raise
            except Exception:
                if retry==2:
                    raise LabError("upload_failed") from None
                time.sleep(1+retry)
    uploaded={"step":"upload","message":f"已写入并校验 {len(specs)} 个文件",
              "ms":round((time.monotonic()-start)*1000),"tokens":0,"revision":result["attempt"]}
    evidence={"manifest":digest(data["manifest.json"]),"verdict":"pass","bundle":report["bundle_hash"],
              "observations":report["observations"],"sprite_drawn":report.get("spriteDrawn"),
              "visual":report.get("visual"),"revision":result["attempt"],"checks":spec["checks"],"design":spec}
    evidence["history"] = remember(job.get("history"), job["prompt"], version, spec)
    if "palette" in report:
        evidence["palette"] = report["palette"]
    with connect() as db:
        if job.get("target"):
            source_game(db,job,lock=True)
        else:
            db.execute("""INSERT INTO games(id,owner_id,title,author,description,tags,controls)
                         SELECT %s,id,%s,display_name,%s,%s,%s FROM users WHERE id=%s""",
                       (game,spec["title"],spec["goal"],["休闲"],spec["controls"],job["owner_id"]))
        metadata={"title":spec["title"],"description":spec["goal"],"controls":spec["controls"],"tags":["休闲"],"signals":2}
        db.execute("""INSERT INTO game_versions(game_id,id,prefix,files,metadata)
                   VALUES (%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING""",
                   (game,version,prefix,Jsonb(specs),Jsonb(metadata)))
        existing=db.execute("SELECT files,quarantined FROM game_versions WHERE game_id=%s AND id=%s",
                            (game,version)).fetchone()
        if existing["quarantined"] or existing["files"]!=specs:
            raise LabError("version_unavailable")
        changed=db.execute("""UPDATE generation_jobs SET status='succeeded',step='done',completed_at=now(),
                   game_id=%s,version_id=%s,evidence=%s,lease_until=NULL,checkpoint=NULL,events=events || %s WHERE """+OWNER,
                   (game,version,Jsonb(evidence),Jsonb([uploaded]),job["id"],job["run_id"])).rowcount
        if not changed:
            raise LabError("job_no_longer_running")


def source_game(db,job,lock=False):
    row=db.execute("""SELECT g.id,j.evidence,j.asset_id,j.prompt,j.version_id,v.files,v.prefix,v.metadata FROM games g JOIN generation_jobs j ON j.game_id=g.id
                   JOIN game_versions v ON v.game_id=g.id AND v.id=j.version_id
                   WHERE j.id=%s AND j.owner_id=%s AND g.owner_id=j.owner_id
                   AND g.status<>'withdrawn' AND NOT v.quarantined""" + (" FOR UPDATE OF g,v" if lock else ""),
                   (job["base_job_id"],job["owner_id"])).fetchone()
    if not row:
        raise LabError("version_unavailable")
    return row


def recover(job,folder,sprite):
    if not job["retry_of"]:
        return False
    with connect() as db:
        prev=db.execute("""SELECT evidence FROM generation_jobs WHERE id=%s AND owner_id=%s
                   AND status='failed' AND error_code='upload_failed'""",
                   (job["retry_of"],job["owner_id"])).fetchone()
    if not prev or not prev["evidence"]:
        return False
    ev=prev["evidence"]
    origin=folder_for(job["retry_of"],ev.get("run"))
    rev=ev["revision"]
    path=origin/str(rev)
    try:
        spec=read(origin/"spec.json")
        report=read(path/"checks.json")
        source=(path/"game.js").read_text(encoding="utf8")
        cover=(path/"live.png").read_bytes()
    except (OSError,ValueError):
        raise LabError("recovery_missing") from None
    if (report["verdict"]!="pass" or report["bundle_hash"]!=ev["bundle"] or digest(cover)!=ev["cover"]
            or package_digest(bundle(source,sprite))!=ev["bundle"]):
        raise LabError("validation_mismatch")
    if ev.get("design_hash") and digest(json.dumps(spec,sort_keys=True).encode())!=ev["design_hash"]:
        raise LabError("validation_mismatch")
    target=folder/str(rev)
    target.mkdir(exist_ok=True)
    for file in (origin/"spec.json",path/"checks.json",path/"live.png",path/"game.js"):
        (folder/file.relative_to(origin)).write_bytes(file.read_bytes())
    for frame in ("start.png","win.png"):
        if (path/frame).is_file():
            (target/frame).write_bytes((path/frame).read_bytes())
    change(job,"step='upload'")
    event(job,"reuse","已核对上次通过验证的游戏包，无需重新调用模型")
    stage(job,{"attempt":rev,"spec":spec,"source":source,"report":report},folder,sprite)
    return True


def execute(job,register_interrupt=None):
    job_id=job["id"]
    folder=folder_for(job_id,job["run_id"])
    folder.mkdir(parents=True,exist_ok=True)
    base=None
    if job["base_job_id"]:
        with connect() as db:
            row=source_game(db,job)
            job["target"]=row["id"]
        if job["is_edit"]:
            files=row["files"]
            evidence=row["evidence"]
            if (job["asset_id"]!=row["asset_id"] or evidence.get("verdict")!="pass"
                or evidence.get("manifest")!=files["manifest.json"]["sha256"]):
                raise LabError("version_unavailable")
            source=read_object(store(),row["prefix"]+"game.js",files["game.js"]).decode()
            base={"source":source,"design":evidence.get("design") or {
                **row["metadata"],"initial_idea":row["prompt"],"checks":evidence.get("checks",[])}}
            job["history"] = evidence.get("history") or remember(
                None, row["prompt"], row["version_id"], base["design"])
            base["history"] = job["history"]
    if flagged(job["prompt"]):
        raise LabError("content_rejected")
    sprite=None
    brief=job["prompt"]
    if job["asset_id"]:
        with connect() as db:
            asset=db.execute("SELECT object_key,spec FROM assets WHERE id=%s AND owner_id=%s",
                             (job["asset_id"],job["owner_id"])).fetchone()
        sprite=read_object(store(),asset["object_key"],asset["spec"])
        brief += "\n有一张自定义图片，必须将它作为画面内的主要角色、物体或点击目标，绘制于开局和游玩场景中。"
        event(job,"asset","已读取你的图片，将在游戏场景中使用")
    if recover(job,folder,sprite):
        return
    if job.get("billing_mode")=="upload":
        raise LabError("recovery_missing")
    contract=fingerprint(job,sprite,base)
    entry,state=restore(job,folder,contract)
    if job["resumed"]:
        title={"planner":"策划","review":"规则检查","implement":"编写游戏","edit":"代码修改",
               "package":"组包","verify":"浏览器试玩","repair":"修复","accept":"保存版本","fail":"确认结果"}
        event(job,"resume","已从断点恢复，继续"+title[entry],attempt=state["attempt"])
    class Model:
        # Restoring a verified package does not require live model credentials.
        def __init__(self):
            self.usage=[{} for _ in range(job["model_calls"])]
            self.client=None
            self.scope = {}

        def trace(self, kind, metrics):
            # Bounded measurements only. Never persist model text or arguments.
            event(job, kind, "", metrics=metrics)

        def on_patch_retry(self, reason, fallback):
            issue = {"json": "修改内容的 JSON 格式有误", "schema": "修改字段不符合要求",
                     "count": "修改处数不符合要求", "patch_context_not_unique": "未能准确定位原代码",
                     "rewrite_not_allowed": "修改范围过大"}.get(reason, "代码没有变化")
            action = "正在基于原版生成完整脚本并检查改动范围" if fallback else "正在重新生成局部修改"
            event(job, "backoff", f"{issue}，{action}")
            print(f"job={job_id} patch_issue={reason} fallback={fallback}", flush=True)

        def ask(self,role,instructions,data):
            if not self.client:
                self.client=Responses(os.environ.get("PLAYGROUND_ALLOW_HTTP_FOR"))
                if register_interrupt:
                    register_interrupt(self.client.interrupt)
                self.client.usage=self.usage
                self.client.reserve=lambda: reserve(job)
                self.client.on_finish=lambda record: finish_call(job,record)
                self.client.on_retry=lambda: event(job,"backoff","模型网关暂时不可用，2 秒后重试一次")
            self.client.scope = self.scope
            self.client.on_trace = self.trace
            if self.scope.get("history"):
                data = {**data, "history": self.scope["history"]}
            return self.client.ask(role, instructions, data)

    def started(step,attempt):
        change(job,"step=%s",(step,))
        print(f"job={job_id} step={step} repair={attempt}",flush=True)

    def log(data,target=None,current=None):
        step,revision=data["step"],data["revision"]
        tokens=sum(c.get("total_tokens",0) for c in data["calls"])
        if data.get("failed"):
            event(job,step,"这一步未完成",data["ms"],tokens,revision)
            return
        if step in ("accept","fail"):
            return
        note=NOTES[step]
        spec=current["spec"]
        if step=="planner":
            if flagged(spec["title"],spec["goal"],spec["controls"]):
                event(job,step,"策划未通过内容检查",data["ms"],tokens,revision)
                raise LabError("content_rejected")
            note=spec["title"]+" · "+spec["goal"]
        if step=="review":
            origin="创意指定" if score_in_brief(brief) is not None else "策划设定"
            note=f"{origin}通关 {spec['win_score']} 分 · 失败路径 {spec['loss_score']} 分 · 重玩归零"
            if spec.get("charge_frames"):
                note+=" · 检查蓄力过短与过长"
        if step=="edit":
            diff=difflib.unified_diff(base["source"].splitlines(), current["source"].splitlines(),n=0)
            changes=[l[0] for l in diff if l.startswith(("+","-")) and not l.startswith(("+++","---"))]
            note=f"沿用原版代码和素材，增加 {changes.count('+')} 行，移除 {changes.count('-')} 行"
        if step=="verify":
            report=current["report"]
            if report["verdict"]=="pass":
                note="桌面和触屏的胜负、分数、重玩检查通过"
                if sprite:
                    note+="，已检测到图片绘制"
            elif report["verdict"]=="runner_failure":
                note="验证环境异常，已停止自动修改代码"
            else:
                note="试玩未通过 · "+str(report["issues"][0])[:110]
        cp=snapshot(job,folder,contract,target,current)
        event(job,step,note,data["ms"],tokens,revision,cp)
        if step=="verify" and (visual:=report.get("visual")):
            issues=[f["message"] for f in visual["findings"]]
            summary="、".join(issues) or ("未发现文字布局问题" if visual["texts"] else "未检测到可评估文字")
            event(job,"visual",f"检查 {visual['frames']} 帧 · {summary}",attempt=revision)
    result=graph(Model(),"custom",brief,folder,log,sprite=sprite,started=started,
                 base=base,entry=entry,checkpoint=log).invoke(state)
    if result["status"]!="verified":
        if (result.get("report") or {}).get("verdict")=="runner_failure":
            raise LabError("isolated_runner_failed")
        if (result.get("report") or {}).get("palette", {}).get("visible") is False:
            raise LabError("edit_not_visible")
        raise LabError("verification_failed")
    started("upload",result["attempt"])
    stage(job,result,folder,sprite)


def explain(err):
    known={**EDIT_ERRORS,"walkthrough_prompt":"仅限离线演练的指定输入，请按演练文档复制创意或修改要求。","invalid_checkpoint":"恢复文件已失效，未继续执行，请重新生成。",
           "spec_invalid":"未能制定可验证的玩法，请简化操作和计分要求。","content_rejected":"内容未通过检查，请修改创意。","upload_failed":"保存失败，可重试上传已验证的版本。",
           "job_timeout":"生成超过 8 分钟，已停止本次任务。","version_unavailable":"原版本已被隔离或下架。",
           "package_too_large":"游戏包超过大小限制。","recovery_missing":"原任务的临时文件已失效，请新建任务。",
           "model_transport_or_format":"模型连接超时或响应异常，请稍后重试。",
           "platform_budget":"平台今日模型调用额度已用完。未扣创作次数，请在北京时间 00:00 后重试。",
           "platform_paused":"平台已暂停生成，本次未扣创作次数。",
           "model_request_budget":"本次模型调用已到上限，请简化玩法。"}
    if err in ("model_context_limit", "model_output_limit"):
        return "当前游戏内容较多，已保留原版。请拆分修改或精简玩法后重试。"
    if err == "edit_reference_missing":
        return "暂时无法核对原版画面，请保留原版并换一个版本重试。"
    if err in known:
        return known[err]
    if err in ("model_config_invalid","plaintext_requires_explicit_endpoint"):
        return "模型服务尚未配置，请联系维护者。"
    if err in ("model_http_401","model_http_403"):
        return "模型鉴权失败，请检查密钥或有效期。"
    if err=="model_http_429":
        return "模型服务额度不足或暂时繁忙，请稍后重试。"
    if err in ("isolated_runner_failed","browser_timeout"):
        return "隔离试玩服务暂时不可用，请稍后重试。"
    if err=="verification_failed":
        return "试玩未通过，未生成可发布版本。可以简化玩法后重试。"
    if err.startswith(("model_","spec_")):
        return "模型未返回可用结果，请稍后重试。"
    return "本次生成未完成，请稍后重试。"


def timeout(signum,frame):
    raise LabError("job_timeout")


def report_health():
    identity=uuid4()
    mode=transport()
    while True:
        try:
            with connect() as db:
                db.execute("DELETE FROM worker_status WHERE checked_at < now()-interval '24 hours'")
                db.execute("""INSERT INTO worker_status(worker_id,transport) VALUES(%s,%s)
                       ON CONFLICT(worker_id) DO UPDATE SET checked_at=now(),transport=excluded.transport""",
                       (identity,mode))
        except Exception:
            print("Worker status update unavailable",flush=True)
        time.sleep(20)


def main():
    signal.signal(signal.SIGALRM,timeout)
    threading.Thread(target=report_health, daemon=True).start()
    with connect() as db:
        db.autocommit=True
        print("Generation worker ready",flush=True)
        while True:
            job=claim(db)
            if not job:
                time.sleep(1)
                continue
            try:
                with heartbeat(job) as register_interrupt:
                    if job["elapsed"]>=480:
                        raise LabError("job_timeout")
                    signal.alarm(480-job["elapsed"])
                    try:
                        execute(job,register_interrupt)
                    finally:
                        signal.alarm(0)
                print(f"job={job['id']} succeeded",flush=True)
            except Exception as exc:
                code=str(exc) if isinstance(exc,LabError) else type(exc).__name__
                result=db.execute("""UPDATE generation_jobs SET status='failed',error=%s,error_code=%s,
                           completed_at=now(),lease_until=NULL WHERE """+OWNER,
                           (explain(code),code[:64],job["id"],job["run_id"]))
                outcome="failed code="+code if result.rowcount else "no longer active"
                print(f"job={job['id']} {outcome}",flush=True)


if __name__=="__main__":
    main()
