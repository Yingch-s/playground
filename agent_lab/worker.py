"""PostgreSQL-backed single generation worker. Generated code runs only inside runner."""
import io
import json
import os
import time
from pathlib import Path

from psycopg.types.json import Jsonb

from gateway import DATA, LabError, Responses
from run import graph, read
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
    game = "game-"+job["id"].hex
    manifest = {"schema":1,"game":game,"entry":"index.html","files":specs}
    version = digest(json.dumps(manifest,sort_keys=True,ensure_ascii=False).encode())[:20]
    manifest["version"] = version
    prefix = f"games/{game}/{version}/"
    data["manifest.json"] = json.dumps(manifest,sort_keys=True,ensure_ascii=False).encode()
    specs["manifest.json"] = describe("manifest.json",data["manifest.json"])
    start = time.monotonic()
    client=store()
    for name,body in data.items():
        for retry in range(3):
            try:
                client.put_object(BUCKET,prefix+name,io.BytesIO(body),len(body),content_type=specs[name]["type"])
                read_object(client,prefix+name,specs[name])
                break
            except Exception:
                if retry==2:
                    raise LabError("upload_failed") from None
                time.sleep(1+retry)
    event(job["id"],"upload",f"已写入并校验 {len(specs)} 个文件",round((time.monotonic()-start)*1000))
    evidence={"manifest":digest(data["manifest.json"]),"verdict":"pass","bundle":report["bundle_hash"],
              "observations":report["observations"],"sprite_drawn":report.get("spriteDrawn"),
              "revision":result["attempt"],"checks":spec["checks"]}
    with connect() as db:
        db.execute("""INSERT INTO games(id,owner_id,title,author,description,tags,controls)
                     SELECT %s,id,%s,display_name,%s,%s,%s FROM users WHERE id=%s""",
                   (game,spec["title"],spec["goal"],["休闲"],spec["controls"],job["owner_id"]))
        db.execute("INSERT INTO game_versions(game_id,id,prefix,files) VALUES (%s,%s,%s,%s)",
                   (game,version,prefix,Jsonb(specs)))
        changed=db.execute("""UPDATE generation_jobs SET status='succeeded',step='done',completed_at=now(),
                   game_id=%s,version_id=%s,evidence=%s WHERE id=%s AND status='running'""",
                   (game,version,Jsonb(evidence),job["id"])).rowcount
        if not changed:
            raise LabError("job_no_longer_running")


def execute(job):
    job_id=job["id"]
    folder=DATA / job_id.hex
    folder.mkdir(parents=True,exist_ok=True)
    client=Responses(os.environ.get("PLAYGROUND_ALLOW_HTTP_FOR"))
    sprite=None
    brief=job["prompt"]
    if job["asset_id"]:
        with connect() as db:
            asset=db.execute("SELECT object_key,spec FROM assets WHERE id=%s AND owner_id=%s",
                             (job["asset_id"],job["owner_id"])).fetchone()
        sprite=read_object(store(),asset["object_key"],asset["spec"])
        brief += "\n有一张自定义图片，必须将它作为画面内的主要角色、物体或点击目标，绘制于开局和游玩场景中。"
        event(job_id,"asset","已读取你的图片，将在游戏场景中使用")
    def started(step,attempt):
        with connect() as db:
            if not db.execute("UPDATE generation_jobs SET step=%s WHERE id=%s AND status='running'",
                              (step,job_id)).rowcount:
                raise LabError("inactive_job")
        print(f"job={job_id} step={step} repair={attempt}",flush=True)
    def log(data):
        step, revision=data["step"],data["revision"]
        note=NOTES[step]
        if step=="planner" and (folder/"spec.json").exists():
            spec=read(folder/"spec.json")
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
        event(job_id,step,note,data["ms"],sum(c.get("total_tokens",0) for c in data["calls"]),revision)
    result=graph(client,"custom",brief,folder,log,sprite=sprite,started=started).invoke({"attempt":0})
    if result["status"]!="verified":
        raise LabError("verification_failed")
    started("upload",result["attempt"])
    stage(job,result,folder,sprite)


def explain(err):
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


def main():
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
                execute(job)
                print(f"job={job['id']} succeeded",flush=True)
            except Exception as exc:
                code=str(exc) if isinstance(exc,LabError) else type(exc).__name__
                print(f"job={job['id']} failed code={code}",flush=True)
                leader.execute("""UPDATE generation_jobs SET status='failed',error=%s,completed_at=now()
                               WHERE id=%s AND status='running'""",(explain(code),job["id"]))


if __name__=="__main__":
    main()
