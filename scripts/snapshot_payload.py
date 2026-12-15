"""Container-side snapshot helpers. Send binary output only through the encrypted transport."""
import hashlib
import json
import re
import sys
from io import BytesIO
from pathlib import Path

SKIP={"auth_attempts","sessions","review_grants","preview_grants","visitor_limits","share_visits","worker_status"}
JOBS=Path("/app/artifacts/agent-lab")


def sha(body):
    return hashlib.sha256(body).hexdigest()


def check(value,message):
    if not value:
        raise ValueError(message)


def manifest(db):
    from psycopg import sql
    tables={}
    check(not db.execute("SELECT 1 FROM generation_jobs WHERE status IN ('running','pending')").fetchone(),
          "active jobs")
    db.execute("SET LOCAL timezone='UTC'")
    for row in db.execute("""SELECT tablename FROM pg_tables WHERE schemaname='public' ORDER BY tablename""").fetchall():
        table=row["tablename"]
        if table in SKIP:
            continue
        h=hashlib.sha256()
        count=0
        # Canonical row hashes avoid depending on sequence or physical row order.
        for record in db.execute(sql.SQL("""SELECT encode(sha256(convert_to(to_jsonb(t)::text,'UTF8')),'hex') AS digest
                    FROM {} t ORDER BY 1""").format(sql.Identifier(table))):
            count+=1
            h.update(record["digest"].encode())
        tables[table]=[count,h.hexdigest()]
    jobs={}
    objects={}
    for record in db.execute("SELECT object_key,spec FROM assets"):
        objects[record["object_key"]]=record["spec"]
    for record in db.execute("SELECT prefix,files FROM game_versions"):
        for key,spec in record["files"].items():
            objects[record["prefix"]+key]=spec
    for record in db.execute("SELECT id,checkpoint,evidence FROM generation_jobs"):
        cp=record["checkpoint"]
        jobs[record["id"].hex]=cp
    return dict(tables=tables,jobs=jobs,objects=objects)


def export_db():
    from services import connect
    with connect() as db:
        db.execute("BEGIN ISOLATION LEVEL REPEATABLE READ READ ONLY")
        token=db.execute("SELECT pg_export_snapshot() AS snapshot").fetchone()["snapshot"]
        data=manifest(db)
        print(json.dumps({"snapshot":token,**data},separators=(",",":")),flush=True)
        check(sys.stdin.buffer.readline()==b"done\n","dump aborted")


def current_db():
    from services import connect
    with connect() as db:
        print(json.dumps(manifest(db),separators=(",",":")))


def put(kind,path,body):
    out=sys.stdout.buffer
    out.write(json.dumps([kind,path,len(body),sha(body)]).encode()+b"\n")
    out.write(body)


def allowed(name):
    return (len(name)<=512 and not name.startswith("/") and "\\" not in name
            and all(re.fullmatch("[a-zA-Z0-9._+-]+",s) and s not in (".","..") for s in name.split("/")))


def objects():
    from services import BUCKET,store,read_object
    client=store()
    paths=json.loads(sys.stdin.buffer.readline())
    # Only durable references are restored. Uncommitted partial uploads can be rebuilt from the job volume.
    for key,spec in sorted(paths.items()):
        check(allowed(key),"invalid object name")
        body=read_object(client,key,spec)
        put("object",key,body)


def jobs():
    mapping=json.loads(sys.stdin.buffer.readline())
    for uid,cp in sorted(mapping.items()):
        check(re.fullmatch("[0-9a-f]{32}",uid),"job ID")
        folder=JOBS/uid
        checkpoints=set()
        for f in sorted(folder.rglob("*")):
            check(not f.is_symlink() and f.resolve().is_relative_to(JOBS.resolve()),"invalid path")
            if not f.is_file():
                continue
            name=f.relative_to(JOBS).as_posix()
            check(allowed(name),"invalid job file name")
            body=f.read_bytes()
            if cp and f.name==cp["next"]+"-"+str(cp["revision"])+".json" and f.parent.name==cp["run"]:
                check(sha(body)==cp["sha256"],"checkpoint digest")
                checkpoints.add(f.name)
            put("job",name,body)
        check(not cp or checkpoints,"missing checkpoint")


def receive(expected):
    stream=sys.stdin.buffer
    while line:=stream.readline():
        kind,path,length,digest=json.loads(line)
        check(kind==expected and allowed(path) and 0<=length<=32*1024*1024,"invalid record")
        body=stream.read(length)
        check(len(body)==length and sha(body)==digest,"invalid body")
        yield path,body


def import_objects():
    from services import BUCKET,store,read_object
    client=store()
    if not client.bucket_exists(BUCKET):
        client.make_bucket(BUCKET)
    check(next(client.list_objects(BUCKET,recursive=True),None) is None,"nonempty object store")
    paths=json.loads(sys.stdin.buffer.readline())
    for key,data in receive("object"):
        spec=paths.pop(key)
        check(sha(data)==spec["sha256"] and len(data)==spec["size"],"object differs from database")
        client.put_object(BUCKET,key,BytesIO(data),len(data),content_type=spec.get("type","application/octet-stream"))
        read_object(client,key,spec)
    check(not paths,"missing object")


def import_jobs():
    check(not JOBS.exists() or not any(JOBS.iterdir()),"nonempty job store")
    for key,data in receive("job"):
        path=JOBS/key
        check(re.match(r"^[0-9a-f]{32}/",key) and path.resolve().is_relative_to(JOBS.resolve()),"unsafe job path")
        path.parent.mkdir(parents=True,exist_ok=True)
        with path.open("xb") as f:
            f.write(data)
        check(sha(path.read_bytes())==sha(data),"job copy failed")


def empty_api():
    from services import BUCKET,store,connect
    client=store()
    check(not client.bucket_exists(BUCKET) or next(client.list_objects(BUCKET,recursive=True),None) is None,
          "target objects must be empty")
    with connect() as db:
        check(not db.execute("SELECT 1 FROM pg_tables WHERE schemaname='public'").fetchone(),"target database is not empty")


def empty_worker():
    import os
    check(not os.getenv("PLAYGROUND_MODEL_API_KEY"),"model credentials not allowed")
    check(not JOBS.exists() or not any(JOBS.iterdir()),"target job volume is not empty")


if __name__=="__main__":
    {"snapshot":export_db,"check":current_db,"jobs":jobs,"objects":objects,"load-objects":import_objects,
     "load-jobs":import_jobs,"empty-api":empty_api,"empty-worker":empty_worker}[sys.argv[1]]()
