#!/usr/bin/env python3
"""一時的な調査用スクリプト（4回目）。調査後に削除する。"""
import re, json, urllib.request

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"
URL = "https://www.remit.co.jp/kaigaisoukin/exchangeratecommission/exchange/"
CCYS = ["USD", "EUR", "GBP", "CNY", "TWD", "KRW", "VND", "IDR", "PHP"]


def get(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=25) as r:
        return r.status, r.read().decode("utf-8", "replace")


print("=" * 20, "WISE per currency", "=" * 20)
for c in CCYS:
    try:
        st, body = get(f"https://wise.com/rates/live?source={c}&target=JPY")
        print(c, "live", st, body[:160])
    except Exception as e:
        print(c, "live FAIL", repr(e)[:160])
    try:
        st, body = get(f"https://wise.com/gateway/v1/price?sourceAmount=100000&sourceCurrency=JPY&targetCurrency={c}&profileType=PERSONAL")
        arr = json.loads(body)
        for o in arr:
            if o.get("payInMethod") == "BANK_TRANSFER" and o.get("payOutMethod") in ("BANK_TRANSFER", "BALANCE", "SWIFT", "DIRECT_DEBIT"):
                print("   ", c, o["payInMethod"], "->", o["payOutMethod"], "| tgt", o.get("targetAmount"), "| total", o.get("total"),
                      "| flat", o.get("flatFee"), "| var", o.get("variableFee"), "| var%", o.get("variableFeePercent"), "| mid", o.get("midRate"))
        if not arr:
            print("   ", c, "price: empty")
    except Exception as e:
        print("   ", c, "price FAIL", repr(e)[:200])

print("\n" + "=" * 20, "SBI REMIT option iteration", "=" * 20)
from playwright.sync_api import sync_playwright
with sync_playwright() as pw:
    br = pw.chromium.launch()
    ctx = br.new_context(locale="ja-JP", user_agent=UA, viewport={"width": 1280, "height": 1000})
    page = ctx.new_page()
    page.goto(URL, wait_until="domcontentloaded", timeout=60000)
    page.wait_for_timeout(3500)
    txt = page.evaluate("document.body.innerText")
    m = re.search(r"最新為替レート[^\n]{0,60}", txt)
    print("stamp:", m.group(0) if m else None)
    js = page.evaluate("fetch('/js/exchange.js').then(r=>r.text())")
    print("exchange.js len", len(js))
    print(js[:7000])
    html = page.content()
    m = re.search(r"0\.6\d{3}", html)
    print("\n--- where first 0.6xxx appears:", html[max(0, m.start() - 600): m.start() + 200].replace("\n", " ") if m else None)
    opts = page.eval_on_selector_all("select[name=currency] option", "els=>els.map(e=>[e.value,e.dataset.rate])")
    print("options:", opts)
    for v, base in opts:
        page.select_option("select[name=currency]", v)
        page.wait_for_timeout(900)
        t = page.inner_text("span[data-text=rate]")
        print("  ", v, base, "->", repr(t))
    br.close()
