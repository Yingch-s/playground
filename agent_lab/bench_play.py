"""Optional local-only browser measurement for archived released versions in a Compose installation."""
import argparse
import json
from pathlib import Path
from urllib.parse import urlsplit

from playwright.sync_api import sync_playwright, Error

GAMES={"sky-mail":"1df5783f1ed761830613","game-09c5c15dc9584bc5af8292c323c37ccb":"8ba9ec61a0867940cec1",
       "game-ac6e9462279c4c57884f9e36449c5ce0":"dd898e98111ce142b98c",
       "game-536633e2702f4dc298172d316d04d2a1":"8c9250a091cec1bfd5a5"}
OBSERVER="""if (window === top) {
  addEventListener('message', e => {
    const game = document.querySelector('iframe');
    if (game && game.contentWindow===e.source && e.origin==='null' &&
        e.data?.channel==='playground-v1' && e.data?.type==='ready' && !window.playReady) {
      window.playReady=performance.now();
    }
  });
}"""


def attempt(browser,port,game,phone):
    version=GAMES[game]
    profile="mobile" if phone else "desktop"
    context=browser.new_context(viewport={"width":390,"height":844} if phone else {"width":1440,"height":900},
                                is_mobile=phone,has_touch=phone,service_workers="block")
    context.add_init_script(OBSERVER)
    files=set()
    def received(response):
        parsed=urlsplit(response.url)
        prefix=f"/games/{game}/{version}/"
        if parsed.hostname=="games.localhost" and response.status==200 and parsed.path.startswith(prefix):
            files.add(parsed.path[len(prefix):])
    context.on("response",received)
    ready=None
    try:
        page=context.new_page()
        page.set_default_timeout(16500)
        response=page.goto(f"http://127.0.0.1:{port}/play/{game}",wait_until="commit")
        if response.ok:
            page.wait_for_function("window.playReady > 0")
            if {"index.html","game.js","manifest.json"}.issubset(files):
                ready=round(page.evaluate("window.playReady"))
    except Error:
        pass
    finally:
        context.close()
    return {"profile":profile,"version":version,"ms":ready}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output",type=Path)
    parser.add_argument("--port",type=int,default=3400)
    parser.add_argument("--repeats",type=int,default=5,choices=range(1,11))
    parser.add_argument("--all",action="store_true",help="Also visit every archived example beyond the original four")
    parser.add_argument("--check",action="store_true",help="Exit with failure if any page never became playable")
    args=parser.parse_args()
    if args.all:
        for path in sorted((Path(__file__).resolve().parents[1]/"api"/"examples").glob("*/manifest.json")):
            manifest=json.loads(path.read_bytes())
            GAMES[manifest["game"]]=manifest["version"]
    results=[]
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel="chrome",headless=True)
        for i in range(args.repeats):
            games=list(GAMES)
            for game in games[i%len(games):]+games[:i%len(games)]:
                for phone in (i%2==1,i%2==0):
                    results.append(attempt(browser,args.port,game,phone))
                    print(results[-1],flush=True)
        browser.close()
    args.output.write_text(json.dumps(results,indent=2)+"\n",encoding="utf8")
    if args.check and any(row["ms"] is None for row in results):
        raise SystemExit("A game did not load its expected files and ready event")


if __name__=="__main__":
    main()
