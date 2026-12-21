"""Local interactive regression for PaperScope 2.0 against the running demo service."""

import argparse
from pathlib import Path
import time
import httpx
from playwright.sync_api import sync_playwright, expect


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://127.0.0.1:8011")
    parser.add_argument("--channel", default="chrome")
    parser.add_argument("--shots", type=Path, default=Path("tests/e2e/screenshots/v2"))
    args = parser.parse_args()
    args.shots.mkdir(parents=True, exist_ok=True)
    client = httpx.Client(base_url=args.base + "/api/v1")
    token = client.post("/auth/login", json={"email": "demo@example.com", "password": "demo12345"}).json()["token"]
    client.headers["Authorization"] = "Bearer " + token
    pid = client.get("/projects").json()[0]["id"]
    path = f"/projects/{pid}"
    graph = client.get(path + "/graph").json()
    paper = next(n for n in graph["nodes"] if n["kind"] == "paper")
    errors = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel=args.channel, headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 950})
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.goto(args.base + "/login")
        page.get_by_role("button", name="使用演示账号登录").click()
        page.wait_for_url(args.base + "/")
        page.goto(args.base + path + "/overview")
        expect(page.get_by_role("heading", name="知识网络")).to_be_visible()
        page.wait_for_timeout(900)
        page.screenshot(path=str(args.shots / "01-overview.png"))
        print("overview passed")
        page.get_by_role("link", name="知识图谱", exact=True).click()
        page.get_by_role("button",name="☷ 筛选").click()
        expect(page.locator(".graph-count")).to_contain_text("节点")
        page.get_by_role("button",name="☷ 筛选").click()
        expect(page.locator(".graph-canvas canvas").first).to_be_visible()
        page.wait_for_timeout(1000)
        page.screenshot(path=str(args.shots / "02-graph.png"))
        print("graph passed")
        page.goto(args.base + path + "/graph?focus=" + str(paper["id"]))
        expect(page.locator(".graph-inspector h2").first).to_contain_text(paper["title"])
        page.wait_for_timeout(500)
        page.screenshot(path=str(args.shots / "03-graph-focus.png"))
        page.get_by_role("button", name="打开 Wiki").click()
        expect(page.locator(".wiki-document h1")).to_contain_text(paper["title"])
        page.wait_for_timeout(600)
        page.screenshot(path=str(args.shots / "04-wiki.png"))
        print("graph to wiki passed")
        expect(page.locator(".wiki-markdown a").first).to_be_visible()
        page.locator(".wiki-markdown a").first.click()
        expect(page.locator(".wiki-document h1")).not_to_have_text(paper["title"])
        page.goto(args.base + path + "/wiki/" + str(paper["wiki_id"]))
        expect(page.locator(".wiki-document h1")).to_have_text(paper["title"])
        with page.expect_download() as download:
            page.get_by_role("button", name="Obsidian 导出").click()
        assert download.value.suggested_filename.endswith(".zip")
        print("Wiki backlink/navigation and Obsidian export passed")
        page.get_by_role("button", name="阅读原论文").click()
        expect(page.get_by_role("button",name="PDF",exact=True)).to_be_visible(timeout=45000)
        expect(page.locator(".pdf-surface canvas")).to_be_visible()
        page.wait_for_timeout(1300)
        assert page.locator(".pdf-surface canvas").evaluate("(c)=>c.width") > 300
        page.screenshot(path=str(args.shots / "05-reader.png"))
        print("PDF reader passed")
        page.get_by_role("button", name="原文文本").click()
        page.locator(".reader-notes textarea").fill("E2E reader note " + str(time.time()))
        page.get_by_role("button", name="保存笔记").click()
        expect(page.locator(".reader-note").first).to_contain_text("E2E reader note")
        print("reader note passed")
        notes = client.get(path + "/reader/" + str(paper["document_id"])).json()["notes"]
        for note in notes:
            if note["body"].startswith("E2E reader note "):
                client.delete(path + "/reader/" + str(paper["document_id"]) + "/notes/" + str(note["id"]))
        page.goto(args.base + path + "/research?docs=" + str(paper["document_id"]))
        page.get_by_placeholder("这些方法有什么区别？哪些论文提供相关实验依据？").fill(
            "What is the main contribution of this paper?"
        )
        page.get_by_role("button", name="只检索").click()
        expect(page.get_by_text("检索到", exact=False)).to_be_visible(timeout=45000)
        page.screenshot(path=str(args.shots / "06-research.png"))
        print("graph search passed")
        page.get_by_role("button", name="主张条件分析").click()
        page.get_by_role("button", name="比较条件").click()
        expect(page.get_by_role("heading", name="关键信息不足")).to_be_visible()
        print("condition check passed")
        page.goto(args.base + path + "/insights?docs=" + str(paper["document_id"]))
        expect(page.locator(".matrix-table")).to_be_visible(timeout=20000)
        page.screenshot(path=str(args.shots / "07-insights.png"))
        print("insights matrix passed")
        mobile = browser.new_page(viewport={"width": 390, "height": 844})
        mobile.goto(args.base + "/login")
        mobile.get_by_role("button", name="使用演示账号登录").click()
        mobile.wait_for_url(args.base + "/")
        mobile.goto(args.base + path + "/graph")
        expect(mobile.locator(".graph-canvas")).to_be_visible()
        mobile.wait_for_timeout(500)
        width = mobile.evaluate("document.documentElement.scrollWidth")
        mobile.screenshot(path=str(args.shots / "08-mobile-graph.png"))
        assert width <= 390, width
        browser.close()
    assert not errors, errors
    print("v2 end-to-end flow passed")


if __name__ == "__main__":
    main()
