"""Browser walk-through of the demo flow with Playwright, using an installed Edge or Chrome.

    python tests/e2e/ui_flow.py [--base http://localhost:8000] [--shots out_dir] [--channel msedge]

Requires a running server with the demo project imported (scripts/smoke_demo.py does that).
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path
import sys

from playwright.sync_api import expect, sync_playwright


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base", default="http://localhost:8000")
    parser.add_argument("--shots", type=Path, default=Path("tests/e2e/screenshots"))
    parser.add_argument("--channel", default="msedge")
    args = parser.parse_args()
    args.shots.mkdir(parents=True, exist_ok=True)
    errors: list[str] = []

    with sync_playwright() as p:
        browser = p.chromium.launch(channel=args.channel, headless=True)
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.on("pageerror", lambda e: errors.append(str(e)))
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)

        def shot(name: str) -> None:
            page.wait_for_timeout(500)  # let dialog and chart animations settle
            page.screenshot(path=str(args.shots / f"{name}.png"), full_page=False)
            print(f"  ok   {name}")

        page.goto(args.base + "/login")
        page.get_by_role("button", name="使用演示账号登录").click()
        expect(page.get_by_text("科研项目工作台")).to_be_visible()
        shot("01-projects")

        page.get_by_text("检索增强生成（RAG）文献库").first.click()
        page.get_by_role("link",name="文献库",exact=True).click()
        expect(page.locator(".el-table__row")).to_have_count(14, timeout=60_000)
        expect(page.get_by_text("已索引").first).to_be_visible()
        shot("02-library")
        page.locator(".el-table__row").first.click()
        expect(page.get_by_text("索引任务")).to_be_visible()
        shot("03-document-detail")
        page.keyboard.press("Escape")

        page.locator(".tab", has_text="证据问答").click()
        page.get_by_placeholder("例如").fill("Does adding more retrieved documents always improve language model performance?")
        page.get_by_role("button", name="提问").click()
        expect(page.locator(".statement").first).to_be_visible(timeout=60_000)
        page.locator(".statement .marker").nth(1).click()
        expect(page.locator(".evidence.active")).to_have_count(1)
        shot("04-ask-citation")
        page.locator(".evidence.active").get_by_role("button", name="查看原文页").click()
        expect(page.locator(".page-text mark")).not_to_be_empty()
        shot("05-source-page")
        page.keyboard.press("Escape")
        page.get_by_role("tab", name="证据评分").click()
        expect(page.get_by_text("未经校准")).to_be_visible()
        shot("06-confidence")

        page.locator(".tab", has_text="智能检索").click()
        page.get_by_placeholder("输入问题").fill("How can the storage footprint of token-level vectors be shrunk?")
        page.get_by_text("四种方法并排对比").click()
        page.get_by_role("button", name="检索", exact=True).click()
        expect(page.locator(".hit").first).to_be_visible(timeout=30_000)
        shot("07-search")

        page.locator(".tab", has_text="观点比较").click()
        page.get_by_role("button", name="Dense retrievers outperform BM25").click()
        page.locator(".form .el-select").first.click()
        for title in ("Dense Passage Retrieval", "RocketQA", "ColBERTv2", "Large Dual Encoders", "Precise Zero-Shot"):
            page.locator(".el-select-dropdown__item:visible").filter(has_text=re.compile("^" + re.escape(title))).first.click()
        page.keyboard.press("Escape")
        page.get_by_role("button", name="开始比较").click()
        expect(page.locator(".paper").first).to_be_visible(timeout=60_000)
        shot("08-compare")

        page.locator(".tab", has_text="综述与趋势").click()
        page.get_by_role("button", name="生成分析与综述").click()
        expect(page.get_by_text("结构化综述草稿")).to_be_visible(timeout=60_000)
        shot("09-review")
        page.locator(".draft").scroll_into_view_if_needed()
        shot("10-review-draft")

        page.locator(".tab", has_text="项目统计").click()
        expect(page.get_by_text("问答次数")).to_be_visible()
        shot("11-stats")

        page.get_by_role("link", name="实验评价").click()
        expect(page.get_by_text("测试集：基线与改进方法")).to_be_visible(timeout=30_000)
        shot("12-evaluation")
        for name, tab in (("13-eval-answers", "M3 问答"), ("14-eval-stance", "M4 观点"), ("15-eval-topics", "M5 主题")):
            page.get_by_role("tab", name=tab).click()
            page.wait_for_timeout(600)
            shot(name)

        mobile = browser.new_page(viewport={"width": 390, "height": 844})
        mobile.goto(args.base + "/login")
        mobile.get_by_role("button", name="使用演示账号登录").click()
        mobile.wait_for_url(args.base + "/")
        mobile.get_by_text("检索增强生成（RAG）文献库").first.click()
        mobile.locator(".tab", has_text="证据问答").click()
        mobile.wait_for_timeout(800)
        width = mobile.evaluate("document.documentElement.scrollWidth")
        mobile.screenshot(path=str(args.shots / "16-mobile-ask.png"))
        print(f"  {'ok  ' if width <= 390 else 'FAIL'} 16-mobile-ask (page width {width}px)")
        browser.close()

    if errors:
        print("Browser errors:", *errors[:10], sep="\n  ")
        sys.exit(1)
    print("UI flow passed.")


if __name__ == "__main__":
    main()
