import hashlib
import os
import re

import psycopg
from minio import Minio
from psycopg.rows import dict_row
from urllib3 import PoolManager, Timeout

BUCKET = os.getenv("BUCKET", "playground")
WEB_PORT = int(os.getenv("WEB_PORT", "3400"))
CONTENT_PORT = int(os.getenv("CONTENT_PORT", "3411"))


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


def connect():
    return psycopg.connect(connect_timeout=4, row_factory=dict_row)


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
