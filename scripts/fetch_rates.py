#!/usr/bin/env python3
"""為替レート取得スクリプト（GitHub Actionsで定期実行）。

みずほ・三菱UFJ（MURC）・三井住友の公表TTS/TTB、SBIレミットの送金レート、
Wiseの中値と「TTS相当」（中値＋変動手数料）を取得し、
tools/bankrate/rates.json に書き出す。部分的な取得失敗があっても
取れた分だけで JSON を更新し（失敗ソースは前回値を維持）、exit 0 で終える。

あわせて日次の履歴（tools/bankrate/history/YYYY.json と history.csv）を更新する。
履歴は「レートの基準日（asof）」ごとに、その日の最新値で上書きする。
"""
import csv, io, json, os, re, sys, time, datetime, gzip, urllib.request

OUT = "tools/bankrate/rates.json"
HIST_DIR = "tools/bankrate/history"
CSV_OUT = "tools/bankrate/history.csv"
CCYS = ["USD", "EUR", "GBP", "CNY", "TWD", "KRW", "VND", "IDR", "PHP"]
PROVIDERS = ("mizuho", "mufg", "smbc", "sbi", "wise")
JST = datetime.timezone(datetime.timedelta(hours=9))
JPNAME = {
    "米ドル": "USD", "ユーロ": "EUR", "英ポンド": "GBP",
    "中国人民元": "CNY", "人民元": "CNY",
    "台湾ドル": "TWD", "ニュー台湾ドル": "TWD", "新台湾ドル": "TWD",
    "韓国ウォン": "KRW", "ウォン": "KRW",
    "ベトナムドン": "VND", "ドン": "VND",
    "インドネシアルピア": "IDR", "インドネシア・ルピア": "IDR", "ルピア": "IDR",
    "フィリピンペソ": "PHP", "フィリピン・ペソ": "PHP",
}
ENNAME = {
    "Taiwan": "TWD", "New Taiwan": "TWD",
    "Vietnam": "VND", "Viet Nam": "VND", "Vietnamese": "VND",
    "Korean": "KRW", "Korea": "KRW",
    "Indonesia": "IDR", "Philippine": "PHP",
}
# 対円の常識的な per-1 レンジ（単位の自動判定に使う）
SANE = {
    "USD": (60, 400), "EUR": (80, 400), "GBP": (100, 500),
    "CNY": (10, 60), "TWD": (2, 15), "KRW": (0.03, 0.4), "VND": (0.002, 0.02),
    "IDR": (0.004, 0.025), "PHP": (1.2, 5),
}
# 表示・CSVでの通貨単位（100通貨あたりで示す通貨）
UNIT = {"KRW": 100, "VND": 100, "IDR": 100}
JPNAME_PROV = {"mizuho": "みずほ", "mufg": "三菱UFJ", "smbc": "三井住友", "sbi": "SBIレミット", "wise": "Wise"}
HDRS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,text/csv,application/json;q=0.8,*/*;q=0.7",
    "Accept-Language": "ja,en-US;q=0.9,en;q=0.8",
    "Accept-Encoding": "gzip, identity",
    "Connection": "close",
}


def fetch(url, timeout=25, referer=None, accept=None):
    h = dict(HDRS)
    if referer:
        h["Referer"] = referer
    if accept:
        h["Accept"] = accept
    req = urllib.request.Request(url, headers=h)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read()
        if r.headers.get("Content-Encoding") == "gzip" or raw[:2] == b"\x1f\x8b":
            raw = gzip.decompress(raw)
        return raw


# ---- 実ブラウザ（Playwright）によるフォールバック取得 ----
_PW = {"ctx": None, "pw": None, "browser": None}


def new_page():
    """共有ブラウザコンテキストに新しいタブを開く（初回はChromiumを起動）。"""
    if _PW["ctx"] is None:
        from playwright.sync_api import sync_playwright
        _PW["pw"] = sync_playwright().start()
        _PW["browser"] = _PW["pw"].chromium.launch()
        _PW["ctx"] = _PW["browser"].new_context(
            locale="ja-JP", user_agent=HDRS["User-Agent"],
            viewport={"width": 1280, "height": 900})
    return _PW["ctx"].new_page()


def browser_page(url, wait_ms=2500, pre_url=None):
    """Chromiumでページを開き (html, innerText) を返す。ボット対策サイト用。"""
    page = new_page()
    try:
        if pre_url:
            try:
                page.goto(pre_url, wait_until="domcontentloaded", timeout=25000)
                page.wait_for_timeout(1200)
            except Exception as e:
                print("browser pre_url fail", pre_url, repr(e))
        page.goto(url, wait_until="domcontentloaded", timeout=30000)
        page.wait_for_timeout(wait_ms)
        html = page.content()
        text = page.evaluate("document.body ? document.body.innerText : ''")
        return html, text
    finally:
        page.close()


def browser_links(url):
    """ページ内の全リンク (href, text) を返す。"""
    page = new_page()
    try:
        page.goto(url, wait_until="domcontentloaded", timeout=30000)
        page.wait_for_timeout(2000)
        return page.eval_on_selector_all(
            "a", "els=>els.map(e=>({h:e.href||'',t:(e.innerText||'').trim()}))")
    finally:
        page.close()


def close_browser():
    try:
        if _PW["browser"]:
            _PW["browser"].close()
        if _PW["pw"]:
            _PW["pw"].stop()
    except Exception:
        pass


def parse_lines(text, want=CCYS):
    """innerText/CSVテキストの行から通貨ごとの (tts,ttb) を抽出。"""
    rates = {}
    for line in text.splitlines():
        line = " ".join(line.replace(",", " ").split())
        ccy, tail = ccy_of(line)
        if not ccy or ccy in rates or ccy not in want:
            continue
        nums = floats_in(tail)
        pair = parse_pair(ccy, nums[:2]) if len(nums) >= 2 else None
        if pair:
            rates[ccy] = {"tts": pair[0], "ttb": pair[1]}
    return rates


def decode_jp(raw):
    for enc in ("utf-8", "cp932", "euc_jp"):
        try:
            return raw.decode(enc)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def normalize(ccy, v):
    """公表値を per-1 に正規化（100通貨単位表示などを桁で自動判定）。"""
    lo, hi = SANE[ccy]
    for f in (1, 100, 10000):
        if lo <= v / f <= hi:
            return v / f
    return None


def floats_in(s):
    return [float(x) for x in re.findall(r"\d+(?:\.\d+)?", s.replace(",", ""))]


def parse_pair(ccy, nums):
    """数値列から (tts, ttb) を推定。TTS>TTB。"""
    cand = [normalize(ccy, v) for v in nums]
    cand = [v for v in cand if v is not None]
    if len(cand) < 2:
        return None
    a, b = cand[0], cand[1]
    if a == b:
        return None
    return (max(a, b), min(a, b))


CCY_RE = re.compile(r"\b(" + "|".join(CCYS) + r")\b")


def ccy_of(text):
    m = CCY_RE.search(text)
    if m:
        return m.group(1), text[m.end():]
    for jp, code in JPNAME.items():
        if jp in text:
            return code, text.split(jp, 1)[1]
    for en, code in ENNAME.items():
        if en in text:
            tail = text.split(en, 1)[1]
            return code, tail
    return None, None


def rows_from_html(text):
    text = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", text, flags=re.S | re.I)
    return [re.sub(r"<[^>]+>", " ", r) for r in re.split(r"<tr[^>]*>", text)]


def pdf_text(raw):
    import io
    from pypdf import PdfReader
    r = PdfReader(io.BytesIO(raw))
    return "\n".join((p.extract_text() or "") for p in r.pages)


def parse_mizuho_text(text):
    """みずほ fx-quotation 表のテキストからTTS/TTBを抽出。

    実際の行形式（reader抽出、値は昇順の5スロット、欠測は -------- ）:
      USD 米ドル 159.37 161.37 162.37 163.37 165.37
      →  [現金買, TTB, 仲値, TTS, 現金売]
      CNY 中国元 -------- 23.56 23.86 24.16 --------
      KRW (100) 韓国ウォン 9.21 -------- -------- -------- 12.21  (TTS/TTB非公表)
    スロット2=TTB、スロット4=TTS を採用。存在する数値が昇順でない行は
    レイアウト変更とみなして捨てる。"""
    rates = {}
    for line in text.splitlines():
        line = " ".join(line.split())
        ccy, tail = ccy_of(line)
        if not ccy or ccy in rates:
            continue
        tail = tail.replace("（", "(").replace("）", ")")
        tail = re.sub(r"\(\s*100\s*\)", " ", tail)
        toks = re.findall(r"-{3,}|\d+(?:\.\d+)?", tail.replace(",", ""))
        if len(toks) < 5:
            continue
        slots = toks[:5]
        vals = [None if t.startswith("-") else normalize(ccy, float(t)) for t in slots]
        present = [v for v in vals if v is not None]
        if any(v is None for v in present) or present != sorted(present):
            print("mizuho row rejected (not ascending)", ccy, slots)
            continue
        ttb, tts = vals[1], vals[3]
        if tts is not None and ttb is not None and tts > ttb:
            rates[ccy] = {"tts": tts, "ttb": ttb}
            print("mizuho row", ccy, slots, "-> tts", tts, "ttb", ttb)
        elif tts is not None and ttb is None and vals[2] is not None:
            # TTSのみ公表（例: PHP は仲値とTTSだけ）。仲値の存在で列ずれでないことを確認
            rates[ccy] = {"tts": tts}
            print("mizuho row (TTS only)", ccy, slots, "-> tts", tts)
        else:
            print("mizuho row skipped (no TTS/TTB published)", ccy, slots)
    # 「ご参考」セクション: 参考相場（単一値）。例: "> TWD 新台湾ドル 5.05 円"
    for line in text.splitlines():
        line = " ".join(line.split())
        m = re.match(r">?\s*([A-Z]{3})\s*(?:\(\s*100\s*\))?\s+\S+\s+([\d.]+)\s*円", line)
        if not m:
            continue
        ccy = m.group(1)
        if ccy not in SANE or ccy in rates:
            continue
        v = normalize(ccy, float(m.group(2)))
        if v:
            rates[ccy] = {"ref": v}
            print("mizuho ref", ccy, v, "raw:", line[:80])
    return rates


def guess_asof(hour):
    """基準日が取れないソース用：JSTでhour時以降なら今日、それ以前は不明(None)。"""
    now = datetime.datetime.now(JST)
    return now.strftime("%Y-%m-%d") if now.hour >= hour else None


def page_date(text, max_back=10):
    """ページ本文から「直近の日付」を探す（2026年12月11日 / 2026/12/11 / 2026.12.11）。"""
    today = datetime.datetime.now(JST).date()
    best = None
    for y, m, d in re.findall(r"(20\d\d)\s*[年/.\-]\s*(\d{1,2})\s*[月/.\-]\s*(\d{1,2})", text):
        try:
            dt = datetime.date(int(y), int(m), int(d))
        except ValueError:
            continue
        if 0 <= (today - dt).days <= max_back and (best is None or dt > best):
            best = dt
    return best.isoformat() if best else None


def get_mizuho(out, errors, meta):
    last = None
    # 0) 公表PDF（日付入りURLが予測可能）
    today = datetime.datetime.now(JST)
    ymd = today.strftime("%y%m%d")
    dated = today.strftime("%Y-%m-%d")
    pdf_urls = [
        f"https://www.mizuhobank.co.jp/market/historical/backnumber_b/pdf/fx-quotation{ymd}.pdf",
        "https://www.mizuhobank.co.jp/market/pdf/fx-quotation.pdf",
        "https://www.mizuhobank.co.jp/market/pdf/relatedrate.pdf",
    ]
    for url in pdf_urls:
        try:
            raw = fetch(url, referer="https://www.mizuhobank.co.jp/market/index.html")
            print("--- mizuho pdf", url, "bytes", len(raw), "magic", raw[:5])
            if raw[:4] != b"%PDF":
                last = f"{url}: not a PDF"
                continue
            text = pdf_text(raw)
            rates = parse_mizuho_text(text)
            if rates:
                print("mizuho pdf parsed:", rates)
                out["mizuho"] = rates
                meta["mizuho"] = {"asof": dated if ymd in url else guess_asof(10)}
                return
            last = f"{url}: pdf parsed 0 rows"
        except Exception as e:
            last = f"{url}: {e!r}"
            print("mizuho pdf fail", last)
    # 0.5) 読み取りプロキシ経由（みずほは全クラウドIPを遮断しているため別経路で取得）
    for target in (
        f"https://www.mizuhobank.co.jp/market/historical/backnumber_b/pdf/fx-quotation{ymd}.pdf",
        "https://www.mizuhobank.co.jp/market/csv/quote.csv",
        "https://www.mizuhobank.co.jp/market/quote.csv",
    ):
        url = "https://r.jina.ai/" + target
        try:
            text = fetch(url, timeout=60).decode("utf-8", errors="replace")
            print("--- mizuho via reader", target, "len", len(text))
            rates = parse_mizuho_text(text)
            if len(rates) >= 2:
                print("mizuho via reader parsed:", rates)
                out["mizuho"] = rates
                meta["mizuho"] = {"asof": dated if ymd in target else guess_asof(10)}
                return
            last = f"reader {target}: parsed {len(rates)}"
        except Exception as e:
            last = f"reader {target}: {e!r}"
            print("mizuho reader fail", last)
    # 0.7) 転載サイトの探索（構造確認用ログ）
    try:
        html = decode_jp(fetch("https://fx.sauda.net/"))
        links = re.findall(r'href="([^"]+)"[^>]*>([^<]{0,40})', html)
        hits = [(h, t) for h, t in links if "mizuho" in h.lower() or "みずほ" in t]
        print("sauda probe hits:", hits[:10])
        m = re.search(r"<title>([^<]+)</title>", html)
        print("sauda title:", m.group(1) if m else "?")
    except Exception as e:
        print("sauda probe fail", repr(e))
    # 1) 素のHTTP（速い）
    for url in (
        "https://www.mizuhobank.co.jp/market/csv/quote.csv",
        "https://www.mizuhobank.co.jp/market/quote.csv",
    ):
        try:
            text = decode_jp(fetch(url, referer="https://www.mizuhobank.co.jp/market/index.html"))
            rates = parse_lines(text)
            if rates:
                print("mizuho via urllib", url, rates)
                out["mizuho"] = rates
                meta["mizuho"] = {"asof": page_date(text) or guess_asof(10)}
                return
            last = f"{url}: parsed 0 rows"
        except Exception as e:
            last = f"{url}: {e!r}"
            print("mizuho urllib fail", last)
    # 2) 実ブラウザ
    for url in (
        "https://www.mizuhobank.co.jp/market/csv/quote.csv",
        "https://www.mizuhobank.co.jp/market/quote.csv",
        "https://www.mizuhobank.co.jp/market/quote.html",
        "https://www.mizuhobank.co.jp/market/index.html",
    ):
        try:
            html, text = browser_page(url, pre_url="https://www.mizuhobank.co.jp/market/index.html")
            rates = parse_lines(text)
            print("--- mizuho browser", url, "textlen", len(text), "parsed", sorted(rates))
            if not rates:
                print("mizuho text head:", " / ".join(text.splitlines()[:12])[:400])
            if rates:
                out["mizuho"] = rates
                meta["mizuho"] = {"asof": page_date(text) or guess_asof(10)}
                return
            last = f"{url}: browser parsed 0 rows"
        except Exception as e:
            last = f"{url}: browser {e!r}"
            print("mizuho browser fail", last)
    errors["mizuho"] = last or "no candidate worked"


def get_mufg(out, errors, meta):
    """MURC 対顧客電信相場。行末の注記: *1=100通貨単位 / *2=TTBは参考相場 /
    *3=参考相場・100通貨単位（IDR） / *4=オフショア人民元。注記の数字を値と誤読しないよう除去する。"""
    try:
        raw = fetch("https://www.murc-kawasesouba.jp/fx/index.php")
        text = decode_jp(raw)
        rates = {}
        for row in rows_from_html(text):
            plain = " ".join(row.split())
            ccy, tail = ccy_of(plain)
            if not ccy:
                # デバッグ: 通貨コードらしき行を記録
                if re.search(r"\b[A-Z]{3}\b\s+\d", plain):
                    print("murc unmatched:", plain[:110])
                continue
            if ccy in rates:
                continue
            marks = set(re.findall(r"\*\s*(\d)", tail))
            tail = re.sub(r"\*\s*\d", " ", tail)
            nums = floats_in(tail)
            pair = parse_pair(ccy, nums[:2]) if len(nums) >= 2 else None
            if pair:
                entry = {"tts": pair[0], "ttb": pair[1]}
                if "3" in marks:
                    entry["is_ref"] = True       # 売買とも参考相場
                elif "2" in marks:
                    entry["ttb_is_ref"] = True   # TTBのみ参考相場
                rates[ccy] = entry
                print("murc", ccy, pair, sorted(marks), "raw:", plain[:110])
        missing = [c for c in CCYS if c not in rates]
        if missing:
            print("murc missing:", missing)
        if rates:
            out["mufg"] = rates
            plain_all = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", text, flags=re.S | re.I)
            plain_all = re.sub(r"<[^>]+>", " ", plain_all)
            asof = page_date(plain_all)
            print("murc page date:", asof)
            meta["mufg"] = {"asof": asof or guess_asof(11)}
        else:
            errors["mufg"] = "parse: no rows matched"
    except Exception as e:
        errors["mufg"] = repr(e)


def parse_smbc_pdf(text):
    """SMBC公示相場PDF（EXCHANGE QUOTATIONS）のパース。

    行形式: "COUNTRY  CCY UNIT [CROSS参考値] T.T.S ACCEPT T.T.B D.D.B CASH-S CASH-B D/P"
    USDのみCROSS列が無い。欠測は UNQUOTE。値は UNIT（1 or 100）通貨あたりの円。"""
    rates = {}
    for line in text.splitlines():
        line = " ".join(line.split())
        m = re.search(r"\b([A-Z]{3})\s+(1|100)\s+(.+)$", line)
        if not m:
            continue
        ccy, unit = m.group(1), int(m.group(2))
        if ccy not in SANE or ccy in rates:
            continue
        toks = re.findall(r"UNQUOTE|\d+(?:\.\d+)?", m.group(3))
        if len(toks) < 7:
            continue
        cols = toks if ccy == "USD" else toks[1:]  # USD以外は先頭がクロス参考値
        if len(cols) < 3:
            continue

        def val(i):
            t = cols[i]
            if t == "UNQUOTE":
                return None
            v = float(t) / unit
            lo, hi = SANE[ccy]
            return v if lo <= v <= hi else None

        tts, ttb = val(0), val(2)
        if tts is not None and ttb is not None and tts <= ttb:
            print("smbc pdf row rejected (tts<=ttb)", ccy, cols[:4])
            continue
        entry = {}
        if tts is not None:
            entry["tts"] = tts
        if ttb is not None:
            entry["ttb"] = ttb
        if entry:
            rates[ccy] = entry
            print("smbc pdf", ccy, "unit", unit, "->", entry)
    return rates


def get_smbc(out, errors, meta):
    last = None
    # 0) 公示相場PDF（日付入りURL・IP制限なし）
    for back in range(0, 6):
        d = (datetime.datetime.now(JST) - datetime.timedelta(days=back)).strftime("%Y%m%d")
        pdf_url = f"https://www.smbc.co.jp/market/backnumber/fixing/pdf_daily/now/fixing{d}{d}.pdf"
        try:
            raw = fetch(pdf_url, timeout=30)
            if raw[:4] != b"%PDF":
                last = f"{pdf_url}: not a PDF"
                continue
            rates = parse_smbc_pdf(pdf_text(raw))
            if len(rates) >= 3:
                print("smbc via fixing pdf", d, sorted(rates))
                out["smbc"] = rates
                meta["smbc"] = {"asof": f"{d[:4]}-{d[4:6]}-{d[6:]}"}
                return
            last = f"{pdf_url}: parsed {len(rates)}"
        except Exception as e:
            last = f"{pdf_url}: {e!r}"
            print("smbc pdf fail", last)
    candidates = []
    # 実ブラウザでトップからリンク探索（SMBCのメニューはJSレンダリング）
    for top in ("https://www.smbc.co.jp/kojin/", "https://www.smbc.co.jp/"):
        try:
            links = browser_links(top)
            for l in links:
                h, t = l.get("h", ""), l.get("t", "")
                if re.search(r"kawase|souba|soba", h, re.I) or re.search(r"為替|相場", t):
                    if h.startswith("http") and h not in candidates:
                        candidates.append(h)
            print("smbc discovered:", candidates[:15])
            if candidates:
                break
        except Exception as e:
            print("smbc top browser fail", top, repr(e))
    candidates += [
        "https://www.smbc.co.jp/kojin/kinri/kawase.html",
        "https://www.smbc.co.jp/kojin/kawase/",
    ]
    for url in candidates[:8]:
        try:
            html, text = browser_page(url, wait_ms=5000)
            rates = parse_lines(text)
            print("--- smbc browser", url, "parsed", sorted(rates))
            if not rates:
                print("smbc text head:", " / ".join(text.splitlines()[:10])[:300])
            if len(rates) >= 2:
                out["smbc"] = rates
                meta["smbc"] = {"asof": page_date(text) or guess_asof(10)}
                return
            last = f"{url}: parsed {len(rates)} rows"
        except Exception as e:
            last = f"{url}: {e!r}"
            print("smbc fail", last)
    errors["smbc"] = last or "no candidate worked"


SBI_URL = "https://www.remit.co.jp/kaigaisoukin/exchangeratecommission/exchange/"
# 通貨切替後、hidden input[name=json] がAjax応答で書き換わるのを待つ
_SBI_WAIT_JS = """(old) => {
  const el = document.querySelector('.form-exchange [name="json"]');
  return !!el && !!el.value && el.value !== old && !document.querySelector('.form-exchange .loading');
}"""


def get_sbi(out, errors, meta):
    """SBIレミットの為替レート（送金時の適用レート。手数料は別建ての定額）。

    為替レートページのフォームは hidden input[name=json] に
    {"last_update": "...", "rate": <1円あたりの外貨額>, "rates": {...}} を持ち、
    通貨セレクトを切り替えるとAjaxで同じ形のJSONに置き換わる。
    表示文言（例 "100JPY = 0.6187USD"）は桁を切り捨てているため、JSONの rate を使う。"""
    page = None
    try:
        for attempt in (1, 2):  # 表示が遅い・一時的なエラーのときは1回だけ開き直す
            page = new_page()
            try:
                page.goto(SBI_URL, wait_until="domcontentloaded", timeout=60000)
                page.wait_for_selector('.form-exchange [name="json"]', state="attached", timeout=30000)
                break
            except Exception as e:
                print("sbi load fail", attempt, repr(e)[:200])
                try:
                    print("sbi page:", page.title(), "|", page.evaluate(
                        "document.body ? document.body.innerText.slice(0, 200) : ''").replace("\n", " / "))
                except Exception:
                    pass
                page.close()
                page = None
                if attempt == 2:
                    raise
                time.sleep(8)
        page.wait_for_timeout(1500)
        opts = page.eval_on_selector_all('select[name="currency"] option', "els=>els.map(e=>e.value)")
        print("sbi options:", opts)
        rates, stamps = {}, []
        for ccy in CCYS:
            if ccy not in opts:
                continue
            try:
                cur = page.eval_on_selector('select[name="currency"]', "e=>e.value")
                old = page.eval_on_selector('.form-exchange [name="json"]', "e=>e.value")
                if cur != ccy:
                    page.select_option('select[name="currency"]', ccy)
                    page.wait_for_function(_SBI_WAIT_JS, arg=old, timeout=20000)
                    page.wait_for_timeout(300)
                j = json.loads(page.eval_on_selector('.form-exchange [name="json"]', "e=>e.value"))
                per_jpy = float(j["rate"])            # 1円 → 外貨
                v = 1.0 / per_jpy                     # 外貨1単位あたりの円
                lo, hi = SANE[ccy]
                shown = page.inner_text('[data-text="rate"]')
                print("sbi", ccy, "rate", per_jpy, "->", round(v, 6), "| shown:", shown, "| last_update:", j.get("last_update"))
                if not (lo <= v <= hi):
                    print("sbi out of range", ccy, v)
                    continue
                # 表示文言との突き合わせ（意味が変わっていないかの安全確認）
                m = re.search(r"([\d.]+)\s*JPY\s*=\s*([\d.]+)\s*" + ccy, shown.replace(",", ""))
                if m and float(m.group(2)) > 0:
                    vt = float(m.group(1)) / float(m.group(2))
                    if abs(vt - v) / v > 0.01:
                        print("sbi shown/json mismatch", ccy, vt, v)
                        continue
                rates[ccy] = {"tts": v}
                if j.get("last_update"):
                    stamps.append(str(j["last_update"]))
            except Exception as e:
                print("sbi fail", ccy, repr(e)[:200])
        if len(rates) >= 2:
            out["sbi"] = rates
            lu = max(stamps) if stamps else None
            m = re.match(r"(\d{4})[-/](\d{2})[-/](\d{2})[ T](\d{2}):(\d{2})", lu or "")
            info = {"asof": guess_asof(0)}
            if m:
                info = {"asof": f"{m.group(1)}-{m.group(2)}-{m.group(3)}",
                        "asof_time": f"{m.group(1)}-{m.group(2)}-{m.group(3)} {m.group(4)}:{m.group(5)}"}
            meta["sbi"] = info
        else:
            errors["sbi"] = f"parsed {len(rates)} currencies"
    except Exception as e:
        errors["sbi"] = repr(e)[:300]
    finally:
        if page is not None:
            try:
                page.close()
            except Exception:
                pass


WISE_SEND = 100000  # 手数料率を求める試算額（円）
WISE_PAYOUT_PREF = ("BANK_TRANSFER", "DIRECT_DEBIT", "SWIFT", "BALANCE")


def wise_price(ccy):
    """Wiseの料金API（ログイン不要）から、銀行振込で入金→相手の銀行口座へ送金する場合の
    中値・変動手数料・固定手数料を返す。"""
    url = ("https://wise.com/gateway/v1/price?sourceAmount=%d&sourceCurrency=JPY"
           "&targetCurrency=%s&profileType=PERSONAL" % (WISE_SEND, ccy))
    arr = json.loads(fetch(url, timeout=20, accept="application/json").decode("utf-8"))
    for want in WISE_PAYOUT_PREF:
        for o in arr:
            if o.get("payInMethod") == "BANK_TRANSFER" and o.get("payOutMethod") == want:
                return o
    return None


def get_wise(out, errors, meta):
    """Wise：中値（mid）と「TTS相当」（tts）。

    Wiseは中値で両替し、手数料を「変動%＋固定額」で別途取る。
    TTS相当＝変動手数料だけを為替レートに織り込んだ実効レート（円/外貨）。
    固定手数料は銀行の送金手数料と同様にレートに含めない（fee_flatとして記録）。
      受取額 = (送金額 − 固定 − 変動) × 中値(外貨/円)
      → TTS相当 = 中値(円/外貨) × (送金額 − 固定) / (送金額 − 固定 − 変動)"""
    rates = {}
    last = None
    for ccy in CCYS:
        entry = {}
        try:
            o = wise_price(ccy)
            if o and o.get("midRate"):
                mid = 1.0 / float(o["midRate"])
                src = float(o.get("sourceAmount") or WISE_SEND)
                flat = float(o.get("flatFee") or 0)
                var = float(o.get("variableFee") or 0)
                base = src - flat
                if base > var > 0:
                    entry = {"mid": mid, "tts": mid * base / (base - var),
                             "fee_pct": o.get("variableFeePercent"), "fee_flat": flat,
                             "payout": o.get("payOutMethod")}
                else:
                    entry = {"mid": mid}
        except Exception as e:
            last = f"price {ccy}: {e!r}"
            print("wise price fail", ccy, repr(e)[:160])
        if "mid" not in entry:
            try:
                j = json.loads(fetch(f"https://wise.com/rates/live?source={ccy}&target=JPY",
                                     timeout=20, accept="application/json").decode("utf-8"))
                entry["mid"] = float(j["value"])
            except Exception as e:
                last = f"live {ccy}: {e!r}"
                print("wise live fail", ccy, repr(e)[:160])
        lo, hi = SANE[ccy]
        if entry.get("mid") and lo <= entry["mid"] <= hi:
            if entry.get("tts") and not (entry["mid"] <= entry["tts"] <= entry["mid"] * 1.1):
                print("wise tts rejected", ccy, entry)
                entry.pop("tts", None)
            rates[ccy] = entry
            print("wise", ccy, {k: (round(v, 6) if isinstance(v, float) else v) for k, v in entry.items()})
    if len(rates) >= 3:
        out["wise"] = rates
        meta["wise"] = {"asof": guess_asof(0)}
        return
    # フォールバック: 公開ミッドマーケットAPI（中値のみ）
    try:
        data = json.loads(fetch("https://open.er-api.com/v6/latest/JPY", timeout=20).decode())
        rr = data.get("rates") or {}
        fb = {}
        for ccy in CCYS:
            if rr.get(ccy):
                fb[ccy] = {"mid": 1.0 / float(rr[ccy])}
        if fb:
            out["wise"] = fb
            meta["wise"] = {"asof": guess_asof(0), "note": "mid via open.er-api.com"}
            print("wise fallback er-api:", {k: round(v['mid'], 4) for k, v in fb.items()})
            return
    except Exception as e:
        last = f"er-api: {e!r}"
    errors["wise"] = last or "all failed"


# ---------------------------------------------------------------- 履歴 ----
def r6(v):
    return float(f"{v:.6g}")


def round_rates(rates):
    """値を有効6桁に丸める（JSONの見た目と差分を安定させる）。フラグ等はそのまま。"""
    res = {}
    for ccy, e in rates.items():
        res[ccy] = {k: (r6(v) if isinstance(v, float) else v) for k, v in e.items()}
    return res


def compact(rates):
    """履歴用：レート値と参考相場フラグだけ残す。"""
    res = {}
    for ccy, e in rates.items():
        if ccy not in SANE or not isinstance(e, dict):
            continue
        o = {k: r6(float(e[k])) for k in ("tts", "ttb", "ref", "mid") if isinstance(e.get(k), (int, float))}
        for k in ("is_ref", "ttb_is_ref"):
            if e.get(k):
                o[k] = True
        if o:
            res[ccy] = o
    return res


def hist_path(year):
    return os.path.join(HIST_DIR, f"{year}.json")


def load_year(year):
    try:
        with open(hist_path(year), encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_year(year, data):
    """1日1行のJSON（git差分が読みやすい）。"""
    os.makedirs(HIST_DIR, exist_ok=True)
    lines = [json.dumps(k) + ":" + json.dumps(data[k], ensure_ascii=False, separators=(",", ":"), sort_keys=True)
             for k in sorted(data)]
    with open(hist_path(year), "w", encoding="utf-8") as f:
        f.write("{\n" + ",\n".join(lines) + "\n}\n")


def all_years():
    try:
        return sorted(fn[:4] for fn in os.listdir(HIST_DIR) if re.fullmatch(r"\d{4}\.json", fn))
    except FileNotFoundError:
        return []


def best_tts(day_b, ccy):
    """その日の最安（TTS系：各行TTS・SBI・Wise TTS相当。参考相場・中値は除く）。"""
    cands = []
    for p in PROVIDERS:
        e = (day_b.get(p) or {}).get(ccy) or {}
        if isinstance(e.get("tts"), (int, float)) and not e.get("is_ref"):
            cands.append((e["tts"], p))
    if not cands:
        return []
    lo = min(v for v, _ in cands)
    return [p for v, p in cands if v == lo]


CSV_COLS = ["日付", "通貨", "単位",
            "みずほTTS", "みずほTTB", "みずほ参考",
            "三菱UFJ TTS", "三菱UFJ TTB", "三井住友TTS", "三井住友TTB",
            "SBIレミット", "Wise TTS相当", "Wise中値", "最安（TTS系）"]


def write_csv_and_index(stamp):
    """全年分の履歴から history.csv（日付×通貨の横持ち・表示単位）と index.json を作る。"""
    years = all_years()
    rows, first, last = [], None, None
    for y in years:
        data = load_year(y)
        for d in sorted(data):
            b = data[d].get("b") or {}
            first = first or d
            last = d
            for ccy in CCYS:
                unit = UNIT.get(ccy, 1)

                def g(p, k):
                    v = ((b.get(p) or {}).get(ccy) or {}).get(k)
                    return f"{v * unit:.6g}" if isinstance(v, (int, float)) else ""

                vals = [g("mizuho", "tts"), g("mizuho", "ttb"), g("mizuho", "ref"),
                        g("mufg", "tts"), g("mufg", "ttb"), g("smbc", "tts"), g("smbc", "ttb"),
                        g("sbi", "tts"), g("wise", "tts"), g("wise", "mid")]
                if not any(vals):
                    continue
                best = "・".join(JPNAME_PROV[p] for p in best_tts(b, ccy))
                rows.append([d, ccy, unit] + vals + [best])
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\n")
    w.writerow(CSV_COLS)
    w.writerows(rows)
    with open(CSV_OUT, "w", encoding="utf-8-sig") as f:
        f.write(buf.getvalue())
    with open(os.path.join(HIST_DIR, "index.json"), "w", encoding="utf-8") as f:
        json.dump({"years": years, "first": first, "last": last, "updated": stamp,
                   "units": UNIT, "currencies": CCYS}, f, ensure_ascii=False)
        f.write("\n")
    print("history csv rows:", len(rows), "range:", first, "-", last)


def update_history(banks, now, max_back=7):
    """各ソースの基準日（asof）の日次スナップショットを、その日の最新値で上書きする。
    基準日が不明なソースや、古すぎる（前回値の持ち越し）ものは記録しない。
    土日は記録しない（平日のスケジュールが深夜に遅れて走った分で、SBI・Wiseだけの日ができるため）。"""
    today = now.date()
    stamp = now.strftime("%Y-%m-%d %H:%M")
    by_date = {}
    for p in PROVIDERS:
        info = banks.get(p) or {}
        d = (info.get("asof") or "")[:10]
        if not info.get("rates") or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", d):
            continue
        dd = datetime.date.fromisoformat(d)
        if not (0 <= (today - dd).days <= max_back) or dd.weekday() >= 5:
            continue
        c = compact(info["rates"])
        if c:
            by_date.setdefault(d, {})[p] = c
    cache = {}
    for d, provs in sorted(by_date.items()):
        y = d[:4]
        if y not in cache:
            cache[y] = load_year(y)
        day = cache[y].setdefault(d, {"b": {}})
        changed = False
        for p, c in provs.items():
            if day["b"].get(p) != c:
                day["b"][p] = c
                changed = True
        if changed or "t" not in day:
            day["t"] = stamp
            print("history", d, "updated:", sorted(provs))
    for y, data in cache.items():
        save_year(y, data)
    write_csv_and_index(stamp)


def main():
    now = datetime.datetime.now(JST)
    out, errors, meta = {}, {}, {}
    # 前回値の読み込み（失敗したソースは前回値を残す）
    prev = {}
    try:
        with open(OUT, encoding="utf-8") as f:
            prev = json.load(f).get("banks", {})
    except Exception:
        pass
    # みずほは当日分が取れていれば再取得しない（読み取りプロキシの回数制限を避ける）
    skip = set()
    if (prev.get("mizuho") or {}).get("asof") == now.strftime("%Y-%m-%d"):
        skip.add("mizuho")
        print("mizuho: today's rates already fetched, skipping")
    try:
        for name, fn in (("mizuho", get_mizuho), ("mufg", get_mufg), ("smbc", get_smbc),
                         ("sbi", get_sbi), ("wise", get_wise)):
            if name in skip:
                continue
            try:
                fn(out, errors, meta)
            except Exception as e:  # 1ソースの想定外エラーで全体を止めない
                errors[name] = f"unexpected: {e!r}"[:300]
                print("unexpected error in", name, repr(e))
    finally:
        close_browser()

    stamp = now.strftime("%Y-%m-%d %H:%M")
    banks = {}
    for b in PROVIDERS:
        if b in out:
            banks[b] = {"rates": round_rates(out[b]), "fetched": stamp}
            banks[b].update({k: v for k, v in (meta.get(b) or {}).items() if v})
        elif b in prev and prev[b].get("rates"):
            banks[b] = prev[b]  # 前回値を維持（fetched/asofは古いまま）
    doc = {
        "updated": stamp,
        "updated_iso": now.isoformat(),
        "currencies": CCYS,
        "banks": banks,
        "errors": errors,
    }
    with open(OUT, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False, indent=1)
    try:
        update_history(banks, now)
    except Exception as e:
        print("history update failed:", repr(e))
    print("=== summary ===")
    for b in PROVIDERS:
        got = sorted(out.get(b, {}).keys())
        print(b, "OK:", got, "| asof:", (banks.get(b) or {}).get("asof"), "| error:", errors.get(b, "-"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
