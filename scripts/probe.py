"""One-shot external readiness check, without accounts, gameplay events or model calls."""
import argparse
import json
import re
import socket
import ssl
import sys
import time
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright


def identity(value):
    url=urlsplit(value)
    if not url.hostname or url.username or url.password or url.path not in ("","/") or url.query or url.fragment:
        raise ValueError("expected a site origin")
    local=url.hostname in ("127.0.0.1","localhost") or url.hostname.endswith(".localhost")
    if url.scheme!="https" and not (local and url.scheme=="http"):
        raise ValueError("HTTPS required outside localhost")
    return url,local


def transport(site,threshold_hours):
    u,local=identity(site)
    addr="127.0.0.1" if local else u.hostname
    port=u.port or (443 if u.scheme=="https" else 80)
    result={}
    try:
        result["dns"]=bool(socket.getaddrinfo(addr,port,type=socket.SOCK_STREAM))
    except OSError:
        return {"dns":False}
    try:
        with socket.create_connection((addr,port),timeout=6) as conn:
            result["connect"]=True
            if u.scheme=="https":
                ctx=ssl.create_default_context()
                with ctx.wrap_socket(conn,server_hostname=u.hostname) as tls:
                    left=ssl.cert_time_to_seconds(tls.getpeercert()["notAfter"])-time.time()
                    result["certificate_hours"]=round(left/3600,1)
                    result["tls_valid"]=True
                    result["renewal_due"]=left<threshold_hours*3600
    except (OSError,ValueError) as exc:
        result["failure"]=type(exc).__name__
    return result


def visit(browser,site,games,slug,simulate=False):
    checks={k:False for k in ("home","page","manifest","entry","script","engine","ready")}
    ctx=browser.new_context(viewport={"width":1180,"height":780},service_workers="block")
    page=ctx.new_page()
    page.set_default_timeout(25000)
    start=time.monotonic()
    timing={}
    def match(k):
        checks[k]=True
        timing.setdefault(k,round(1000*(time.monotonic()-start)))
    page.add_init_script("""(()=>{
        if(self!==top)return;
        window.__probeReady=false;
        window.addEventListener("message",e=>{
          const frame=document.querySelector("iframe[sandbox]");
          if(e.origin==="null"&&frame&&frame.contentWindow===e.source&&e.data?.channel==="playground-v1"
             &&e.data.type==="ready")window.__probeReady=true;
        });
    })()""")
    def on_response(r):
        if not r.ok or not r.url.startswith(games+"/"):
            return
        path=urlsplit(r.url).path
        if path.startswith("/engine/") and path.endswith(".js"):
            match("engine")
        if not path.startswith("/games/"+slug+"/"):
            return
        name=path.rsplit("/",1)[-1]
        k={"index.html":"entry","manifest.json":"manifest","game.js":"script","phaser.min.js":"engine"}.get(name)
        if k:
            match(k)
    page.on("response",on_response)
    try:
        if simulate:
            page.route(games+"/**",lambda route:route.abort("connectionfailed"))
        home=page.goto(site+"/",wait_until="domcontentloaded")
        if home and home.ok and page.locator('a[href^="/play/"]').count():
            match("home")
        target=page.goto(site+"/play/"+slug,wait_until="domcontentloaded")
        if target and target.ok:
            match("page")
        page.wait_for_function("window.__probeReady||!!document.querySelector('.stage [role=alert]')",timeout=48000)
        if page.evaluate("window.__probeReady") and page.frame_locator("iframe[sandbox]").locator("canvas").first.is_visible():
            match("ready")
    except Exception as e:
        checks["browser_error"]=type(e).__name__
    finally:
        ctx.close()
    failures=[k for k,ok in checks.items() if ok is not True]
    return {"ok":not failures,"failed":failures,"checks":checks,"ms_since_open":timing}


def main():
    p=argparse.ArgumentParser()
    p.add_argument("--site",required=True)
    p.add_argument("--games",required=True)
    p.add_argument("--game",default="sky-mail")
    p.add_argument("--warn-hours",type=int,default=36)
    p.add_argument("--chrome",action="store_true")
    p.add_argument("--simulate-resource-outage",action="store_true")
    args=p.parse_args()
    site,games=args.site.rstrip("/"),args.games.rstrip("/")
    if site==games or not re.fullmatch("[a-z0-9-]{1,64}",args.game):
        p.error("expected two different origins and one public game ID")
    checks={k:transport(v,args.warn_hours) for k,v in [("site",site),("games",games)]}
    with sync_playwright() as pw:
        b=pw.chromium.launch(channel="chrome" if args.chrome else None,headless=True,args=["--no-proxy-server"])
        report=visit(b,site,games,args.game,args.simulate_resource_outage)
        b.close()
    report["network"]=checks
    report["simulation"]=args.simulate_resource_outage
    for label,state in checks.items():
        if not state.get("dns") or not state.get("connect") or state.get("failure") or state.get("renewal_due"):
            report["ok"]=False
            report["failed"].append(label+"-network")
    print(json.dumps(report,ensure_ascii=False,indent=2))
    return 0 if report["ok"] and not args.simulate_resource_outage else 1


if __name__=="__main__":
    sys.exit(main())
