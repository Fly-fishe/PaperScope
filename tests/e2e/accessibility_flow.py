"""Accessibility and responsive checks over the running web UI (Playwright + Chrome).

    python tests/e2e/accessibility_flow.py [--base http://127.0.0.1:8011] [--channel chrome]

Covers: accessible names of buttons/form controls, image alternatives, keyboard-only login,
focus indication, text contrast, heading structure, and 390px/768px horizontal overflow.
Optionally verifies the evaluation page when an evaluation run exists.
"""
import argparse
import json
import re
import sys
from pathlib import Path

import httpx
from playwright.sync_api import expect, sync_playwright

RESULTS = Path(__file__).with_name("accessibility_results.json")
results = []


def record(cid, desc, ok, detail=""):
    results.append({"id": cid, "desc": desc, "status": "PASS" if ok else "FAIL", "detail": str(detail)[:500]})
    print(("PASS " if ok else "FAIL ") + cid + " " + desc + ("" if ok else " :: " + str(detail)[:300]), flush=True)


AUDIT_JS = r"""
() => {
  const vis = (el) => {
    if (!el) return false;
    const r = el.getBoundingClientRect();
    if (r.width <= 0 || r.height <= 0) return false;
    const cs = getComputedStyle(el);
    return cs.display !== 'none' && cs.visibility !== 'hidden' && Number(cs.opacity) > 0;
  };
  const txt = (el) => (el.innerText || el.textContent || '').replace(/\s+/g, ' ').trim();
  const accName = (el) => (el.getAttribute('aria-label') || el.getAttribute('title') || txt(el) ||
    (el.querySelector('svg title') ? el.querySelector('svg title').textContent : '')).trim();
  const buttons = [...document.querySelectorAll('button, [role="button"], a.button, .icon-action')].filter(vis);
  const unnamedButtons = buttons.filter(b => !accName(b)).map(b => b.outerHTML.slice(0, 120));
  const controls = [...document.querySelectorAll('input, textarea, select')].filter(vis)
    .filter(el => el.type !== 'hidden' && el.getAttribute('type') !== 'file');
  const unnamedControls = controls.filter(el => {
    const id = el.id;
    const labelled = id && document.querySelector(`label[for="${CSS.escape(id)}"]`);
    const wrapping = el.closest('label');
    return !(el.getAttribute('aria-label') || el.getAttribute('aria-labelledby') || el.getAttribute('title') ||
             labelled || wrapping || el.getAttribute('placeholder'));
  }).map(el => el.outerHTML.slice(0, 120));
  const imgs = [...document.querySelectorAll('img')].filter(vis);
  const badImgs = imgs.filter(i => i.getAttribute('alt') === null && !i.closest('[aria-hidden="true"]')).map(i => i.outerHTML.slice(0, 120));

  const parse = (c) => {
    const m = c.match(/rgba?\(([^)]+)\)/); if (!m) return null;
    const p = m[1].split(',').map(Number);
    return {r: p[0], g: p[1], b: p[2], a: p.length > 3 ? p[3] : 1};
  };
  const lum = (c) => {
    const f = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); };
    return 0.2126 * f(c.r) + 0.7152 * f(c.g) + 0.0722 * f(c.b);
  };
  const bgOf = (el) => {
    let node = el;
    while (node && node !== document.documentElement) {
      const c = parse(getComputedStyle(node).backgroundColor);
      if (c && c.a > 0.05) return c;
      node = node.parentElement;
    }
    return {r: 255, g: 255, b: 255, a: 1};
  };
  const ratio = (fg, bg) => {
    const l1 = lum(fg), l2 = lum(bg);
    return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
  };
  const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  const low = [];
  let checked = 0, worst = 99;
  while (walker.nextNode()) {
    const t = walker.currentNode.textContent.trim();
    if (!t) continue;
    const el = walker.currentNode.parentElement;
    if (!el || !vis(el) || ['SCRIPT', 'STYLE', 'NOSCRIPT'].includes(el.tagName)) continue;
    if (el.closest('button:disabled, [aria-disabled="true"], .is-disabled, input:disabled, textarea:disabled')) continue;
    const cs = getComputedStyle(el);
    if (cs.visibility === 'hidden' || cs.display === 'none') continue;
    const fg = parse(cs.color);
    if (!fg) continue;
    const bg = bgOf(el);
    const r = ratio(fg, bg);
    checked++;
    worst = Math.min(worst, r);
    const size = parseFloat(cs.fontSize);
    const bold = Number(cs.fontWeight) >= 700;
    const large = size >= 24 || (bold && size >= 18.66);
    const threshold = large ? 3 : 4.5;
    if (r < threshold - 0.02) {
      low.push({text: t.slice(0, 40), ratio: Number(r.toFixed(2)), size, color: cs.color, bg: `rgb(${bg.r},${bg.g},${bg.b})`});
    }
  }
  low.sort((a, b) => a.ratio - b.ratio);
  const headings = [...document.querySelectorAll('h1,h2')].filter(vis).map(h => h.tagName + ':' + txt(h).slice(0, 30));
  return {buttons: buttons.length, unnamedButtons, controls: controls.length, unnamedControls,
          imgs: imgs.length, badImgs, checked, worst: Number(worst.toFixed(2)),
          lowCount: low.length, lowSample: low.slice(0, 6), headings,
          title: document.title};
}
"""


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base", default="http://127.0.0.1:8011")
    parser.add_argument("--channel", default="chrome")
    args = parser.parse_args()
    base = args.base.rstrip("/")
    api = httpx.Client(base_url=base + "/api/v1", timeout=60)
    demo_token = api.post("/auth/login", json=api.get("/auth/demo").json()).json()["token"]
    dh = {"Authorization": "Bearer " + demo_token}
    projects = api.get("/projects", headers=dh).json()
    demo = next((p for p in projects if "检索增强生成" in p.get("name", "")), None) or next((p for p in projects if p.get("indexed", 0) >= 10), None)
    dpid = demo["id"] if demo else None
    runs = api.get("/evaluation/runs", headers=dh).json()

    pages = [("/", "项目工作台")]
    if dpid:
        pages += [(f"/projects/{dpid}/library", "文献库"), (f"/projects/{dpid}/search", "智能检索"),
                  (f"/projects/{dpid}/ask", "证据问答"), (f"/projects/{dpid}/compare", "观点比较"),
                  (f"/projects/{dpid}/review", "综述"), (f"/projects/{dpid}/stats", "统计"),
                  (f"/projects/{dpid}/graph", "知识图谱"), (f"/projects/{dpid}/wiki", "Wiki")]
    pages.append(("/evaluation", "实验评价"))

    with sync_playwright() as p:
        browser = p.chromium.launch(channel=args.channel, headless=True)
        ctx = browser.new_context(viewport={"width": 1440, "height": 900})
        page = ctx.new_page()
        page.set_default_timeout(20000)
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))

        # ---------------- keyboard-only login ----------------
        def keyboard_login():
            page.goto(base + "/login")
            expect(page.get_by_role("button", name="使用演示账号登录")).to_be_visible(timeout=15000)
            tabbable = []
            for _ in range(6):
                page.keyboard.press("Tab")
                info = page.evaluate("""() => { const el = document.activeElement; if (!el) return null;
                    const cs = getComputedStyle(el); const wrap = el.closest('.el-input')?.querySelector('.el-input__wrapper');
                    const wcs = wrap ? getComputedStyle(wrap) : null;
                    return {tag: el.tagName, type: el.type || '', text: (el.innerText || '').trim().slice(0, 20),
                            outline: cs.outlineStyle + ' ' + cs.outlineWidth,
                            shadow: (wcs ? wcs.boxShadow : cs.boxShadow) || 'none'}; }""")
                tabbable.append(info)
            focusable = [t for t in tabbable if t and t["tag"] in ("INPUT", "BUTTON", "A", "TEXTAREA")]
            focused_style = any(t and ((t["shadow"] and t["shadow"] != "none") or (t["outline"] and "none" not in t["outline"]))
                                for t in tabbable)
            page.locator('input[autocomplete="email"]').focus()
            page.keyboard.type("demo@example.com")
            page.keyboard.press("Tab")
            page.keyboard.type("demo12345")
            page.keyboard.press("Enter")
            page.wait_for_url(base + "/", timeout=15000)
            expect(page.get_by_role("heading", name="科研项目工作台")).to_be_visible(timeout=15000)
            return len(focusable) >= 2 and focused_style
        ok = False
        detail = ""
        try:
            ok = keyboard_login()
        except Exception as e:
            detail = repr(e)[:200]
        record("A11Y-04", "键盘 Tab 可聚焦表单控件且有焦点样式，纯键盘输入并 Enter 登录成功", ok, detail)

        # audit each page
        all_unnamed_buttons = []
        all_unnamed_controls = []
        all_bad_imgs = []
        all_low = []
        no_heading = []
        title_bad = []
        worst_all = 99
        for path, label in pages:
            page.goto(base + path)
            page.wait_for_load_state("networkidle")
            page.wait_for_timeout(600)
            res = page.evaluate(AUDIT_JS)
            all_unnamed_buttons += [f"{label}:{x}" for x in res["unnamedButtons"]]
            all_unnamed_controls += [f"{label}:{x}" for x in res["unnamedControls"]]
            all_bad_imgs += [f"{label}:{x}" for x in res["badImgs"]]
            all_low += [f"{label}:{x}" for x in res["lowSample"]]
            worst_all = min(worst_all, res["worst"])
            if not res["headings"]:
                no_heading.append(label)
            if not res["title"]:
                title_bad.append(label)

        record("A11Y-01", "各页面可见按钮/图标按钮均有可访问名称", len(all_unnamed_buttons) == 0, all_unnamed_buttons[:6])
        record("A11Y-02", "各页面可见输入控件均有标签/占位符/aria 名称", len(all_unnamed_controls) == 0, all_unnamed_controls[:6])
        record("A11Y-03", "图片均提供 alt 或标记为装饰", len(all_bad_imgs) == 0, all_bad_imgs[:6])
        record("A11Y-05", "文本对比度满足 WCAG AA（普通文字 4.5 / 大字 3.0）", len(all_low) == 0,
               {"worst": worst_all, "low_count": len(all_low), "sample": all_low[:6]})
        record("A11Y-06", "各页面均有 h1/h2 标题与 document.title", len(no_heading) == 0 and len(title_bad) == 0,
               {"no_heading": no_heading, "title_bad": title_bad})

        # ---------------- responsive no horizontal overflow at 390/768 ----------------
        overflow = []
        for width in (390, 768):
            page.set_viewport_size({"width": width, "height": 844})
            for path, label in pages:
                page.goto(base + path)
                page.wait_for_load_state("networkidle")
                page.wait_for_timeout(300)
                sw = page.evaluate("() => ({sw: document.documentElement.scrollWidth, iw: window.innerWidth})")
                if sw["sw"] > sw["iw"] + 1:
                    overflow.append(f"{width}px {label}: scrollWidth={sw['sw']} innerWidth={sw['iw']}")
        page.set_viewport_size({"width": 1440, "height": 900})
        record("A11Y-07", "390px 与 768px 宽度下 10 个页面无横向溢出", len(overflow) == 0, overflow[:8])

        # ---------------- evaluation page renders latest run ----------------
        if runs:
            page.goto(base + "/evaluation")
            expect(page.get_by_role("heading", name="实验评价")).to_be_visible(timeout=15000)
            expect(page.locator(".stat").first).to_be_visible(timeout=30000)
            stats = page.locator(".stat b").all_inner_texts()
            rows = page.locator(".page .el-table__row")
            expect(rows.first).to_be_visible(timeout=15000)
            nrows = rows.count()
            alert = page.locator(".el-alert").count()
            bad = ([s for s in stats if not s.strip()] or alert > 0 or nrows < 1)
            record("EVAL-UI-01", "实验评价页展示最新评测运行的统计卡与检索指标表",
                   len(stats) >= 4 and nrows >= 1 and alert == 0, {"stats": stats[:4], "rows": nrows, "alert": alert})
        else:
            record("EVAL-UI-01", "实验评价页展示最新评测运行的统计卡与检索指标表", False, "no evaluation runs available")

        record("A11Y-08", "浏览器巡检期间无 pageerror", len(errors) == 0, errors[:3])
        browser.close()

    passed = sum(1 for x in results if x["status"] == "PASS")
    print(f"\nTOTAL {len(results)} PASS {passed} FAIL {len(results) - passed}")
    RESULTS.write_text(json.dumps(results, ensure_ascii=False, indent=2))
    sys.exit(0 if passed == len(results) else 1)


if __name__ == "__main__":
    main()
