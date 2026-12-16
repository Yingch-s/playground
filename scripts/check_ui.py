"""End-to-end checks for a disposable local Compose stack with no model key."""
import argparse
from io import BytesIO
import re
import secrets
import subprocess

from PIL import Image
from playwright.sync_api import expect, sync_playwright


def local_site(project):
    def docker(*args):
        return subprocess.check_output(["docker","compose","-p",project,*args],text=True).strip()
    if not project.endswith("-ci"):
        raise SystemExit("Use an isolated project name ending in -ci. This test creates accounts.")
    endpoint = docker("port","web","3000")
    if not endpoint.startswith("127.0.0.1:") or not endpoint[10:].isdigit():
        raise SystemExit("Expected a loopback-only web port.")
    docker("exec","-T","worker","python","-c",
           "import os,sys; sys.exit(int(any(os.getenv(k) for k in "
           "('PLAYGROUND_MODEL_API_KEY','PLAYGROUND_MODEL_BASE_URL','PLAYGROUND_MODEL'))))")
    return "http://"+endpoint


def check_copy(page):
    copy = "\n".join([page.title(),page.locator("body").inner_text(),
        *page.locator("[placeholder]:visible").evaluate_all("nodes=>nodes.map(n=>n.placeholder)")])
    for phrase in ("演示","专用测试","预占","请检查密钥","固定回包","manifest.json","模型费用",
                   "tokens","画布坐标","This page could not be found","调试信息"):
        assert phrase not in copy, f"unexpected wording: {phrase}"
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth+1")


def early_actions(browser, site):
    # Keep the first document server-rendered. Its controls must work even when
    # the application scripts arrive after the visitor's first interaction.
    for button, intent, expected in (
        ("登录","login","欢迎来到 Playground"),
        ("开始创作","create","登录后即可进入创作工作室"),
        ("创作","create","登录后即可进入创作工作室"),
        ("作品","library","登录后即可查看你的作品")
    ):
        page = browser.new_page(locale="zh-CN")
        def initial_html(route):
            response = route.fetch()
            # Apply to this document only. Aborting static resources in WebKit
            # can keep those scripts blocked after a successful navigation.
            route.fulfill(response=response, headers={**response.headers,
                "content-security-policy":"script-src 'none'"})
        page.route(site+"/",initial_html,times=1)
        page.goto(site)
        with page.expect_request(site+"/?auth="+intent,timeout=8000):
            page.get_by_role("button",name=button,exact=True).first.click()
        expect(page.locator("dialog[open]")).to_contain_text(expected,timeout=10000)
        page.close()
    print("Login, create and library navigation before hydration OK")


def public_links(page, site):
    page.goto(site+"/s#short")
    expect(page.get_by_role("heading")).to_contain_text("链接不完整")
    expect(page.locator('meta[name="robots"]')).to_have_attribute("content",re.compile("noindex"))
    expect(page.locator('meta[property="og:image"]')).to_have_count(0)
    check_copy(page)
    page.get_by_role("link",name="返回发现").click()
    page.wait_for_url(site+"/")

    # Only this tab loses the first request. The next attempt should recover
    # without a reload, a login, or any changes to the stored game package.
    page.route("**/manifest.json",lambda route:route.abort("internetdisconnected"),times=1)
    page.goto(site+"/play/sky-mail")
    failure = page.locator(".over[role=alert]")
    expect(failure).to_contain_text("游戏加载失败")
    check_copy(page)
    failure.get_by_role("button",name="重试",exact=True).click()
    expect(page.locator(".reactions")).to_be_visible(timeout=24000)
    expect(page.frame_locator("iframe").locator("canvas").first).to_be_visible()
    image = page.locator('meta[property="og:image"]').get_attribute("content")
    assert image and "/covers/sky-mail/" in image
    response = page.request.get(image)
    assert response.ok and response.headers["content-type"] == "image/png"
    with Image.open(BytesIO(response.body())) as preview:
        assert preview.format == "PNG" and preview.size == (1200,630)
        preview.verify()
    check_copy(page)


def run(browser, site, width):
    phone = width < 600
    context = browser.new_context(locale="zh-CN",viewport={"width":width,"height":840},
                                  has_touch=phone,is_mobile=phone)
    page = context.new_page()
    page.set_default_timeout(12000)
    dialog = page.locator("dialog[open]")
    def click(label,root=page):
        root.get_by_role("button",name=label,exact=True).first.click()
    def enter(email,password,register=False):
        if not dialog.count():
            click("登录")
        if register:
            click("注册",dialog)
            check_copy(page)
            dialog.locator("[name=nickname]").fill("潮汐旅人")
        dialog.locator("[name=email]").fill(email)
        dialog.locator("[name=password]").fill(password)
        dialog.locator("button[type=submit]").click()
        expect(dialog).to_have_count(0)
        page.get_by_role("button",name="个人账户").wait_for()
    def out():
        click("个人账户")
        click("退出登录")
        page.get_by_role("button",name="登录",exact=True).first.wait_for()

    email = "ui-"+secrets.token_hex(10)+"@example.com"
    password = secrets.token_urlsafe(20)
    new_password = secrets.token_urlsafe(22)
    try:
        public_links(page,site)
        page.goto(site+"/missing-page")
        page.get_by_text("找不到这个页面",exact=False).first.wait_for()
        check_copy(page)
        page.goto(site)
        page.locator(".grid .heart").first.click()
        expect(page.locator(".grid .liked")).to_have_count(1)
        enter(email,password,True)
        expect(page.locator(".grid .liked")).to_have_count(0)
        tab = context.new_page()
        tab.goto(site)
        click("个人账户",tab)
        click("个人账户")
        click("账号设置")
        dialog.locator("[name=author]").fill("蓝色海岸")
        click("保存修改",dialog)
        expect(tab.locator(".accountMenu strong")).to_have_text("蓝色海岸")
        tab.close()
        click("个人账户")
        click("账号设置")
        click("账号安全",dialog)
        dialog.locator("[name=current_password]").fill(password)
        dialog.locator("[name=new_password]").fill(new_password)
        dialog.locator("[name=confirm_password]").fill(new_password)
        click("修改密码",dialog)
        expect(dialog.get_by_role("status")).to_contain_text("密码已更新")
        click("关闭",dialog)
        out()
        expect(page.locator(".grid .liked")).to_have_count(1)
        page.goto(site+"/create?library=1")
        expect(dialog).to_contain_text("查看你的作品")
        enter(email,new_password)
        page.wait_for_url(site+"/create?library=1")
        check_copy(page)

        if phone:
            page.get_by_role("link",name="创作",exact=True).click()
        else:
            click("开始创作")
        page.wait_for_url(lambda url:url.rstrip("?")==site+"/create")
        prompt = page.get_by_label("游戏创意")
        prompt.fill("点亮一颗星星即可得分")
        expect(page.locator(".draftNotice")).to_contain_text("文字已保存到账号")
        page.reload()
        expect(prompt).to_have_value("点亮一颗星星即可得分")
        check_copy(page)
        # The real local worker is intentionally unconfigured. It must release
        # the credit and show an actionable error without provider diagnostics.
        click("生成游戏")
        page.wait_for_url("**/create?job=*")
        for attempt in range(2):
            expect(page.locator(".waiting h3")).to_have_text("生成失败",timeout=40000)
            expect(page.locator(".creditStamp")).to_contain_text("已退回 1 次")
            check_copy(page)
            if attempt == 0:
                old_url = page.url
                click("重新生成")
                page.wait_for_url(lambda url:url != old_url and "?job=" in url)
        print(width,"link privacy, resource retry, account settings, tab sync, private lists, autosave, failure and retry OK")
    finally:
        context.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project",required=True)
    options = parser.parse_args()
    site = local_site(options.project)
    with sync_playwright() as pw:
        with pw.chromium.launch(channel="chrome",headless=True,args=["--no-proxy-server"]) as browser:
            early_actions(browser,site)
            for size in (390,1366):
                run(browser,site,size)
