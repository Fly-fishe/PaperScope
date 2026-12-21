"""Light atlas, PDF reader and search→review→Wiki→search E2E, using a disposable fixture."""

import argparse
import time
from pathlib import Path
import httpx
from playwright.sync_api import sync_playwright, expect


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://127.0.0.1:8011")
    parser.add_argument("--channel", default="chrome")
    parser.add_argument("--shots", type=Path, default=Path("tests/e2e/screenshots/light"))
    args = parser.parse_args()
    args.shots.mkdir(parents=True, exist_ok=True)
    c = httpx.Client(base_url=args.base + "/api/v1", timeout=60)
    c.headers["Authorization"] = (
        "Bearer " + c.post("/auth/login", json={"email": "demo@example.com", "password": "demo12345"}).json()["token"]
    )
    demo = next(p for p in c.get("/projects").json() if p["indexed"] >= 10)
    base = f"/projects/{demo['id']}"
    g = c.get(base + "/graph").json()
    paper = next(n for n in g["nodes"] if n["kind"] == "paper" and "Lost in the Middle" in n["title"])
    topic = next(n for n in g["nodes"] if n["kind"] == "topic" and "dense" in n["title"].lower())
    test = None
    errors = []
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel=args.channel, headless=True)
            page = browser.new_page(viewport={"width": 1600, "height": 950})
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto(args.base + "/login")
            page.get_by_role("button", name="使用演示账号登录").click()
            page.wait_for_url(args.base + "/")
            page.goto(args.base + base + "/graph")
            expect(page.locator(".graph-canvas canvas").first).to_be_visible(timeout=20000)
            page.wait_for_timeout(800)
            page.screenshot(path=str(args.shots / "01-light-graph.png"))
            assert page.locator(".network-minimap").is_visible()
            page.goto(args.base + base + f"/graph?focus={topic['id']}")
            expect(page.locator(".graph-wiki-markdown")).to_be_visible(timeout=20000)
            page.wait_for_timeout(500)
            page.screenshot(path=str(args.shots / "02-wiki-split.png"))
            page.goto(args.base + base + f"/reader/{paper['document_id']}")
            expect(page.locator(".pdf-surface canvas")).to_be_visible(timeout=20000)
            page.wait_for_timeout(1200)
            assert page.locator(".pdf-surface canvas").evaluate("(c)=>c.width") > 300
            expect(page.locator(".page-thumbnail").first).to_be_visible(timeout=20000)
            page.screenshot(path=str(args.shots / "03-reader.png"))
            page.goto(args.base + base + "/search?q=Dense%20retrieval")
            expect(page.locator(".wiki-hit-title").first).to_be_visible(timeout=30000)
            expect(page.locator(".search-hit").first).to_be_visible()
            page.screenshot(path=str(args.shots / "04-fusion-search.png"))
            print("Demo light graph, inline Wiki, PDF thumbnails and fused search passed.")
            # All writes to a synthetic project, removed by its own ID after the test.
            test = c.post(
                "/projects",
                json={
                    "name": "TEMP integration fixture " + str(int(time.time())),
                    "description": "Synthetic e2e data; not research evidence.",
                },
            ).json()["id"]
            testbase = f"/projects/{test}"
            upload = c.post(
                testbase + "/documents",
                files={
                    "files": (
                        "fixture.md",
                        b"# Fusion fixture paper\n\n## Abstract\n\nUnified retrieval uses the unique fusionloopmarker to find original evidence. The text is a synthetic engineering test.",
                        "text/markdown",
                    )
                },
            )
            upload.raise_for_status()
            for _ in range(45):
                docs = c.get(testbase + "/documents").json()
                if docs and docs[0]["status"] == "indexed":
                    break
                time.sleep(1)
            else:
                raise AssertionError("Fixture did not index")
            wiki = c.post(
                testbase + "/wiki/pages",
                json={
                    "title": "Fusion fixture topic",
                    "kind": "topic",
                    "description": "fusionloopmarker synthetic note",
                },
            ).json()
            page.goto(args.base + testbase + "/search?q=fusionloopmarker")
            expect(page.locator(".search-hit").first).to_be_visible(timeout=30000)
            page.get_by_role("button", name="补充 Wiki").first.click()
            expect(page.get_by_role("dialog", name="将原文证据补充到 Wiki")).to_be_visible()
            dlg = page.get_by_role("dialog", name="将原文证据补充到 Wiki")
            dlg.locator("textarea").fill("integrationreviewmarker")
            dlg.get_by_role("button", name="提交更新建议").click()
            expect(page.get_by_role("button", name="审核并更新")).to_be_visible(timeout=15000)
            page.get_by_role("button", name="审核并更新").click()
            expect(page.get_by_role("button", name="审核并更新")).to_have_count(0, timeout=15000)
            page.goto(args.base + testbase + "/search?q=integrationreviewmarker")
            expect(page.get_by_role("button", name="Fusion fixture topic")).to_be_visible(timeout=20000)
            expect(page.get_by_text("已核验关联证据").first).to_be_visible()
            page.screenshot(path=str(args.shots / "05-update-loop.png"))
            assert c.get(testbase + f"/wiki/pages/{wiki['id']}").json()["revision"] == wiki["revision"] + 1
            print("Browser closed loop: search → propose → approve → reindex → search passed.")
            mobile = browser.new_page(viewport={"width": 390, "height": 844})
            mobile.goto(args.base + "/login")
            mobile.get_by_role("button", name="使用演示账号登录").click()
            mobile.wait_for_url(args.base + "/")
            mobile.goto(args.base + base + "/graph")
            expect(mobile.locator(".graph-canvas")).to_be_visible(timeout=20000)
            assert mobile.evaluate("document.documentElement.scrollWidth") <= 390
            mobile.screenshot(path=str(args.shots / "06-mobile.png"))
            browser.close()
        assert not errors, errors
    finally:
        if test is not None:
            result = c.delete(f"/projects/{test}")
            print("Disposable test project cleanup:", result.status_code)
            result.raise_for_status()
    print("Light fusion end-to-end passed")


if __name__ == "__main__":
    main()
