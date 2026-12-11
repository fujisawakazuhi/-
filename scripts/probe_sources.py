#!/usr/bin/env python3
"""一時的な調査用スクリプト（2回目）。調査後に削除する。"""
import json, re, gzip, urllib.request, urllib.error

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"


def get(url, method="GET", body=None, timeout=30):
    h = {"User-Agent": UA, "Accept": "*/*", "Accept-Language": "ja,en;q=0.8", "Accept-Encoding": "gzip, identity"}
    data = json.dumps(body).encode() if body is not None else None
    if data is not None:
        h["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=h, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read()
            if raw[:2] == b"\x1f\x8b":
                raw = gzip.decompress(raw)
            return r.status, raw
    except urllib.error.HTTPError as e:
        return e.code, e.read()[:3000]
    except Exception as e:
        return None, repr(e).encode()


def section(t):
    print("\n" + "=" * 20, t, "=" * 20, flush=True)


SKIP = re.compile(r"google|doubleclick|adtraffic|mattrz|fspark|yahoo|facebook|twitter|line-scdn|clarity|criteo|tiktok|recaptcha", re.I)

section("SBI REMIT exchange + commission pages (browser)")
from playwright.sync_api import sync_playwright
with sync_playwright() as pw:
    br = pw.chromium.launch()
    ctx = br.new_context(locale="ja-JP", user_agent=UA, viewport={"width": 1280, "height": 1000})
    page = ctx.new_page()
    seen = []

    def on_resp(resp):
        u = resp.url
        if SKIP.search(u):
            return
        try:
            ct = resp.headers.get("content-type", "")
        except Exception:
            ct = ""
        if resp.request.resource_type in ("xhr", "fetch") or "json" in ct:
            body = ""
            try:
                body = resp.text()[:1500]
            except Exception:
                pass
            seen.append((resp.status, resp.request.method, u, ct, body))
    page.on("response", on_resp)
    page.goto("https://www.remit.co.jp/", wait_until="domcontentloaded", timeout=45000)
    page.wait_for_timeout(1500)
    for u in ("https://www.remit.co.jp/kaigaisoukin/exchangeratecommission/exchange/",
              "https://www.remit.co.jp/kaigaisoukin/exchangeratecommission/commission/",
              "https://www.remit.co.jp/kaigaisoukin/exchangeratecommission/"):
        try:
            page.goto(u, wait_until="networkidle", timeout=60000)
            page.wait_for_timeout(4000)
            txt = page.evaluate("document.body.innerText")
            print("\n--- PAGE", u, "textlen", len(txt), flush=True)
            # 本文（ナビ等を除くため、数字を含む行と見出しを中心に）
            out = []
            for ln in txt.splitlines():
                ln = ln.strip()
                if not ln:
                    continue
                if re.search(r"\d", ln) or re.search(r"レート|為替|通貨|国|手数料|更新|現在|時点|受取|銀行|現金|口座", ln):
                    out.append(ln)
            print("\n".join(out[:260]), flush=True)
            # 表があれば構造をダンプ
            tables = page.eval_on_selector_all("table", "ts=>ts.map(t=>Array.from(t.rows).map(r=>Array.from(r.cells).map(c=>c.innerText.trim().replace(/\\s+/g,' '))))")
            for ti, t in enumerate(tables[:6]):
                print(f"\n[table {ti}] rows={len(t)}")
                for r in t[:60]:
                    print("  | " + " | ".join(r))
            # select / option（国の選択式の場合）
            opts = page.eval_on_selector_all("select", "ss=>ss.map(s=>({n:s.name||s.id,o:Array.from(s.options).slice(0,80).map(o=>o.value+'='+o.text)}))")
            if opts:
                print("\n[selects]", json.dumps(opts, ensure_ascii=False)[:3000])
        except Exception as e:
            print("page fail", u, repr(e))
    print("\n--- captured XHR/JSON (non-analytics):")
    for s in seen[:40]:
        print(s[0], s[1], s[2], s[3])
        print("    ", s[4].replace("\n", " ")[:1200])
    html = page.content()
    print("\n--- script srcs:", re.findall(r'<script[^>]+src="([^"]+)"', html)[:40])
    br.close()

section("WISE gateway price (all methods) JPY->USD/PHP")
for tgt in ("USD", "PHP"):
    st, raw = get(f"https://wise.com/gateway/v1/price?sourceAmount=100000&sourceCurrency=JPY&targetCurrency={tgt}&profileType=PERSONAL")
    print(tgt, "status", st)
    try:
        arr = json.loads(raw)
        for x in arr:
            print("  ", x.get("payInMethod"), "->", x.get("payOutMethod"), "| target", x.get("targetAmount"),
                  "| total", x.get("total"), "| flat", x.get("flatFee"), "| var%", x.get("variableFeePercent"),
                  "| var", x.get("variableFee"), "| mid", x.get("midRate"), "| payInFee", (x.get("additionalFeeDetails") or {}).get("payInFee"))
    except Exception as e:
        print("  parse fail", repr(e), raw[:300])

section("WISE v3 quote JPY->PHP full")
st, raw = get("https://api.wise.com/v3/quotes/", method="POST", body={"sourceCurrency": "JPY", "targetCurrency": "PHP", "sourceAmount": 100000})
print("status", st)
try:
    q = json.loads(raw)
    print("top keys:", sorted(q.keys()))
    print("rate", q.get("rate"), "rateType", q.get("rateType"), "createdTime", q.get("createdTime"))
    for o in q.get("paymentOptions", []):
        print("  opt", o.get("payIn"), "->", o.get("payOut"), "| src", o.get("sourceAmount"), "| tgt", o.get("targetAmount"),
              "| fee", (o.get("fee") or {}).get("total"), "| feePct", o.get("feePercentage"), "| disabled", o.get("disabled"))
except Exception as e:
    print("parse fail", repr(e), raw[:500])

section("WISE quotes at two amounts (fixed vs variable)")
for amt in (30000, 100000, 1000000):
    st, raw = get("https://api.wise.com/v3/quotes/", method="POST", body={"sourceCurrency": "JPY", "targetCurrency": "USD", "sourceAmount": amt})
    try:
        q = json.loads(raw)
        for o in q.get("paymentOptions", []):
            if o.get("payIn") == "BANK_TRANSFER" and o.get("payOut") == "BANK_TRANSFER":
                print(amt, "fee", (o.get("fee") or {}).get("total"), "tgt", o.get("targetAmount"), "rate", q.get("rate"))
    except Exception as e:
        print(amt, "fail", st, raw[:200])

section("WISE comparisons JPY->PHP providers (is SBI Remit listed?)")
st, raw = get("https://api.wise.com/v4/comparisons/?sourceCurrency=JPY&targetCurrency=PHP&sendAmount=100000")
try:
    d = json.loads(raw)
    for p in d.get("providers", []):
        qs = p.get("quotes") or [{}]
        q0 = qs[0]
        print("  ", p.get("alias"), "|", p.get("name"), "| rate", q0.get("rate"), "| fee", q0.get("fee"), "| recv", q0.get("receivedAmount"), "| collected", q0.get("dateCollected"))
except Exception as e:
    print("fail", st, raw[:300])
