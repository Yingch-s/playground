"""Create an authenticated off-host snapshot and rehearse restores in an empty Compose project."""
import argparse
from contextlib import contextmanager
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import time

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from snapshot_payload import SKIP, check, sha

MAGIC=b"Playground-Snapshot-01\n"
ROOT=Path(__file__).resolve().parents[1]
PAYLOAD=Path(__file__).with_name("snapshot_payload.py").read_text("utf8")
# Invitation pilots only. Larger sites should stream independently authenticated chunks.
LIMIT=256*1024*1024


def encode(value):
    return json.dumps(value,separators=(",",":")).encode()+b"\n"


def run(cmd,data=b""):
    result=subprocess.run(cmd,input=data,stdout=subprocess.PIPE,stderr=subprocess.PIPE,timeout=240)
    if result.returncode:
        # Docker command lines may contain paths. Database errors may contain private values.
        raise RuntimeError("container command failed at "+cmd[-1].split()[-1][:40])
    if len(result.stdout)>LIMIT:
        raise RuntimeError("snapshot component exceeds the in-memory budget")
    return result.stdout


class Compose:
    def __init__(self,args):
        check(re.fullmatch(r"[a-z0-9][a-z0-9_-]*",args.project),"invalid project")
        self.remote=None
        self.base=["docker","compose","-p",args.project]
        if args.remote:
            check(args.mode=="backup","remote access is only available for read-only backup")
            check(re.fullmatch(r"[a-z0-9._-]+@[a-z0-9.-]+",args.remote),"expected user@host")
            check(args.identity and args.known_hosts and args.remote_dir and args.remote_dir.startswith("/"),"SSH settings required")
            self.remote=["ssh","-T","-o","StrictHostKeyChecking=yes","-o","BatchMode=yes",
                         "-o","IdentitiesOnly=yes","-o","ConnectTimeout=12","-o","ServerAliveInterval=15",
                         "-o","UserKnownHostsFile="+str(args.known_hosts.resolve()),
                         "-i",str(args.identity.resolve()),args.remote]
            self.workdir=args.remote_dir
        else:
            for item in args.file or [ROOT/"compose.yaml"]:
                self.base.extend(["-f",str(item.resolve())])

    def cmd(self,*parts):
        command=self.base+list(parts)
        if self.remote:
            return self.remote+["sudo -n "+shlex.join([*command[:2],"--project-directory",self.workdir,*command[2:]])]
        return command

    def helper(self,service,action,recovery=False):
        if recovery:
            prefix=["run","--rm","--no-deps","-T","--entrypoint","python"]
            if service=="worker":
                for variable in ("PLAYGROUND_MODEL_API_KEY","PLAYGROUND_MODEL_BASE_URL","PLAYGROUND_MODEL",
                                 "PLAYGROUND_ALLOW_HTTP_FOR"):
                    prefix+=["-e",variable+"="]
            return self.cmd(*prefix,service,"-u","-c",PAYLOAD,action)
        return self.cmd("exec","-T",service,"python","-u","-c",PAYLOAD,action)


@contextmanager
def snapshot(compose):
    with subprocess.Popen(compose.helper("api","snapshot"),stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                          stderr=subprocess.DEVNULL) as process:
        try:
            header=process.stdout.readline(32*1024*1024)
            check(header.endswith(b"\n"),"snapshot unavailable, check services and wait for all jobs to finish")
            meta=json.loads(header)
            token=meta.pop("snapshot")
            check(re.fullmatch("[A-Fa-f0-9-]+",token),"invalid PostgreSQL snapshot")
            yield meta,token
            process.stdin.write(b"done\n")
            process.stdin.flush()
            check(process.wait(timeout=30)==0,"snapshot did not close cleanly")
        finally:
            if process.poll() is None:
                process.terminate()


def count_entries(payload,expected):
    stream=BytesIO(payload)
    count=0
    while line:=stream.readline():
        kind,name,length,digest=json.loads(line)
        check(expected==kind and 0<=length<=32*1024*1024,"bad entry")
        body=stream.read(length)
        check(len(body)==length and sha(body)==digest,"corrupt file")
        count+=1
    return count


def read_key(path):
    value=path.read_bytes()
    check(len(value)==32,"expected 32-byte key")
    return AESGCM(value)


def store(path,box,meta,parts):
    nonce=os.urandom(12)
    payload=encode({"manifest":meta,"lengths":[len(p) for p in parts],"digests":[sha(p) for p in parts]})+b"".join(parts)
    check(len(payload)<=LIMIT,"snapshot exceeds 256 MiB, use streaming archival instead")
    ciphertext=box.encrypt(nonce,payload,MAGIC)
    with path.open("xb") as f:
        f.write(MAGIC+nonce+ciphertext)
        f.flush()
        os.fsync(f.fileno())


def unpack(path,box):
    check(path.stat().st_size<=LIMIT+64,"file too big")
    data=path.read_bytes()
    check(data.startswith(MAGIC),"invalid backup format")
    n=len(MAGIC)
    plain=BytesIO(box.decrypt(data[n:n+12],data[n+12:],MAGIC))
    header=json.loads(plain.readline())
    parts=[plain.read(length) for length in header["lengths"]]
    check(len(parts)==3 and not plain.read(1) and [sha(p) for p in parts]==header["digests"],"snapshot corrupt")
    return header["manifest"],parts


def summary(meta,parts):
    objects=count_entries(parts[1],"object")
    check(objects==len(meta["objects"]),"incorrect object count")
    files=count_entries(parts[2],"job")
    tables=meta["tables"]
    print(json.dumps({"tables":len(tables),"objects":objects,"job_files":files,
        "checkpoints":sum(bool(v) for v in meta["jobs"].values()),
        "rows":{k:tables[k][0] for k in ("users","generation_jobs","game_versions","publication_requests",
             "task_credits","model_usage") if k in tables},"bytes":sum(map(len,parts))}))


def backup(args,box):
    check(not args.archive.exists(),"use a new archive name")
    c=Compose(args)
    with snapshot(c) as (meta,token):
        db=run(c.cmd("exec","-T","db","pg_dump","-U","playground","-Fc","--snapshot="+token,
                     "--no-owner","--no-acl",*["--exclude-table-data=public."+t for t in sorted(SKIP)],"playground"))
        check(db.startswith(b"PGDMP"),"invalid dump")
    # Version and upload keys are immutable. Never mix a newer DB query into the snapshot.
    objects=run(c.helper("api","objects"),encode(meta["objects"]))
    files=run(c.helper("worker","jobs"),encode(meta["jobs"]))
    parts=[db,objects,files]
    summary(meta,parts)
    store(args.archive,box,meta,parts)
    copy,_=unpack(args.archive,box)
    check(meta==copy,"archive verification failed")
    print("Encrypted backup verified",hashlib.sha256(args.archive.read_bytes()).hexdigest())


def restore(args,meta,parts):
    check(args.project.startswith("restore-"),"use a separate restore-* project")
    c=Compose(args)
    active=set(run(c.cmd("ps","--services","--status","running")).decode().split())
    check(active=={"db","minio"},"only empty db and minio must be running")
    run(c.helper("api","empty-api",True))
    run(c.helper("worker","empty-worker",True))
    run(c.helper("api","load-objects",True),encode(meta["objects"])+parts[1])
    run(c.helper("worker","load-jobs",True),parts[2])
    run(c.cmd("exec","-T","db","pg_restore","-U","playground","--single-transaction",
              "--no-acl","--no-owner","-d","playground"),parts[0])
    copy=json.loads(run(c.helper("api","check",True)))
    check(copy==meta,"business rows or object references differ after restoration")
    files=run(c.helper("worker","jobs",True),encode(copy["jobs"]))
    check(sha(files)==sha(parts[2]),"restored job files differ")
    print("All business row, object and checkpoint hashes match. Services remain stopped.")


def main():
    p=argparse.ArgumentParser()
    p.add_argument("mode",choices=["keygen","backup","verify","restore"])
    p.add_argument("--key",required=True,type=Path)
    p.add_argument("--project")
    p.add_argument("--file",type=Path,action="append")
    p.add_argument("--archive",type=Path)
    p.add_argument("--remote")
    p.add_argument("--remote-dir")
    p.add_argument("--identity",type=Path)
    p.add_argument("--known-hosts",type=Path)
    args=p.parse_args()
    if args.mode=="keygen":
        with os.fdopen(os.open(args.key,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600),"wb") as out:
            out.write(AESGCM.generate_key(bit_length=256))
        return
    check(args.archive is not None and (args.mode=="verify" or args.project),"project and archive required")
    box=read_key(args.key)
    if args.mode=="backup":
        return backup(args,box)
    meta,parts=unpack(args.archive,box)
    summary(meta,parts)
    if args.mode=="restore":
        restore(args,meta,parts)


if __name__=="__main__":
    start=time.monotonic()
    try:
        main()
        print(f"Completed in {time.monotonic()-start:.1f}s")
    except (ValueError,RuntimeError) as err:
        print("Snapshot failed:",err,file=sys.stderr)
        raise SystemExit(1)
    except Exception as err:
        print("Snapshot failed:",type(err).__name__,file=sys.stderr)
        raise SystemExit(1)
