"""Compare first and second different public games. Keep the second visit in the same browser context."""
import argparse
import json
from pathlib import Path
from statistics import median
from math import ceil
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright

from bench_play import OBSERVER


def one(context,url):
    page=context.new_page()
    legacy=[]
    def response(r):
        if r.ok and "/games/" in r.url and r.url.endswith("/phaser.min.js"):
            legacy.append(True)
    page.on("response",response)
    page.goto(url,wait_until="domcontentloaded")
    page.wait_for_function("window.playReady>0",timeout=48000)
    timing=page.evaluate("""()=>{
        const entry=performance.getEntriesByType("resource").find(r=>new URL(r.name).pathname.startsWith("/engine/"));
        return {ms:Math.round(window.playReady),bytes:entry?.transferSize,library:entry?.decodedBodySize};
    }""")
    if legacy or timing.get("library")!=1196122:
        raise RuntimeError("Expected a new package with a trusted engine transfer and no legacy fallback")
    page.close()
    return timing


def stats(rows):
    data=sorted(r["ms"] for r in rows)
    return {"n":len(rows),"bytes_median":median(r["bytes"] for r in rows),
            "ready_median_ms":median(data),"ready_p95_ms":data[ceil(len(data)*.95)-1]}


def main():
    p=argparse.ArgumentParser()
    p.add_argument("output",type=Path)
    p.add_argument("--site",default="http://127.0.0.1:3400")
    p.add_argument("--games",nargs=2,required=True)
    p.add_argument("--repeats",type=int,default=10,choices=range(2,51))
    args=p.parse_args()
    if urlsplit(args.site).hostname not in ("127.0.0.1","localhost") or args.games[0]==args.games[1]:
        p.error("use two different local fixtures")
    cold,warm=[],[]
    with sync_playwright() as pw:
        b=pw.chromium.launch(channel="chrome",headless=True,args=["--no-proxy-server"])
        for i in range(args.repeats):
            ctx=b.new_context(viewport={"width":1280,"height":840},service_workers="block")
            ctx.add_init_script(OBSERVER)
            for n,series in enumerate([cold,warm]):
                series.append(one(ctx,args.site.rstrip("/")+"/play/"+args.games[(n+i)%2]))
            ctx.close()
        b.close()
    result={"cold":stats(cold),"warm":stats(warm),"pairs":list(zip(cold,warm))}
    args.output.write_text(json.dumps(result,indent=2)+"\n","utf8")
    print(result["cold"],result["warm"])
    if not all(r["bytes"]>1000000 for r in cold) or any(r["bytes"] for r in warm):
        raise SystemExit(1)


if __name__=="__main__":
    main()
