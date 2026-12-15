"""PostgreSQL-backed single generation worker. Generated code runs only inside runner."""
import io
import json
import os
import signal
import time
from pathlib import Path

from psycopg.types.json import Jsonb

from gateway import DATA, LabError, Responses
from run import graph, read
from policy import flagged
from services import BUCKET, connect, digest, read_object, store
from verify import bundle, package_digest, raw_file

MIME = {".txt": "text/plain", ".js":"application/javascript", ".html":"text/html",
        ".json":"application/json", ".png":"image/png"}
NOTES = {"planner":"策划已完成", "implement":"已生成游戏逻辑和场景绘制代码", "package":"已组装引擎与游戏文件",
         "verify":"浏览器检查结束", "repair":"已根据错误证据修复游戏代码", "accept":"通过试玩验证",
         "fail":"未通过验证", "upload":"文件已写入并回读校验"}


def event(job_id, step, message, elapsed=0, tokens=0, attempt=0):
    value = {"step":step,"message":message[:240],"ms":elapsed,"tokens":tokens,"revision":attempt}
    with connect() as db:
        db.execute("UPDATE generation_jobs SET events=events || %s WHERE id=%s AND status='running'",
                   (Jsonb([value]),job_id))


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
    def describe(name, body):
        return {"type":MIME[Path(name).suffix],"size":len(body),"sha256":digest(body)}
    specs = {n:describe(n,b) for n,b in data.items()}
    if flagged(spec["title"],spec["goal"],spec["controls"],result["source"]):
        raise LabError("content_rejected")
    game = job.get("target") or "game-"+job["id"].hex
    manifest = {"schema":1,"game":game,"entry":"index.html","files":specs}
    version = digest(json.dumps(manifest,sort_keys=True,ensure_ascii=False).encode())[:20]
    manifest["version"] = version
    prefix = f"games/{game}/{version}/"
    data["manifest.json"] = json.dumps(manifest,sort_keys=True,ensure_ascii=False).encode()
    specs["manifest.json"] = describe("manifest.json",data["manifest.json"])
    if len(data)>24 or sum(map(len,data.values()))>8*1024*1024:
        raise LabError("package_too_large")
    with connect() as db:
        candidate={"revision":result["attempt"],"bundle":report["bundle_hash"],
                   "cover":digest(cover),"prefix":prefix,"manifest":digest(data["manifest.json"]),
                   "files":specs}
        db.execute("UPDATE generation_jobs SET evidence=%s WHERE id=%s AND status='running'",
                   (Jsonb(candidate),job["id"]))
    start = time.monotonic()
    client=store()
    for name,body in data.items():
        for retry in range(3):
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
    event(job["id"],"upload",f"已写入并校验 {len(specs)} 个文件",round((time.monotonic()-start)*1000))
    evidence={"manifest":digest(data["manifest.json"]),"verdict":"pass","bundle":report["bundle_hash"],
              "observations":report["observations"],"sprite_drawn":report.get("spriteDrawn"),
              "revision":result["attempt"],"checks":spec["checks"]}
    with connect() as db:
        if job.get("target"):
            source_game(db,job,lock=True)
        else:
            db.execute("""INSERT INTO games(id,owner_id,title,author,description,tags,controls)
                         SELECT %s,id,%s,display_name,%s,%s,%s FROM users WHERE id=%s""",
                       (game,spec["title"],spec["goal"],["休闲"],spec["controls"],job["owner_id"]))
        metadata={"title":spec["title"],"description":spec["goal"],"controls":spec["controls"],"tags":["休闲"]}
        db.execute("""INSERT INTO game_versions(game_id,id,prefix,files,metadata)
                   VALUES (%s,%s,%s,%s,%s) ON CONFLICT DO NOTHING""",
                   (game,version,prefix,Jsonb(specs),Jsonb(metadata)))
        existing=db.execute("SELECT files,quarantined FROM game_versions WHERE game_id=%s AND id=%s",
                            (game,version)).fetchone()
        if existing["quarantined"] or existing["files"]!=specs:
            raise LabError("version_unavailable")
        changed=db.execute("""UPDATE generation_jobs SET status='succeeded',step='done',completed_at=now(),
                   game_id=%s,version_id=%s,evidence=%s WHERE id=%s AND status='running'""",
                   (game,version,Jsonb(evidence),job["id"])).rowcount
        if not changed:
            raise LabError("job_no_longer_running")


def source_game(db,job,lock=False):
    row=db.execute("""SELECT g.id FROM games g JOIN generation_jobs j ON j.game_id=g.id
                   JOIN game_versions v ON v.game_id=g.id AND v.id=j.version_id
                   WHERE j.id=%s AND j.owner_id=%s AND g.owner_id=j.owner_id
                   AND g.status<>'withdrawn' AND NOT v.quarantined""" + (" FOR UPDATE OF g,v" if lock else ""),
                   (job["base_job_id"],job["owner_id"])).fetchone()
    if not row:
        raise LabError("version_unavailable")
    return row["id"]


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
    origin=DATA/job["retry_of"].hex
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
    target=folder/str(rev)
    target.mkdir(exist_ok=True)
    for file in (origin/"spec.json",path/"checks.json",path/"live.png",path/"game.js"):
        (folder/file.relative_to(origin)).write_bytes(file.read_bytes())
    with connect() as db:
        db.execute("UPDATE generation_jobs SET step='upload' WHERE id=%s",(job["id"],))
    event(job["id"],"reuse","已核对上次通过验证的游戏包，无需重新调用模型")
    stage(job,{"attempt":rev,"spec":spec,"source":source,"report":report},folder,sprite)
    return True


def execute(job):
    job_id=job["id"]
    folder=DATA / job_id.hex
    folder.mkdir(parents=True,exist_ok=True)
    if job["base_job_id"]:
        with connect() as db:
            job["target"]=source_game(db,job)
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
        event(job_id,"asset","已读取你的图片，将在游戏场景中使用")
    if recover(job,folder,sprite):
        return
    client=Responses(os.environ.get("PLAYGROUND_ALLOW_HTTP_FOR"))
    client.on_retry=lambda: event(job_id,"backoff","模型网关暂时不可用，2 秒后重试一次")
    def started(step,attempt):
        with connect() as db:
            if not db.execute("UPDATE generation_jobs SET step=%s WHERE id=%s AND status='running'",
                              (step,job_id)).rowcount:
                raise LabError("inactive_job")
        print(f"job={job_id} step={step} repair={attempt}",flush=True)
    def log(data):
        step, revision=data["step"],data["revision"]
        tokens=sum(c.get("total_tokens",0) for c in data["calls"])
        if data.get("failed"):
            event(job_id,step,"这一步未完成",data["ms"],tokens,revision)
            return
        note=NOTES[step]
        if step=="planner" and (folder/"spec.json").exists():
            spec=read(folder/"spec.json")
            if flagged(spec["title"],spec["goal"],spec["controls"]):
                event(job_id,step,"策划未通过内容检查",data["ms"],tokens,revision)
                raise LabError("content_rejected")
            note=spec["title"]+" · "+spec["goal"]
        if step=="verify" and (folder/str(revision)/"checks.json").exists():
            report=read(folder/str(revision)/"checks.json")
            if report["verdict"]=="pass":
                note="桌面操作、胜负、重玩及触屏检查通过"
                if sprite:
                    note+="，已检测到图片绘制"
            else:
                note="试玩未通过 · "+str(report["issues"][0])[:110]
        if step in ("accept","fail"):
            return
        event(job_id,step,note,data["ms"],tokens,revision)
    result=graph(client,"custom",brief,folder,log,sprite=sprite,started=started).invoke({"attempt":0})
    if result["status"]!="verified":
        raise LabError("verification_failed")
    started("upload",result["attempt"])
    stage(job,result,folder,sprite)


def explain(err):
    known={"content_rejected":"内容未通过检查，请修改创意。","upload_failed":"保存失败，可重试上传已验证的版本。",
           "job_timeout":"生成超过 8 分钟，已停止本次任务。","version_unavailable":"原版本已被隔离或下架。",
           "package_too_large":"游戏包超过大小限制。","recovery_missing":"原任务的临时文件已失效，请新建任务。",
           "model_transport_or_format":"模型连接超时或响应异常，请稍后重试。",
           "model_request_budget":"本次模型调用已到上限，请简化玩法。"}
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
    if err in ("verification_failed","patch_format","patch_context_not_unique","repair_unchanged"):
        return "试玩未通过，未生成可发布版本。可以简化玩法后重试。"
    if err.startswith(("model_","spec_")):
        return "模型未返回可用结果，请稍后重试。"
    return "本次生成未完成，请稍后重试。"


def timeout(signum,frame):
    raise LabError("job_timeout")


def main():
    signal.signal(signal.SIGALRM,timeout)
    with connect() as leader:
        leader.autocommit=True
        if not leader.execute("SELECT pg_try_advisory_lock(710410) AS ok").fetchone()["ok"]:
            raise SystemExit("One generation worker is already active")
        leader.execute("""UPDATE generation_jobs SET status='failed',completed_at=now(),
                       error='服务重启中断了生成，请重试。' WHERE status='running'""")
        print("Generation worker ready",flush=True)
        while True:
            job=leader.execute("""UPDATE generation_jobs SET status='running',step='planner',started_at=now()
                   WHERE id=(SELECT id FROM generation_jobs WHERE status='pending'
                             ORDER BY created_at FOR UPDATE SKIP LOCKED LIMIT 1) RETURNING *""").fetchone()
            if not job:
                time.sleep(1)
                continue
            try:
                signal.alarm(480)
                execute(job)
                signal.alarm(0)
                print(f"job={job['id']} succeeded",flush=True)
            except Exception as exc:
                signal.alarm(0)
                code=str(exc) if isinstance(exc,LabError) else type(exc).__name__
                print(f"job={job['id']} failed code={code}",flush=True)
                leader.execute("""UPDATE generation_jobs SET status='failed',error=%s,error_code=%s,completed_at=now()
                               WHERE id=%s AND status='running'""",(explain(code),code[:64],job["id"]))


if __name__=="__main__":
    main()
