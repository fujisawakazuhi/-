#!/usr/bin/env python3
"""一時的な調査用スクリプト（データ取得元の構造確認）。調査後に削除する。"""
import json, re, gzip, urllib.request, urllib.error

UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36"


def get(url, method="GET", body=None, headers=None, timeout=30):
    h = {"User-Agent": UA, "Accept": "*/*", "Accept-Language": "ja,en;q=0.8", "Accept-Encoding": "gzip, identity"}
    h.update(headers or {})
    data = json.dumps(body).encode() if body is not None else None
    if data is not None:
        h["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=h, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read()
            if r.headers.get("Content-Encoding") == "gzip" or raw[:2] == b"\x1f\x8b":
                raw = gzip.decompress(raw)
            return r.status, raw, dict(r.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read()[:2000], dict(e.headers or {})
    except Exception as e:
        return None, repr(e).encode(), {}


def dec(raw):
    for enc in ("utf-8", "cp932"):
        try:
            return raw.decode(enc)
        except Exception:
            pass
    return raw.decode("utf-8", "replace")


def section(t):
    print("\n" + "=" * 20, t, "=" * 20)


# ---------------- SBIレミット ----------------
section("SBI REMIT: domains")
found = {}
for base in ("https://www.remit.co.jp/", "https://remit.co.jp/", "https://www.sbiremit.co.jp/", "https://sbiremit.co.jp/"):
    st, raw, hd = get(base)
    text = dec(raw) if isinstance(raw, bytes) else str(raw)
    title = re.search(r"<title>(.*?)</title>", text, re.S)
    print(base, "status", st, "len", len(raw), "title", (title.group(1).strip()[:80] if title else "-"))
    if st == 200 and len(raw) > 2000:
        found[base] = text
for base, text in found.items():
    links = re.findall(r'href="([^"#]+)"[^>]*>(.*?)</a>', text, re.S)
    hits = []
    for h, t in links:
        tt = re.sub(r"<[^>]+>", "", t).strip()
        if re.search(r"rate|fee|charge|price|simul|kawase|exchange", h, re.I) or re.search(r"レート|手数料|料金|為替|シミュレ", tt):
            hits.append((h, tt[:30]))
    print("LINKS", base, hits[:40])
    print("SCRIPTS", re.findall(r'<script[^>]+src="([^"]+)"', text)[:20])
    print("APIish", sorted(set(re.findall(r'["\'](/?[\w/.-]*(?:api|json|rate)[\w/.?=&-]*)["\']', text, re.I)))[:40])

section("SBI REMIT: browser crawl + network capture")
try:
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        br = pw.chromium.launch()
        ctx = br.new_context(locale="ja-JP", user_agent=UA, viewport={"width": 1280, "height": 900})
        page = ctx.new_page()
        seen = []

        def on_resp(resp):
            try:
                ct = resp.headers.get("content-type", "")
                if "json" in ct or re.search(r"rate|api|fee", resp.url, re.I):
                    body = ""
                    try:
                        body = resp.text()[:600]
                    except Exception:
                        pass
                    seen.append((resp.status, resp.url, ct, body))
            except Exception:
                pass
        page.on("response", on_resp)
        start = next(iter(found), "https://www.remit.co.jp/")
        page.goto(start, wait_until="networkidle", timeout=45000)
        links = page.eval_on_selector_all("a", "els=>els.map(e=>({h:e.href||'',t:(e.innerText||'').trim()}))")
        cands = []
        for l in links:
            h, t = l["h"], l["t"]
            if (re.search(r"rate|fee|charge|price|simul|exchange", h, re.I) or re.search(r"レート|手数料|料金|為替|シミュレ", t)) and h.startswith("http"):
                if h not in cands:
                    cands.append(h)
        print("browser candidate links:", cands[:30])
        for u in cands[:8]:
            try:
                page.goto(u, wait_until="networkidle", timeout=45000)
                page.wait_for_timeout(2500)
                txt = page.evaluate("document.body.innerText")
                print("\n--- PAGE", u, "textlen", len(txt))
                lines = [ln for ln in txt.splitlines() if re.search(r"\d", ln) and re.search(r"USD|PHP|IDR|VND|CNY|ドル|ペソ|ルピア|ドン|元|ウォン|レート|円", ln)]
                print("\n".join(lines[:80]))
            except Exception as e:
                print("page fail", u, repr(e))
        print("\n--- captured JSON/api responses:")
        for s in seen[:60]:
            print(s[0], s[1], s[2])
            print("    ", s[3].replace("\n", " ")[:500])
        br.close()
except Exception as e:
    print("browser crawl failed", repr(e))

# ---------------- Wise ----------------
section("WISE endpoints")
tests = [
    ("GET", "https://wise.com/rates/live?source=USD&target=JPY", None),
    ("GET", "https://api.wise.com/v1/rates?source=JPY&target=USD", None),
    ("POST", "https://api.wise.com/v3/quotes/", {"sourceCurrency": "JPY", "targetCurrency": "USD", "sourceAmount": 100000}),
    ("POST", "https://api.transferwise.com/v3/quotes/", {"sourceCurrency": "JPY", "targetCurrency": "PHP", "sourceAmount": 100000}),
    ("GET", "https://api.wise.com/v4/comparisons/?sourceCurrency=JPY&targetCurrency=USD&sendAmount=100000", None),
    ("GET", "https://wise.com/gateway/v1/price?sourceAmount=100000&sourceCurrency=JPY&targetCurrency=USD&profileType=PERSONAL", None),
]
for method, url, body in tests:
    st, raw, hd = get(url, method=method, body=body)
    print("\n>>", method, url, "status", st, "ct", hd.get("Content-Type") or hd.get("content-type"))
    print(dec(raw)[:1500] if isinstance(raw, bytes) else raw)

# ---------------- MURC / SMBC: IDR, PHP ----------------
section("MURC IDR/PHP rows + footnotes")
st, raw, hd = get("https://www.murc-kawasesouba.jp/fx/index.php")
t = dec(raw)
plain = re.sub(r"<[^>]+>", " ", re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", t, flags=re.S))
plain = " ".join(plain.split())
for key in ("IDR", "PHP", "KRW", "VND", "TWD"):
    i = plain.find(" " + key + " ")
    print(key, "->", plain[max(0, i - 60): i + 60] if i >= 0 else "NOT FOUND")
for m in re.finditer(r"[\*＊]\s*\d[^*＊]{0,120}", plain):
    print("footnote:", m.group(0)[:140])

section("SMBC fixing PDF IDR/PHP lines")
import datetime, io
jst = datetime.timezone(datetime.timedelta(hours=9))
for back in range(0, 6):
    d = (datetime.datetime.now(jst) - datetime.timedelta(days=back)).strftime("%Y%m%d")
    url = f"https://www.smbc.co.jp/market/backnumber/fixing/pdf_daily/now/fixing{d}{d}.pdf"
    st, raw, hd = get(url)
    if st == 200 and raw[:4] == b"%PDF":
        from pypdf import PdfReader
        txt = "\n".join((p.extract_text() or "") for p in PdfReader(io.BytesIO(raw)).pages)
        for ln in txt.splitlines():
            if re.search(r"\b(IDR|PHP|USD|KRW)\b", ln):
                print(d, "|", " ".join(ln.split()))
        break
    print("smbc", d, st)
