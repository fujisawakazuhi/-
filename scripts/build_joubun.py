#!/usr/bin/env python3
"""プチ勉強カードの「参照条文」データ生成（e-Gov 法令API）

科目ごとの petit-data.js（SUBJECTS）から各カードの j: [...]（参照条文）を集め、
該当する条文を e-Gov から取得して、同じフォルダの joubun.js に書き出す。
joubun.js は window.PETIT_JOUBUN["<フォルダ名>"] に入れる（shiho/petit.html が全科目分を読む）。
取得・整形は scripts/build_sandan.py の関数を使う。

参照の書き方（j の各要素。科目ごとの既定の法令は SUBJECTS の "" を参照）
  "114"          既定の法令の114条（全体）
  "114-2"        114条2項
  "115-1-3"      115条1項3号
  "338-1-柱"     338条1項柱書（号を除いた本文だけ）
  "220-1-4-ニ"   220条1項4号ニ
  "381の2-1"     381条の2第1項
  "民:423の6"    既定以外の法令は「略称:」を付ける（略称は SUBJECTS を参照）

内容に変化がなければファイルは書き換えない。
参照先の条・項・号が見つからないときは何も書かずに失敗する（カードの書き間違いや改正での条ずれに気づくため）。
"""
import json, os, re, sys, datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import build_sandan as B  # noqa: E402  e-Gov の取得と本文整形を共用

# 法令: キー → (表示名, 法令名, 法令ID)
LAWS = {
    "minso": ("民訴", "民事訴訟法", "408AC0000000109"),
    "kaisha": ("会社法", "会社法", "417AC0000000086"),
    "minpo": ("民法", "民法", "129AC0000000089"),
    "saibansho": ("裁判所法", "裁判所法", "322AC0000000059"),
    "chusai": ("仲裁法", "仲裁法", "415AC0000000138"),
    "minshitsu": ("民執", "民事執行法", "354AC0000000004"),
    "hiyo": ("民訴費用法", "民事訴訟費用等に関する法律", "346AC0000000040"),
    "shintaku": ("信託法", "信託法", "418AC0000000108"),
    "shakuchi": ("借地借家法", "借地借家法", "403AC0000000090"),
    "kenpo": ("憲法", "日本国憲法", "321CONSTITUTION"),
    "keiho": ("刑法", "刑法", "140AC0000000045"),
    "keiso": ("刑訴", "刑事訴訟法", "323AC0000000131"),
    "keishoku": ("警職法", "警察官職務執行法", "323AC0000000136"),
    "gyoso": ("行訴法", "行政事件訴訟法", "337AC0000000139"),
    "gyotetsu": ("行手法", "行政手続法", "405AC0000000088"),
    "gyoshin": ("行審法", "行政不服審査法", "426AC0000000068"),
    "kokubai": ("国賠法", "国家賠償法", "322AC0000000125"),
    "daishikko": ("代執行法", "行政代執行法", "323AC0000000043"),
    "shoho": ("商法", "商法", "132AC0000000048"),
    "tegata": ("手形法", "手形法", "307AC0000000020"),
    "kogitte": ("小切手法", "小切手法", "308AC0000000057"),
}
# 科目: フォルダ → {略称: 法令キー}（"" がその科目の既定の法令）
SUBJECTS = {
    "shiho/minso": {"": "minso", "民": "minpo", "裁": "saibansho", "仲": "chusai",
                    "執": "minshitsu", "費": "hiyo", "信": "shintaku", "借": "shakuchi"},
    "shiho/kaisha": {"": "kaisha", "民": "minpo", "民訴": "minso", "商": "shoho", "手": "tegata", "小": "kogitte"},
    "shiho/kenpo": {"": "kenpo", "国賠": "kokubai", "刑訴": "keiso", "民": "minpo", "刑": "keiho", "行訴": "gyoso"},
    "shiho/minpo": {"": "minpo", "借": "shakuchi", "民訴": "minso"},
    "shiho/keiho": {"": "keiho", "刑訴": "keiso"},
    "shiho/keiso": {"": "keiso", "憲": "kenpo", "刑": "keiho", "警職": "keishoku"},
    "shiho/gyosei": {"": "gyoso", "行手": "gyotetsu", "行審": "gyoshin", "国賠": "kokubai",
                     "憲": "kenpo", "代執": "daishikko", "民": "minpo"},
}
REF = re.compile(r"^(?:(?P<law>[^:]+):)?(?P<art>\d+(?:の\d+)*)"
                 r"(?:-(?P<para>\d+)(?:-(?P<item>柱|\d+(?:の\d+)*)(?:-(?P<sub>[ァ-ヶ]+))?)?)?$")
JST = datetime.timezone(datetime.timedelta(hours=9))
HEAD = ("/* プチ勉強の参照条文データ（自動生成：scripts/build_joubun.py）。手で編集しないこと。\n"
        "   出典：e-Gov法令検索 https://laws.e-gov.go.jp/ */\n")

_cache = {}


def law_articles(key):
    """法令キー → (条番号 → Article要素, 改正情報)。同じ法令は一度だけ取得する"""
    if key not in _cache:
        short, title, law_id = LAWS[key]
        print(f"[{title}] {law_id}")
        law_el, meta = B.fetch_law(law_id)
        body = law_el.find(".//MainProvision")
        ri = (meta or {}).get("revision_info") or {}
        arts = {a.get("Num"): a for a in body.iter("Article")}
        # 手形法 79〜94条・小切手法 63〜81条のように、制定時の附則（改正法の附則ではないもの）に
        # 置かれた条文も参照できるようにする。本則と番号が重なるものは本則を優先する。
        for sp in law_el.iter("SupplProvision"):
            if sp.get("AmendLawNum"):
                continue
            for a in sp.iter("Article"):
                arts.setdefault(a.get("Num"), a)
        _cache[key] = (arts,
                       {"rev": ri.get("amendment_law_num") or "",
                        "enf": (ri.get("amendment_enforcement_date") or "")[:10]})
    return _cache[key]


def refs_in(data_path):
    src = open(data_path, encoding="utf-8").read()
    refs = []
    for m in re.finditer(r"\bj:\s*\[([^\]]*)\]", src):
        refs += re.findall(r'"([^"]+)"', m.group(1))
    return sorted(set(refs))


def caption(a):
    c = B.text_of(a.find("ArticleCaption"))
    return re.sub(r"^[（(](.*)[）)]$", r"\1", c)


def art_data(a, keep):
    """条を {c: 見出し, np: 項の数, p: [{n, s, i: [{n, t, s, u: [...]}]}]} にする。
    keep: None なら条全体。{項番号: None（号すべて）| 号番号の集合} ならその項・号だけ残す。"""
    paras = []
    allp = a.findall("Paragraph")
    for p in allp:
        pn = p.get("Num")
        if keep is not None and pn not in keep:
            continue
        only = None if keep is None else keep[pn]
        items = []
        for it in p.findall("Item"):
            if only is not None and it.get("Num") not in only:
                continue
            d = {"n": it.get("Num"), "t": B.text_of(it.find("ItemTitle")),
                 "s": B.sent_text(it.find("ItemSentence"))}
            subs = [{"n": s.get("Num"), "t": B.text_of(s.find("Subitem1Title")),
                     "s": B.sent_text(s.find("Subitem1Sentence"))} for s in it.findall("Subitem1")]
            if subs:
                d["u"] = subs
            items.append(d)
        d = {"n": pn, "s": B.sent_text(p.find("ParagraphSentence"))}
        if items:
            d["i"] = items
        paras.append(d)
    return {"c": caption(a), "np": len(allp), "p": paras}


def check(ref, m, a):
    """参照先が実在するか。問題があればメッセージを返す"""
    para, item, sub = m.group("para"), m.group("item"), m.group("sub")
    if not para:
        return None
    p = next((x for x in a.findall("Paragraph") if x.get("Num") == para), None)
    if p is None:
        return f"{ref}: 第{para}項がない"
    if not item or item == "柱":
        return None
    it = next((x for x in p.findall("Item") if x.get("Num") == item.replace("の", "_")), None)
    if it is None:
        return f"{ref}: 第{item}号がない"
    if sub and not any(B.text_of(s.find("Subitem1Title")) == sub for s in it.findall("Subitem1")):
        return f"{ref}: {sub}がない"
    return None


def build(folder, prefixes):
    """科目1つ分のデータ（dict）を作る。問題があれば (None, [エラー]) を返す"""
    data_path = os.path.join(ROOT, folder, "petit-data.js")
    if not os.path.exists(data_path):
        print(f"== {folder}: petit-data.js がないので飛ばす")
        return False, []
    refs = refs_in(data_path)
    print(f"== {folder}: refs {len(refs)}")
    keep, bad = {}, []   # keep[略称][条] = None（条全体）| {項: None（号すべて）| set(号)}
    for r in refs:
        m = REF.match(r)
        pf = (m.group("law") or "") if m else None
        if not m or pf not in prefixes:
            bad.append(f"{r}: 書き方が不正、または略称が未登録")
            continue
        arts = keep.setdefault(pf, {})
        key = m.group("art").replace("の", "_")
        para, item = m.group("para"), m.group("item")
        if para is None:
            arts[key] = None
            continue
        if key in arts and arts[key] is None:
            continue
        paras = arts.setdefault(key, {})
        if item is None:
            paras[para] = None
        elif item == "柱":
            paras.setdefault(para, set())
        else:
            cur = paras.setdefault(para, set())
            if cur is not None:
                cur.add(item.replace("の", "_"))

    data = {"laws": {}, "arts": {}}
    for pf in sorted(keep):
        by_num, info = law_articles(prefixes[pf])
        short, title, law_id = LAWS[prefixes[pf]]
        data["laws"][pf] = {"n": short, "name": title, "id": law_id, **info}
        for key, k in sorted(keep[pf].items()):
            a = by_num.get(key)
            label = (pf + ":" if pf else "") + key.replace("_", "の")
            if a is None:
                bad.append(f"{label}: 条がない")
                continue
            data["arts"][label] = art_data(a, k)
    for r in refs:
        m = REF.match(r)
        pf = (m.group("law") or "") if m else None
        if m and pf in keep:
            a = law_articles(prefixes[pf])[0].get(m.group("art").replace("の", "_"))
            msg = a is not None and check(r, m, a)
            if msg:
                bad.append(msg)
    return (None if bad else data), bad


def load_old(path, key):
    """前回の出力（同じ書き方のもの）を読む。書き方が違えば None（書き直す）"""
    try:
        s = open(path, encoding="utf-8").read()
    except OSError:
        return None
    m = re.search(r'window\.PETIT_JOUBUN\["' + re.escape(key) + r'"\] = (\{.*\});\s*$', s, re.S)
    return json.loads(m.group(1)) if m else None


def main():
    only = sys.argv[1:]
    failed = False
    for folder, prefixes in SUBJECTS.items():
        if only and folder not in only:
            continue
        data, bad = build(folder, prefixes)
        if data is False:
            continue
        if bad:
            print("参照条文の指定に問題があります:", folder)
            for b in bad:
                print("  -", b)
            failed = True
            continue
        out = os.path.join(ROOT, folder, "joubun.js")
        key = os.path.basename(folder)
        old = load_old(out, key)
        if old and {k: v for k, v in old.items() if k != "asof"} == data:
            print("unchanged:", out)
            continue
        data["asof"] = datetime.datetime.now(JST).strftime("%Y-%m-%d")
        with open(out, "w", encoding="utf-8") as f:
            f.write(HEAD + "window.PETIT_JOUBUN = window.PETIT_JOUBUN || {};\n" +
                    'window.PETIT_JOUBUN["' + key + '"] = ' +
                    json.dumps(data, ensure_ascii=False, separators=(",", ":")) + ";\n")
        print("wrote:", out, os.path.getsize(out), "bytes,", len(data["arts"]), "articles")
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
