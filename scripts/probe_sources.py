#!/usr/bin/env python3
"""一時的な調査用スクリプト（3回目）。調査後に削除する。"""
import re, json

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
URL = "https://www.remit.co.jp/kaigaisoukin/exchangeratecommission/exchange/"

from playwright.sync_api import sync_playwright
with sync_playwright() as pw:
    br = pw.chromium.launch()
    ctx = br.new_context(locale="ja-JP", user_agent=UA, viewport={"width": 1280, "height": 1000})
    page = ctx.new_page()
    reqs = []
    page.on("request", lambda r: reqs.append((r.resource_type, r.method, r.url)))
    page.goto("https://www.remit.co.jp/", wait_until="domcontentloaded", timeout=45000)
    page.wait_for_timeout(1000)
    page.goto(URL, wait_until="networkidle", timeout=60000)
    page.wait_for_timeout(3000)
    html = page.content()
    print("html len", len(html))
    print("\n--- local/first-party requests:")
    for t, m, u in reqs:
        if "remit.co.jp" in u and t not in ("image", "font", "stylesheet"):
            print(" ", t, m, u)
    print("\n--- local script srcs:", [s for s in re.findall(r'<script[^>]+src="([^"]+)"', html) if s.startswith("/") or "remit" in s])
    # 表示中のレート周辺のHTML
    for m in re.finditer(r"JPY\s*=", html):
        print("\n--- around 'JPY =' :", html[max(0, m.start() - 1500): m.start() + 600].replace("\n", " ")[:2200])
        break
    # インラインスクリプトのうちレートらしきもの
    for s in re.findall(r"<script[^>]*>(.*?)</script>", html, re.S):
        if re.search(r"rate|JPY|USD|PHP|currency|chart", s, re.I) and not re.search(r"gtag|googletagmanager|clarity|fbq|_lt\(|bat\.bing", s):
            print("\n--- inline script (", len(s), "chars):", s.strip()[:3000])
    # ドロップダウン候補（通貨コードを含む要素）
    items = page.eval_on_selector_all("li, option, [data-currency], [data-cur], [data-code]",
        "els=>els.filter(e=>/\\b[A-Z]{3}\\b/.test(e.innerText||e.getAttribute('data-currency')||'')).slice(0,120).map(e=>({tag:e.tagName,cls:e.className,data:JSON.stringify(e.dataset),t:(e.innerText||'').trim().slice(0,60)}))")
    print("\n--- currency-like elements:", json.dumps(items, ensure_ascii=False)[:5000])
    # 通貨を切り替えて表示が変わるか（最初の数個）
    br.close()
