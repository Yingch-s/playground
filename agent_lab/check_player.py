"""Browser gestures against published, immutable local examples. No model or accounts needed."""
import argparse
from io import BytesIO
from PIL import Image
from pathlib import Path
from playwright.sync_api import sync_playwright

PATHS = {
    "reef": ([(220,270),(720,270),(720,270)],"两条鱼都恰好吃饱了"),
    "kite": ([(490,440),(490,350),(490,240),(490,130)],"放飞成功"),
    "river": ([(140,270),(140,120),(410,120),(620,120),(820,120),(820,270)],"靠泊成功"),
}
OBSERVER = """
if(window===top){
  window.finishCount=0;
  window.addEventListener("message",e=>{
    if(e.source===document.querySelector("iframe")?.contentWindow && e.origin==="null" &&
       e.data?.channel==="playground-v1" && e.data.type==="complete")window.finishCount++;
  });
}else{
  window.outcomes=[];
  const fill=CanvasRenderingContext2D.prototype.fillText;
  CanvasRenderingContext2D.prototype.fillText=function(text,...rest){
    if(/两条鱼都恰好吃饱了|放飞成功|靠泊成功/.test(text) && !outcomes.includes(text))outcomes.push(text);
    return fill.call(this,text,...rest);
  };
}"""


def perform(page, cdp, game):
    path, expected=PATHS[game]
    canvas=page.frame_locator("iframe").locator("canvas").first
    canvas.wait_for()
    canvas.scroll_into_view_if_needed()
    page.wait_for_timeout(160)
    before=page.evaluate("window.scrollY")
    box=canvas.bounding_box()
    def point(p):
        return {"x":round(box["x"]+box["width"]*p[0]/960),
                "y":round(box["y"]+box["height"]*p[1]/540)}
    coords=list(map(point,path))
    assert all(0 <= pt["x"] < page.viewport_size["width"] and 0 <= pt["y"] < page.viewport_size["height"]
               for pt in coords), (game,coords)
    if game=="reef":
        for pt in coords:
            (page.touchscreen.tap if cdp else page.mouse.click)(**pt)
            page.wait_for_timeout(90)
    elif cdp:
        for i,pt in enumerate(coords):
            cdp.send("Input.dispatchTouchEvent",{"type":"touchMove" if i else "touchStart","touchPoints":[pt]})
            page.wait_for_timeout(75)
        cdp.send("Input.dispatchTouchEvent",{"type":"touchEnd","touchPoints":[]})
    else:
        page.mouse.move(**coords[0])
        page.mouse.down()
        for pt in coords[1:]:
            page.mouse.move(**pt,steps=6)
        page.mouse.up()
    page.wait_for_function("window.finishCount===1",timeout=5000)
    page.locator(".afterPlay").wait_for(timeout=4000)
    assert abs(page.evaluate("window.scrollY")-before)<2,(game,"unexpected scroll")
    frame=next(f for f in page.frames if "/games/" in f.url)
    assert any(expected in t for t in frame.evaluate("outcomes")), (game,"wrong terminal outcome")


def run(browser,site,width,height,touch,images):
    ctx=browser.new_context(viewport={"width":width,"height":height},is_mobile=touch,has_touch=touch)
    ctx.add_init_script(OBSERVER)
    page=ctx.new_page()
    page.set_default_timeout(16000)
    cdp=ctx.new_cdp_session(page) if touch else None
    events=[]
    page.on("request",lambda req:events.append(1) if req.url.endswith("/api/play/events") else None)
    try:
        for game in PATHS:
            page.goto(site+"/play/"+game)
            page.locator(".reactions").wait_for()
            assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")
            for _ in range(10):
                page.wait_for_timeout(120)
                frame=Image.open(BytesIO(page.locator("iframe").screenshot())).convert("RGB")
                if frame.getcolors(200) is None:
                    break
            else:
                raise AssertionError((game,"ready without a rendered game"))
            if images and game=="reef":
                page.screenshot(path=images/f"play-{width}.png")
            perform(page,cdp,game)
            page.get_by_role("button",name="重新开始",exact=True).click()
            page.locator(".afterPlay").wait_for(state="hidden")
            page.frame_locator("iframe").locator("canvas").first.wait_for()
            page.evaluate("window.finishCount=0")
            perform(page,cdp,game)
            print(width,game,"win and replay OK",flush=True)
        page.evaluate("()=>{Element.prototype.requestFullscreen=()=>Promise.reject(new Error('unsupported'))}")
        page.get_by_role("button",name="全屏",exact=True).click()
        page.locator(".stage.large").wait_for()
        page.get_by_role("button",name="退出全屏",exact=True).click()
        page.locator(".stage.large").wait_for(state="hidden")
        page.locator(".afterPlay").click()
        page.wait_for_url(lambda url:url.startswith(site+"/play/") and not url.endswith("/river"))
        page.get_by_role("link",name="返回发现").first.click()
        page.locator(".recentLinks a").first.wait_for()
        def links(selector):
            return page.locator(selector).evaluate_all("nodes => nodes.map(a => a.getAttribute('href'))")

        grid = ".grid .card a"
        catalog = links(grid)
        shortcuts = links(".recentLinks a, .feature a[href^='/play/']")
        assert len(catalog) == len(set(catalog)), "duplicate catalog entries"
        assert set(shortcuts) <= set(catalog), "recent or featured games missing from catalog"
        if page.locator(".featureNext").count():
            page.get_by_role("button",name="下一张",exact=True).click()
            assert links(grid) == catalog, "switching the featured game changed the catalog"
        page.get_by_text("清除本机记录",exact=True).click()
        page.locator(".recent").wait_for(state="hidden")
        assert links(grid) == catalog, "clearing recent history changed the catalog"
        page.get_by_label("排列顺序").select_option("latest")
        page.locator(".catalog h2",has_text="最新发布").wait_for()
        assert sorted(links(grid)) == sorted(catalog), "default and latest must show the same games"
        page.get_by_label("排列顺序").select_option("")
        page.get_by_role("button",name="拖动",exact=True).click()
        page.locator('a[href="/play/river"]').first.click()
        page.locator(".playTip").wait_for()
        page.get_by_role("link",name="返回发现").first.click()
        page.locator('.inputModes button[aria-pressed="true"]',has_text="拖动").wait_for()
        assert not events, "webdriver sessions should not send play metrics"
        print(width,"fallback, next, recent, filters, telemetry exclusion OK",flush=True)
    finally:
        ctx.close()


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--port",type=int,default=3400)
    p.add_argument("--images",type=Path)
    opts=p.parse_args()
    if opts.images: opts.images.mkdir(parents=True,exist_ok=True)
    with sync_playwright() as pw:
        browser=pw.chromium.launch(channel="chrome",headless=True,args=["--no-proxy-server"])
        for w,h in [(390,844),(844,390),(1366,900)]:
            run(browser,f"http://127.0.0.1:{opts.port}",w,h,w<1000,opts.images)
        browser.close()


if __name__=="__main__":
    main()
