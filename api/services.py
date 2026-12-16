import hashlib
import os
import re

import psycopg
from psycopg.types.json import Jsonb
from minio import Minio
from psycopg.rows import dict_row
from urllib3 import PoolManager, Timeout

COVERS = {"live":"cover.png", "start":"cover-start.png", "win":"cover-win.png"}
BUCKET = os.getenv("BUCKET", "playground")
WEB_PORT = int(os.getenv("WEB_PORT", "3400"))
CONTENT_PORT = int(os.getenv("CONTENT_PORT", "3411"))
ADMIN_PORT = int(os.getenv("ADMIN_PORT", "3420"))

# Keep the display text for previous jobs consistent without rewriting stored failures.
EDIT_ERRORS = {
    "patch_format": "AI 返回的代码修改格式有误，无法应用修改。请重试或将需求拆成几步。",
    "patch_context_not_unique": "未能在原代码中准确定位修改位置，请分步修改后重试。",
    "edit_source_format": "AI 返回的游戏脚本格式不完整，原版本已保留。请重试。",
    "edit_unchanged": "本次修改没有改变游戏，请补充具体要求。",
    "repair_unchanged": "自动修复没有改变代码，请调整需求后重试。",
    "rewrite_not_allowed": "修改范围过大，请拆分改动或选择重新生成。",
    "source_size": "游戏脚本超出大小限制或含有无效字符，请简化需求后重试。",
}


def configured_origins(web, games):
    if web is None and games is None:
        return ([f"http://{host}:{WEB_PORT}" for host in ("127.0.0.1", "localhost")],
                f"http://games.localhost:{CONTENT_PORT}")
    # Origins also enter the iframe CSP. Never derive them from a request header.
    label = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
    if web == games or any(not re.fullmatch(rf"https://(?:{label}\.)+{label}", origin or "")
                           for origin in (web, games)):
        raise ValueError("Set two distinct HTTPS origins without paths or ports")
    return [web], games


ORIGINS, CONTENT_ORIGIN = configured_origins(
    os.getenv("PLAYGROUND_WEB_ORIGIN"), os.getenv("PLAYGROUND_GAME_ORIGIN"))


def configured_admin_origin(origin):
    if not origin:
        # Public sites without a configured administrative host expose no review frames.
        return None if ORIGINS[0].startswith("https://") else f"http://admin.localhost:{ADMIN_PORT}"
    if origin in (*ORIGINS, CONTENT_ORIGIN) or not re.fullmatch(
            r"https://(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}",origin):
        raise ValueError("Set a separate HTTPS admin origin without a path or port")
    return origin


ADMIN_ORIGIN = configured_admin_origin(os.getenv("PLAYGROUND_ADMIN_ORIGIN"))


def connect():
    return psycopg.connect(connect_timeout=4, row_factory=dict_row)


def cancel_active(db, job_id, owner):
    """Serialize cancellation with the worker's final write on the same row."""
    entry={"step":"cancelled","message":"创作者取消了任务","ms":0,"tokens":0,"revision":0}
    return db.execute("""UPDATE generation_jobs SET status='cancelled', step='cancelled',
                   completed_at=clock_timestamp(), lease_until=NULL, run_id=NULL, checkpoint=NULL,
                   events=events || %s WHERE id=%s AND owner_id=%s AND status IN ('pending','running')
                   RETURNING id,status""",(Jsonb([entry]),job_id,owner)).fetchone()


def store():
    return Minio(
        os.environ["S3_ENDPOINT"],
        access_key=os.environ["S3_ACCESS_KEY"],
        secret_key=os.environ["S3_SECRET_KEY"],
        secure=False,
        region="us-east-1",
        http_client=PoolManager(timeout=Timeout(connect=3, read=5), retries=False),
    )


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read_object(client, key, spec):
    response = client.get_object(BUCKET, key)
    try:
        data = response.read(spec["size"] + 1)
    finally:
        response.close()
        response.release_conn()
    if len(data) != spec["size"] or digest(data) != spec["sha256"]:
        raise ValueError(f"Object digest mismatch: {key}")
    return data
