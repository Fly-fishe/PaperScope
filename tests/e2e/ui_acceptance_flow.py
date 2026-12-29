"""Browser acceptance flow covering the UI-01..UI-20 manual cases against the running server.

    python tests/e2e/ui_acceptance_flow.py [--base http://127.0.0.1:8011] [--channel chrome]
"""
import argparse
import json
import random
import re
import string
import time
from pathlib import Path

import httpx
from playwright.sync_api import expect, sync_playwright

RESULTS = Path(__file__).with_name("ui_acceptance_results.json")
results = []


def record(cid, desc, ok, detail=""):
    results.append({"id": cid, "desc": desc, "status": "PASS" if ok else "FAIL", "detail": str(detail)[:400]})
    print(("PASS " if ok else "FAIL ") + cid + " " + desc + ("" if ok else " :: " + str(detail)[:200]), flush=True)


def step(cid, desc, fn, page=None, base=None):
    try:
        fn()
        record(cid, desc, True)
    except Exception as e:  # keep going with the next independent section
        record(cid, desc, False, repr(e)[:300])
        if page is not None and base is not None:
            try:
                page.goto(base + "/login")
            except Exception:
                pass


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://127.0.0.1:8011")
    parser.add_argument("--channel", default="chrome")
    args = parser.parse_args()
    base = args.base.rstrip("/")
    rnd = "".join(random.choices(string.ascii_lowercase + string.digits, k=6))
    api = httpx.Client(base_url=base + "/api/v1", timeout=120)
    demo_token = api.post("/auth/login", json=api.get("/auth/demo").json()).json()["token"]
    dh = {"Authorization": "Bearer " + demo_token}
    projects = api.get("/projects", headers=dh).json()
    demo = next((p for p in projects if "检索增强生成" in p["name"]), None) or next(p for p in projects if p["indexed"] >= 10)
    dpid = demo["id"]
    demo_docs = api.get(f"/projects/{dpid}/documents", headers=dh).json()
    pdf_doc = next((d for d in demo_docs if d["file_type"] == "pdf"), None)
    viewer_email = f"uiviewer_{rnd}@example.test"
    api.post("/auth/register", json={"username": f"uiviewer_{rnd}", "email": viewer_email, "password": "password123"})
    outsider_email = f"uiout_{rnd}@example.test"
    api.post("/auth/register", json={"username": f"uiout_{rnd}", "email": outsider_email, "password": "password123"})

    temp_pid = None
    md_path = Path(f"/tmp/ui_upload_{rnd}.md")
    md_path.write_text(f"# UI Upload Note\n\nPublished 2024.\n\n## Abstract\n\nRetrieval augmented generation improves factual accuracy. Unique token {rnd} appears here.\n", encoding="utf-8")
    bad_path = Path(f"/tmp/ui_bad_{rnd}.exe")
    bad_path.write_bytes(b"MZ\x90\x00")

    def demo_login(page):
        page.goto(base + "/login")
        page.get_by_role("button", name="使用演示账号登录").click()
        page.wait_for_url(base + "/", timeout=15000)

    with sync_playwright() as p:
        browser = p.chromium.launch(channel=args.channel, headless=True)
        ctx = browser.new_context(viewport={"width": 1440, "height": 900})
        page = ctx.new_page()
        page.set_default_timeout(20000)
        browser_errors = []
        page.on("pageerror", lambda e: browser_errors.append(str(e)))

        # UI-01 login (wrong password error), demo login, logout
        def ui01():
            page.goto(base + "/login")
            expect(page.get_by_role("button", name="使用演示账号登录")).to_be_visible(timeout=15000)
            page.locator('input[autocomplete="email"]').fill("demo@example.com")
            page.locator('input[autocomplete="current-password"]').fill("wrong-password")
            page.get_by_role("button", name="登录", exact=True).click()
            expect(page.locator(".el-alert").first).to_be_visible(timeout=10000)
            page.get_by_role("button", name="使用演示账号登录").click()
            page.wait_for_url(base + "/", timeout=15000)
            expect(page.get_by_role("heading", name="科研项目工作台")).to_be_visible(timeout=15000)
            page.locator(".topbar .user").click()
            page.get_by_text("退出登录").click()
            page.wait_for_url("**/login**", timeout=10000)
        step("UI-01", "登录页错误密码提示、演示账号登录、退出登录", ui01, page, base)

        # UI-02 create project from projects page
        def ui02():
            nonlocal temp_pid
            demo_login(page)
            page.get_by_role("button", name="新建项目").click()
            dialog = page.locator(".el-dialog:visible")
            dialog.locator("input").first.fill(f"UI 验收项目 {rnd}")
            dialog.get_by_role("button", name="创建").click()
            page.wait_for_url(re.compile(r"/projects/\d+"), timeout=15000)
            temp_pid = int(re.search(r"/projects/(\d+)", page.url).group(1))
            expect(page.get_by_role("heading", name=f"UI 验收项目 {rnd}")).to_be_visible(timeout=15000)
            expect(page.locator(".research-nav.tab").filter(has_text="文献库")).to_be_visible()
        step("UI-02", "新建项目并进入工作区", ui02, page, base)
        if temp_pid:
            api.post(f"/projects/{temp_pid}/members", json={"email": viewer_email, "role": "viewer"}, headers=dh)

        # UI-04 demo library filter
        def ui04():
            page.goto(base + f"/projects/{dpid}/library")
            expect(page.get_by_role("heading", name="文献库")).to_be_visible(timeout=15000)
            expect(page.locator(".el-table__row")).to_have_count(len(demo_docs), timeout=30000)
            page.get_by_placeholder("搜索标题或作者").fill("Lost in the Middle")
            expect(page.locator(".el-table__row")).to_have_count(1, timeout=10000)
            page.get_by_placeholder("搜索标题或作者").fill("")
        step("UI-04", "文献库列表与标题关键词筛选", ui04, page, base)

        # UI-05 upload, duplicate and invalid file
        def ui05():
            page.goto(base + f"/projects/{temp_pid}/library")
            expect(page.get_by_role("heading", name="文献库")).to_be_visible(timeout=15000)
            page.locator('input[type=file]').set_input_files(str(md_path))
            expect(page.locator(".upload .pending")).to_be_visible(timeout=10000)
            page.locator(".upload button", has_text="上传 1 个文件").click()
            expect(page.locator(".el-table__row")).to_have_count(1, timeout=20000)
            expect(page.locator(".el-table__row").first.get_by_text("已索引")).to_be_visible(timeout=60000)
            page.locator('input[type=file]').evaluate("el => el.value = ''")
            page.locator('input[type=file]').set_input_files(str(md_path))
            expect(page.locator(".upload .pending")).to_be_visible(timeout=10000)
            page.locator(".upload button", has_text="上传 1 个文件").click()
            expect(page.locator(".upload .el-alert").first).to_be_visible(timeout=15000)
            page.locator('input[type=file]').evaluate("el => el.value = ''")
            page.locator('input[type=file]').set_input_files(str(bad_path))
            expect(page.locator(".upload .pending")).to_be_visible(timeout=10000)
            page.locator(".upload button", has_text="上传 1 个文件").click()
            expect(page.locator(".upload .el-alert").first).to_be_visible(timeout=15000)
        step("UI-05", "上传 Markdown 并索引完成；重复文件与不支持类型给出错误提示", ui05, page, base)

        # UI-06 reindex and delete via detail drawer
        def ui06():
            page.goto(base + f"/projects/{temp_pid}/library")
            page.locator(".el-table__row").first.click()
            drawer = page.locator(".el-drawer:visible")
            expect(drawer).to_be_visible(timeout=10000)
            drawer.get_by_role("button", name="重新解析索引").click()
            expect(page.locator(".el-message", has_text="重新索引")).to_be_visible(timeout=10000)
            deadline = time.time() + 60
            while time.time() < deadline:
                docs = api.get(f"/projects/{temp_pid}/documents", headers=dh).json()
                if docs and all(d["status"] == "indexed" for d in docs):
                    break
                time.sleep(0.5)
            page.reload()
            page.locator(".el-table__row").first.click()
            drawer = page.locator(".el-drawer:visible")
            expect(drawer).to_be_visible(timeout=10000)
            drawer.get_by_role("button", name="删除").click()
            pop = page.locator(".el-popconfirm:visible").filter(has_text="确认删除").first
            expect(pop).to_be_visible(timeout=10000)
            pop.locator(".el-button--primary").click()
            expect(page.locator(".page > .panel .el-table__row")).to_have_count(0, timeout=20000)
        step("UI-06", "文献详情中重建索引并删除文献", ui06, page, base)

        # UI-07 search with two methods
        def ui07():
            page.goto(base + f"/projects/{dpid}/search")
            page.get_by_placeholder(re.compile("输入问题")).fill("How can the storage footprint of token-level vectors be shrunk?")
            page.get_by_role("button", name="检索", exact=True).click()
            expect(page.locator(".hit").first).to_be_visible(timeout=30000)
            page.locator(".search-modes .el-select").click()
            page.locator(".el-select-dropdown__item:visible").filter(has_text="BM25 全文").first.click()
            page.get_by_role("button", name="检索", exact=True).click()
            expect(page.locator(".hit").first).to_be_visible(timeout=30000)
        step("UI-07", "智能检索页：证据检索与 BM25 检索均展示命中的原文证据", ui07, page, base)

        # UI-08 + UI-10 ask with citations and open original page
        def ui08():
            page.goto(base + f"/projects/{dpid}/ask")
            page.get_by_placeholder(re.compile("例如：")).fill("Does adding more retrieved documents always improve language model performance?")
            page.get_by_role("button", name="提问", exact=True).click()
            expect(page.get_by_text("查看原文页").first).to_be_visible(timeout=60000)
            page.get_by_text("查看原文页").first.click()
            expect(page.locator(".el-dialog:visible").first).to_be_visible(timeout=10000)
            page.wait_for_timeout(800)
            page.keyboard.press("Escape")
        step("UI-08", "证据问答返回带引用回答，点击查看原文页打开原文定位", ui08, page, base)

        # UI-09 abstain on out-of-corpus question
        def ui09():
            page.goto(base + f"/projects/{dpid}/ask")
            page.get_by_role("button", name="新对话").click()
            page.get_by_placeholder(re.compile("例如：")).fill("What is the orbital eccentricity of Halley's comet?")
            page.get_by_role("button", name="提问", exact=True).click()
            expect(page.get_by_text("证据不足，系统没有生成回答")).to_be_visible(timeout=30000)
        step("UI-09", "库外问题显示证据不足且不伪造回答", ui09, page, base)

        # UI-11 feedback and conversation reload
        def ui11():
            page.goto(base + f"/projects/{dpid}/ask")
            page.get_by_role("button", name="新对话").click()
            page.get_by_placeholder(re.compile("例如：")).fill("How does FLARE decide when to retrieve during generation?")
            page.get_by_role("button", name="提问", exact=True).click()
            expect(page.get_by_text("查看原文页").first).to_be_visible(timeout=60000)
            page.locator(".feedback .el-rate__item").last.click()
            expect(page.get_by_text("感谢反馈")).to_be_visible(timeout=10000)
            page.reload()
            conv = page.locator(".history").filter(has_text="How does FLARE decide").first
            expect(conv).to_be_visible(timeout=15000)
            conv.click()
            expect(page.get_by_text("查看原文页").first).to_be_visible(timeout=30000)
        step("UI-11", "回答评分反馈、会话重开后历史消息与引用保留", ui11, page, base)

        # UI-12 compare two papers
        def ui12():
            page.goto(base + f"/projects/{dpid}/compare")
            page.get_by_role("button").filter(has_text="Dense retrievers outperform BM25").first.click()
            page.locator(".el-select").first.click()
            for title in ("Dense Passage Retrieval", "RocketQA"):
                page.locator(".el-select-dropdown__item:visible").filter(has_text=title).first.click()
            page.keyboard.press("Escape")
            page.get_by_role("button", name="开始比较").click()
            expect(page.get_by_text("导出报告").first).to_be_visible(timeout=60000)
        step("UI-12", "观点比较：选择 2 篇文献与主张并展示立场/冲突分析", ui12, page, base)

        # UI-13 review generation
        def ui13():
            page.goto(base + f"/projects/{dpid}/review")
            page.get_by_role("button", name="生成分析与综述").click()
            expect(page.get_by_text("结构化综述草稿")).to_be_visible(timeout=60000)
        step("UI-13", "综述页生成结构化综述草稿", ui13, page, base)

        # UI-14 stats
        def ui14():
            page.goto(base + f"/projects/{dpid}/stats")
            expect(page.get_by_role("heading", name="项目统计")).to_be_visible(timeout=15000)
            expect(page.get_by_text("问答次数")).to_be_visible()
        step("UI-14", "项目统计页展示文献/问答/引用统计", ui14, page, base)

        # UI-15 graph canvas
        def ui15():
            page.goto(base + f"/projects/{dpid}/graph")
            expect(page.locator(".graph-canvas canvas").first).to_be_visible(timeout=30000)
        step("UI-15", "知识图谱页画布渲染（详细交互见 v2_flow / light_fusion_flow）", ui15, page, base)

        # UI-16 wiki page
        def ui16():
            page.goto(base + f"/projects/{dpid}/wiki")
            expect(page.get_by_role("heading", name="Wiki 知识库")).to_be_visible(timeout=15000)
            expect(page.get_by_text(re.compile("修订 \\d+")).first).to_be_visible(timeout=15000)
        step("UI-16", "Wiki 知识库页面渲染（编辑/回链/导出见 v2_flow / light_fusion_flow）", ui16, page, base)

        # UI-18 reader
        def ui18():
            if not pdf_doc:
                raise AssertionError("no pdf document in demo project")
            page.goto(base + f"/projects/{dpid}/reader/{pdf_doc['id']}")
            expect(page.locator(".pdf-surface canvas").first).to_be_visible(timeout=30000)
            page.wait_for_timeout(500)
            content = page.locator(".reader-content")
            size = content.evaluate("el => ({sh: el.scrollHeight, ch: el.clientHeight})")
            if size["sh"] <= size["ch"]:
                raise AssertionError(f"reader content is not scrollable: {size}")
            box = content.bounding_box()
            page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
            page.mouse.wheel(0, 500)
            page.wait_for_timeout(300)
            scroll_top = content.evaluate("el => el.scrollTop")
            if scroll_top <= 0:
                raise AssertionError(f"reader did not scroll on wheel: scrollTop={scroll_top}")
            page.get_by_role("button", name="原文文本").click()
            expect(page.locator(".reader-text")).to_be_visible(timeout=10000)
            content.evaluate("el => el.scrollTo(0, 0)")
            box = content.bounding_box()
            page.mouse.move(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
            page.mouse.wheel(0, 500)
            page.wait_for_timeout(300)
            if content.evaluate("el => el.scrollTop") <= 0:
                raise AssertionError("reader text mode did not scroll on wheel")
        step("UI-18", "阅读器 PDF/文本渲染与上下滚动（翻页/笔记交互见 v2_flow / light_fusion_flow）", ui18, page, base)

        # UI-19 insights and research
        def ui19():
            page.goto(base + f"/projects/{dpid}/insights")
            expect(page.get_by_role("heading", name="研究洞察")).to_be_visible(timeout=15000)
            expect(page.get_by_text("发表时间分布")).to_be_visible(timeout=15000)
            page.goto(base + f"/projects/{dpid}/research")
            expect(page.get_by_role("heading", name="图谱研究助手")).to_be_visible(timeout=15000)
        step("UI-19", "研究洞察与图谱研究助手页面渲染", ui19, page, base)

        # UI-20a viewer permission in UI
        def ui20a():
            if not temp_pid:
                raise AssertionError("temp project missing")
            vctx = browser.new_context(viewport={"width": 1440, "height": 900})
            vp = vctx.new_page()
            vp.goto(base + "/login")
            vp.locator('input[autocomplete="email"]').fill(viewer_email)
            vp.locator('input[autocomplete="current-password"]').fill("password123")
            vp.get_by_role("button", name="登录", exact=True).click()
            vp.wait_for_url(base + "/", timeout=15000)
            vp.goto(base + f"/projects/{temp_pid}/library")
            expect(vp.get_by_role("heading", name="文献库")).to_be_visible(timeout=15000)
            expect(vp.get_by_text("拖拽文件到此处")).to_have_count(0)
            vp.goto(base + f"/projects/{temp_pid}/ask")
            expect(vp.get_by_text("只读成员不能提问")).to_be_visible(timeout=15000)
            vctx.close()
        step("UI-20a", "只读成员界面隐藏上传入口并提示不能提问", ui20a)

        # UI-20b outsider sees no project
        def ui20b():
            octx = browser.new_context(viewport={"width": 1440, "height": 900})
            op = octx.new_page()
            op.goto(base + "/login")
            op.locator('input[autocomplete="email"]').fill(outsider_email)
            op.locator('input[autocomplete="current-password"]').fill("password123")
            op.get_by_role("button", name="登录", exact=True).click()
            op.wait_for_url(base + "/", timeout=15000)
            expect(op.get_by_text("还没有项目")).to_be_visible(timeout=15000)
            octx.close()
        step("UI-20b", "非成员账号看不到任何项目", ui20b)

        # UI-20c mobile 390px pages
        def ui20c():
            mctx = browser.new_context(viewport={"width": 390, "height": 844})
            mp = mctx.new_page()
            mp.goto(base + "/login")
            mp.get_by_role("button", name="使用演示账号登录").click()
            mp.wait_for_url(base + "/", timeout=15000)
            paths = ["/", f"/projects/{dpid}/overview", f"/projects/{dpid}/library", f"/projects/{dpid}/ask",
                     f"/projects/{dpid}/search", f"/projects/{dpid}/compare", f"/projects/{dpid}/review",
                     f"/projects/{dpid}/insights", f"/projects/{dpid}/research", f"/projects/{dpid}/stats",
                     f"/projects/{dpid}/graph", f"/projects/{dpid}/wiki"]
            overflow = []
            for path in paths:
                mp.goto(base + path)
                mp.wait_for_timeout(1500)
                width = mp.evaluate("document.documentElement.scrollWidth")
                if width > 391:
                    overflow.append((path.split("/")[-1], width))
            mp.screenshot(path="/tmp/ui_mobile_390.png")
            mctx.close()
            if overflow:
                raise AssertionError(f"horizontal overflow: {overflow}")
        step("UI-20c", "390px 窄屏下 12 个主要页面无横向溢出", ui20c)

        record("UI-09b", "浏览器运行期间无 pageerror", not browser_errors, browser_errors[:5])
        browser.close()

    # cleanup temp project
    if temp_pid:
        try:
            api.delete(f"/projects/{temp_pid}", headers=dh)
        except Exception:
            pass
    md_path.unlink(missing_ok=True)
    bad_path.unlink(missing_ok=True)
    passed = sum(1 for x in results if x["status"] == "PASS")
    failed = [x for x in results if x["status"] == "FAIL"]
    print(f"\nTOTAL {len(results)} PASS {passed} FAIL {len(failed)}")
    for f in failed:
        print("  FAILED:", f["id"], f["desc"], f["detail"][:200])
    RESULTS.write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")


if __name__ == "__main__":
    main()
