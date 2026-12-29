"""Chinese/English language toggle checks over the running web UI (Playwright + Chrome).

    python tests/e2e/i18n_flow.py [--base http://127.0.0.1:8011] [--channel chrome]

Covers: default Chinese UI, EN toggle on the login page, persistence across reloads,
live switching inside a project workspace, all project routes in English, Element Plus
built-in texts, dialogs / message boxes / popconfirms / toasts, and 390px layout.
"""
import argparse
import json
import re
from pathlib import Path

import httpx
from playwright.sync_api import expect, sync_playwright

RESULTS = Path(__file__).with_name("i18n_results.json")
results = []
CJK = re.compile(r"[\u4e00-\u9fff]")


def record(cid, desc, ok, detail=""):
    results.append({"id": cid, "desc": desc, "status": "PASS" if ok else "FAIL", "detail": str(detail)[:500]})
    print(("PASS " if ok else "FAIL ") + cid + " " + desc + ("" if ok else " :: " + str(detail)[:300]), flush=True)


CHROME_JS = r"""
(selectors) => {
  const vis = (el) => {
    const r = el.getBoundingClientRect();
    if (r.width <= 0 || r.height <= 0) return false;
    const cs = getComputedStyle(el);
    return cs.display !== 'none' && cs.visibility !== 'hidden' && Number(cs.opacity) > 0;
  };
  const out = [];
  const add = (text, src) => {
    const t = (text || '').replace(/\s+/g, ' ').trim();
    if (t && /[\u4e00-\u9fff]/.test(t)) out.push(src + ': ' + t.slice(0, 180));
  };
  const roots = [...document.querySelectorAll(selectors.join(','))].filter(vis);
  for (const root of roots) {
    if (root.matches('input, textarea')) {
      add(root.getAttribute('placeholder'), 'placeholder');
      continue;
    }
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    while (walker.nextNode()) {
      const node = walker.currentNode;
      const el = node.parentElement;
      if (!el || !vis(el)) continue;
      add(node.textContent, root.className ? '.' + String(root.className).split(' ')[0] : root.tagName.toLowerCase());
    }
    for (const attr of ['placeholder', 'title', 'aria-label']) {
      for (const el of [root, ...root.querySelectorAll('[' + attr + ']')].filter(vis)) {
        add(el.getAttribute(attr), attr);
      }
    }
  }
  return [...new Set(out)];
}
"""

CHROME_SELECTORS = [
    '.research-header', '.research-sidebar', '.topbar', '.page-head', '.view-heading',
    '.work-tabs', '.el-button', '.el-form-item__label', '.el-dialog', '.el-drawer',
    '.el-message-box', '.el-popconfirm', '.el-popper', 'th', '.el-tabs__item',
    '.el-empty', 'input', 'textarea', '[title]', '[aria-label]', '.section-head',
]


def chrome_leftovers(page, allowed):
    raw = page.evaluate(CHROME_JS, CHROME_SELECTORS)
    left = []
    for item in raw:
        text = item
        for ok in allowed:
            if ok:
                text = text.replace(ok, '')
        if CJK.search(text):
            left.append(item)
    return left


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://127.0.0.1:8011")
    parser.add_argument("--channel", default="chrome")
    args = parser.parse_args()
    base = args.base.rstrip("/")

    api = httpx.Client(base_url=base + "/api/v1", timeout=120)
    token = api.post("/auth/login", json=api.get("/auth/demo").json()).json()["token"]
    headers = {"Authorization": "Bearer " + token}
    projects = api.get("/projects", headers=headers).json()
    demo = next((p for p in projects if "检索增强生成" in p["name"]), None) or next(p for p in projects if p["indexed"] >= 10)
    dpid = demo["id"]
    docs = api.get(f"/projects/{dpid}/documents", headers=headers).json()
    pdf_doc = next((d for d in docs if d["file_type"] == "pdf"), None)
    allowed = [demo["name"], demo.get("description") or ""]

    with sync_playwright() as p:
        browser = p.chromium.launch(channel=args.channel, headless=True)
        ctx = browser.new_context(viewport={"width": 1440, "height": 900})
        page = ctx.new_page()
        page.set_default_timeout(20000)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))

        def zh_btn():
            return page.locator(".locale-switch button").nth(0)

        def en_btn():
            return page.locator(".locale-switch button").nth(1)

        # I18N-01 default Chinese login page + switch to English + persistence
        try:
            page.goto(base + "/login")
            expect(page.get_by_role("button", name="使用演示账号登录")).to_be_visible(timeout=15000)
            assert page.evaluate("document.documentElement.lang") == "zh-CN"
            assert "科研文献证据问答" in page.title()
            assert zh_btn().get_attribute("class").find("active") >= 0
            expect(page.locator(".el-tabs__item").filter(has_text="登录")).to_be_visible()
            en_btn().click()
            expect(page.get_by_role("button", name="Sign in with demo account")).to_be_visible()
            expect(page.get_by_role("heading", name=re.compile("Let research knowledge"))).to_be_visible()
            assert page.evaluate("document.documentElement.lang") == "en"
            assert "Research Evidence Workbench" in page.title()
            leftovers = chrome_leftovers(page, [])
            assert not leftovers, f"en leftover Chinese: {leftovers}"
            page.reload()
            expect(page.get_by_role("button", name="Sign in with demo account")).to_be_visible(timeout=15000)
            assert page.evaluate("localStorage.getItem('ps.locale')") == "en"
            record("I18N-01", "Default Chinese login, switch to English, and persist after reload", True)
        except Exception as e:
            record("I18N-01", "Default Chinese login, switch to English, and persist after reload", False, repr(e))

        # I18N-02 English login and projects page
        try:
            page.get_by_role("button", name="Sign in with demo account").click()
            page.wait_for_url(base + "/", timeout=15000)
            expect(page.get_by_role("heading", name="Research projects")).to_be_visible(timeout=15000)
            expect(page.get_by_text("PaperScope · Research workbench")).to_be_visible()
            expect(page.locator(".topbar").get_by_text("Evaluation")).to_be_visible()
            expect(page.locator(".cards .el-tag").first).to_have_text(re.compile("Owner|Editor|Viewer"))
            page.locator(".topbar .user").click()
            expect(page.get_by_role("menuitem", name="Sign out")).to_be_visible()
            page.keyboard.press("Escape")
            leftovers = chrome_leftovers(page, allowed)
            assert not leftovers, f"projects page leftover Chinese: {leftovers}"
            record("I18N-02", "English login and projects page (header, role tags, account menu)", True)
        except Exception as e:
            record("I18N-02", "English login and projects page (header, role tags, account menu)", False, repr(e))

        # I18N-03 live switching inside a project workspace (no reload)
        try:
            page.goto(f"{base}/projects/{dpid}/overview")
            expect(page.locator(".research-sidebar")).to_contain_text("Research overview", timeout=15000)
            expect(page.locator(".research-header")).to_contain_text("Search papers, knowledge, commands")
            expect(page.locator(".work-tabs")).to_contain_text("Research overview")
            zh_btn().click()
            expect(page.locator(".research-sidebar")).to_contain_text("研究概览")
            expect(page.locator(".research-header")).to_contain_text("搜索文献、知识、命令")
            expect(page.locator(".work-tabs")).to_contain_text("研究概览")
            expect(page.get_by_text("你的科研工作台")).to_be_visible()
            en_btn().click()
            expect(page.locator(".research-sidebar")).to_contain_text("Research overview")
            expect(page.locator(".research-header")).to_contain_text("Search papers, knowledge, commands")
            expect(page.locator(".work-tabs")).to_contain_text("Research overview")
            expect(page.get_by_text("Your research workbench")).to_be_visible()
            record("I18N-03", "Live zh/en switching updates sidebar, header, tab and page content without reload", True)
        except Exception as e:
            record("I18N-03", "Live zh/en switching updates sidebar, header, tab and page content without reload", False, repr(e))

        # I18N-04 every project route in English
        routes = [
            ("overview", "Your research workbench"),
            ("library", "Drag files here"),
            ("wiki", "Wiki Knowledge Base"),
            ("graph", "Knowledge graph"),
            ("ask", "Ask your library"),
            ("research", "Graph research assistant"),
            ("search", "Knowledge search"),
            ("compare", "Multi-paper stance comparison"),
            ("insights", "Research insights"),
            ("review", "Literature review and research trends"),
            ("stats", "Project statistics"),
        ]
        for idx, (route, expected) in enumerate(routes, 1):
            try:
                page.goto(f"{base}/projects/{dpid}/{route}")
                expect(page.get_by_text(expected).first).to_be_visible(timeout=15000)
                page.wait_for_timeout(800)
                leftovers = chrome_leftovers(page, allowed)
                assert not leftovers, f"{route} leftover Chinese: {leftovers}"
                record(f"I18N-04-{idx:02d}", f"English route /{route} shows '{expected}' with no Chinese chrome", True)
            except Exception as e:
                record(f"I18N-04-{idx:02d}", f"English route /{route} shows '{expected}' with no Chinese chrome", False, repr(e))

        reader_id = pdf_doc["id"] if pdf_doc else docs[0]["id"]
        try:
            page.goto(f"{base}/projects/{dpid}/reader/{reader_id}")
            expect(page.locator(".reader-notes")).to_contain_text("Research notes", timeout=20000)
            page.wait_for_timeout(800)
            leftovers = chrome_leftovers(page, allowed)
            assert not leftovers, f"reader leftover Chinese: {leftovers}"
            record("I18N-04-12", "English paper reader shows localized reader chrome", True)
        except Exception as e:
            record("I18N-04-12", "English paper reader shows localized reader chrome", False, repr(e))

        # I18N-05 Element Plus built-in texts follow the locale
        try:
            page.goto(f"{base}/projects/{dpid}/library")
            page.get_by_placeholder("Search title or author").fill("zzzz_no_match_zzzz")
            expect(page.get_by_text("No documents yet. Upload one to get started.")).to_be_visible(timeout=10000)
            page.get_by_placeholder("Search title or author").fill("")
            page.locator(".el-select").filter(has_text="Status").click()
            expect(page.get_by_role("option", name="Indexed").first).to_be_visible()
            page.keyboard.press("Escape")
            record("I18N-05", "Library empty state and status options are English", True)
        except Exception as e:
            record("I18N-05", "Library empty state and status options are English", False, repr(e))

        # I18N-06 dialogs
        def check_dialog(route, open_name, dialog_text, cid, desc):
            try:
                page.goto(f"{base}{route}")
                page.get_by_role("button", name=open_name).first.click()
                dialog = page.locator(".el-dialog").filter(has_text=dialog_text).first
                expect(dialog).to_be_visible(timeout=10000)
                leftovers = chrome_leftovers(page, allowed)
                assert not leftovers, f"dialog leftover Chinese: {leftovers}"
                dialog.locator(".el-dialog__headerbtn").click()
                expect(dialog).to_be_hidden(timeout=5000)
                record(cid, desc, True)
            except Exception as e:
                record(cid, desc, False, repr(e))

        check_dialog("/", "New project", "Project name", "I18N-06-01", "New project dialog is English")
        check_dialog(f"/projects/{dpid}/library", "Search by DOI / title", "Discover external papers", "I18N-06-02", "External paper discovery dialog is English")
        check_dialog(f"/projects/{dpid}/wiki", "New page", "New knowledge page", "I18N-06-03", "New Wiki page dialog is English")
        check_dialog(f"/projects/{dpid}/graph", "Add relation", "Create knowledge relation", "I18N-06-04", "Add relation dialog is English")

        # I18N-07 reader note: save toast, prompt message box, delete confirm message box
        note_text = "i18n english note check"
        try:
            page.goto(f"{base}/projects/{dpid}/reader/{reader_id}")
            expect(page.locator(".reader-notes")).to_be_visible(timeout=20000)
            page.get_by_placeholder("Record methods, experiments, or research ideas…").fill(note_text)
            page.get_by_role("button", name="Save note").click()
            expect(page.get_by_text("Note saved")).to_be_visible(timeout=10000)
            note = page.locator(".reader-note").filter(has_text=note_text)
            expect(note).to_be_visible(timeout=10000)
            note.locator("button[title='Edit note']").click()
            box = page.locator(".el-message-box")
            expect(box).to_be_visible(timeout=5000)
            assert "Edit note" in box.inner_text() and "Edit research note" in box.inner_text(), box.inner_text()[:200]
            assert "Save" in box.inner_text() and "Cancel" in box.inner_text(), box.inner_text()[:200]
            assert not CJK.search(box.inner_text()), box.inner_text()[:200]
            box.get_by_role("button", name="Cancel").click()
            expect(box).to_be_hidden(timeout=5000)
            note.locator("button[title='Delete note']").click()
            expect(box).to_be_visible(timeout=5000)
            assert "Delete note" in box.inner_text() and "Delete this note?" in box.inner_text(), box.inner_text()[:200]
            assert not CJK.search(box.inner_text()), box.inner_text()[:200]
            box.get_by_role("button", name="Delete").click()
            expect(note).to_be_hidden(timeout=10000)
            record("I18N-07", "Reader note toast, edit prompt and delete confirm are English", True)
        except Exception as e:
            record("I18N-07", "Reader note toast, edit prompt and delete confirm are English", False, repr(e))

        # I18N-08 AskView conversation delete popconfirm uses Element Plus English locale
        try:
            page.goto(f"{base}/projects/{dpid}/ask")
            expect(page.get_by_role("button", name="New chat")).to_be_visible(timeout=15000)
            page.locator(".history .del").first.click()
            pop = page.locator(".el-popconfirm").filter(has_text="Delete this conversation")
            expect(pop).to_be_visible(timeout=5000)
            text = pop.inner_text()
            assert "Yes" in text and "No" in text and not CJK.search(text), text
            pop.get_by_role("button", name="No").click()
            expect(pop).to_be_hidden(timeout=5000)
            record("I18N-08", "AskView delete popconfirm uses English buttons and copy", True)
        except Exception as e:
            record("I18N-08", "AskView delete popconfirm uses English buttons and copy", False, repr(e))

        # I18N-09 switch back to Chinese and verify Element Plus follows
        try:
            page.goto(f"{base}/projects/{dpid}/library")
            zh_btn().click()
            expect(page.locator(".research-sidebar")).to_contain_text("研究概览")
            expect(page.get_by_placeholder("搜索标题或作者")).to_be_visible(timeout=10000)
            page.get_by_placeholder("搜索标题或作者").fill("zzzz_no_match_zzzz")
            expect(page.get_by_text("暂无文献，请先上传")).to_be_visible(timeout=10000)
            assert page.evaluate("document.documentElement.lang") == "zh-CN"
            page.reload()
            expect(page.locator(".research-sidebar")).to_contain_text("研究概览", timeout=15000)
            assert page.evaluate("localStorage.getItem('ps.locale')") == "zh"
            en_btn().click()
            expect(page.locator(".research-sidebar")).to_contain_text("Research overview")
            record("I18N-09", "Switching back to Chinese restores UI and Element Plus texts, and persists", True)
        except Exception as e:
            record("I18N-09", "Switching back to Chinese restores UI and Element Plus texts, and persists", False, repr(e))

        record("I18N-10", "No uncaught page errors during English-mode flows", not errors, "; ".join(errors[:5]))

        # I18N-11 mobile 390px header + login switch
        try:
            mctx = browser.new_context(viewport={"width": 390, "height": 844})
            mpage = mctx.new_page()
            mpage.set_default_timeout(20000)
            mpage.goto(base + "/login")
            expect(mpage.get_by_role("button", name="使用演示账号登录")).to_be_visible(timeout=15000)
            sw = mpage.locator(".locale-switch")
            box = sw.bounding_box()
            assert box and box["x"] + box["width"] <= 391 and box["x"] >= 0, box
            sw.locator("button").nth(1).click()
            expect(mpage.get_by_role("button", name="Sign in with demo account")).to_be_visible()
            mpage.evaluate("localStorage.setItem('ps.token', ''); localStorage.removeItem('ps.token'); localStorage.removeItem('ps.user')")
            mpage.goto(base + "/login")
            expect(mpage.get_by_role("button", name="Sign in with demo account")).to_be_visible(timeout=15000)
            mpage.get_by_role("button", name="Sign in with demo account").click()
            mpage.wait_for_url(base + "/", timeout=15000)
            mpage.goto(f"{base}/projects/{dpid}/overview")
            expect(mpage.locator(".research-sidebar")).to_be_visible(timeout=15000)
            mpage.wait_for_timeout(500)
            overflow = mpage.evaluate("document.documentElement.scrollWidth - window.innerWidth")
            assert overflow <= 1, f"horizontal overflow {overflow}px"
            hsw = mpage.locator(".research-header .locale-switch")
            expect(hsw).to_be_visible()
            hbox = hsw.bounding_box()
            assert hbox and hbox["x"] >= 0 and hbox["x"] + hbox["width"] <= 391, hbox
            hsw.locator("button").nth(0).click()
            expect(mpage.locator(".research-sidebar")).to_contain_text("研究概览")
            mpage.screenshot(path="/tmp/i18n_mobile_390.png")
            mctx.close()
            record("I18N-11", "390px layout keeps the language switch visible and page overflow-free", True)
        except Exception as e:
            record("I18N-11", "390px layout keeps the language switch visible and page overflow-free", False, repr(e))

        browser.close()

    RESULTS.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    failed = [r for r in results if r["status"] != "PASS"]
    print(f"\n{len(results) - len(failed)}/{len(results)} checks passed")
    raise SystemExit(1 if failed else 0)


if __name__ == "__main__":
    main()
