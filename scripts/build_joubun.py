#!/usr/bin/env python3
"""民訴プチ勉強カードの「参照条文」データ生成（e-Gov 法令API）

shiho/minso/petit-data.js の各カードの j: [...]（参照条文）を集め、
該当する条文を e-Gov から取得して shiho/minso/joubun.js に書き出す。
取得・整形は scripts/build_sandan.py の関数を使う。

参照の書き方（j の各要素）
  "114"          民事訴訟法114条（全体）
  "114-2"        114条2項
  "115-1-3"      115条1項3号
  "338-1-柱"     338条1項柱書（号を除いた本文だけ）
  "220-1-4-ニ"   220条1項4号ニ
  "381の2-1"     381条の2第1項
  "民:423の6"    民訴以外は「略称:」を付ける（略称は LAWS を参照）

内容に変化がなければファイルは書き換えない。
参照先の条・項・号が見つからないときは何も書かずに失敗する（カードの書き間違いや改正での条ずれに気づくため）。
"""
import json, os, re, sys, datetime

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
import build_sandan as B  # noqa: E402  e-Gov の取得と本文整形を共用

DATA = os.path.join(ROOT, "shiho", "minso", "petit-data.js")
OUT = os.path.join(ROOT, "shiho", "minso", "joubun.js")

# 略称: (表示名, 法令名, 法令ID)
LAWS = {
    "":   ("民訴", "民事訴訟法", "408AC0000000109"),
    "民": ("民法", "民法", "129AC0000000089"),
    "裁": ("裁判所法", "裁判所法", "322AC0000000059"),
    "仲": ("仲裁法", "仲裁法", "415AC0000000138"),
    "執": ("民執", "民事執行法", "354AC0000000004"),
    "費": ("民訴費用法", "民事訴訟費用等に関する法律", "346AC0000000040"),
    "信": ("信託法", "信託法", "418AC0000000108"),
    "借": ("借地借家法", "借地借家法", "403AC0000000090"),
}
REF = re.compile(r"^(?:(?P<law>[^:]+):)?(?P<art>\d+(?:の\d+)*)"
                 r"(?:-(?P<para>\d+)(?:-(?P<item>柱|\d+(?:の\d+)*)(?:-(?P<sub>[ァ-ヶ]+))?)?)?$")
JST = datetime.timezone(datetime.timedelta(hours=9))
HEAD = ("/* 民訴プチ勉強の参照条文データ（自動生成：scripts/build_joubun.py）。手で編集しないこと。\n"
        "   出典：e-Gov法令検索 https://laws.e-gov.go.jp/ */\n")


def refs_in_data():
    src = open(DATA, encoding="utf-8").read()
    refs = []
    for m in re.finditer(r"\bj:\s*\[([^\]]*)\]", src):
        refs += re.findall(r'"([^"]+)"', m.group(1))
    return refs


def caption(a):
    c = B.text_of(a.find("ArticleCaption"))
    return re.sub(r"^[（(](.*)[）)]$", r"\1", c)


def art_data(a, keep):
    """条を {c: 見出し, np: 項の数, p: [{n, s, i: [{n, t, s, u: [...]}]}]} にする。
    keep が集合ならその項だけ残す（None なら全部）。"""
    paras = []
    allp = a.findall("Paragraph")
    for p in allp:
        if keep is not None and p.get("Num") not in keep:
            continue
        items = []
        for it in p.findall("Item"):
            d = {"n": it.get("Num"), "t": B.text_of(it.find("ItemTitle")),
                 "s": B.sent_text(it.find("ItemSentence"))}
            subs = [{"n": s.get("Num"), "t": B.text_of(s.find("Subitem1Title")),
                     "s": B.sent_text(s.find("Subitem1Sentence"))} for s in it.findall("Subitem1")]
            if subs:
                d["u"] = subs
            items.append(d)
        d = {"n": p.get("Num"), "s": B.sent_text(p.find("ParagraphSentence"))}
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


def load_old():
    try:
        s = open(OUT, encoding="utf-8").read()
    except OSError:
        return None
    m = re.search(r"window\.PETIT_JOUBUN = (\{.*\});\s*$", s, re.S)
    return json.loads(m.group(1)) if m else None


def main():
    refs = sorted(set(refs_in_data()))
    print("refs:", len(refs))
    need, bad = {}, []  # need[law][art] = 残す項の集合（None は条全体）
    for r in refs:
        m = REF.match(r)
        if not m or (m.group("law") or "") not in LAWS:
            bad.append(f"{r}: 書き方が不正")
            continue
        arts = need.setdefault(m.group("law") or "", {})
        key = m.group("art").replace("の", "_")
        if m.group("para") is None:
            arts[key] = None
        elif key not in arts:
            arts[key] = {m.group("para")}
        elif arts[key] is not None:
            arts[key].add(m.group("para"))

    data = {"laws": {}, "arts": {}}
    for law in sorted(need):
        short, title, law_id = LAWS[law]
        print(f"[{title}] {law_id}")
        law_el, meta = B.fetch_law(law_id)
        body = law_el.find(".//MainProvision")
        by_num = {a.get("Num"): a for a in body.iter("Article")}
        ri = (meta or {}).get("revision_info") or {}
        data["laws"][law] = {"n": short, "name": title, "id": law_id,
                             "rev": ri.get("amendment_law_num") or "",
                             "enf": (ri.get("amendment_enforcement_date") or "")[:10]}
        for key, keep in sorted(need[law].items()):
            a = by_num.get(key)
            if a is None:
                bad.append(f"{law + ':' if law else ''}{key.replace('_', 'の')}: 条がない")
                continue
            data["arts"][(law + ":" if law else "") + key.replace("_", "の")] = art_data(a, keep)
        for r in refs:
            m = REF.match(r)
            if m and (m.group("law") or "") == law:
                a = by_num.get(m.group("art").replace("の", "_"))
                msg = a is not None and check(r, m, a)
                if msg:
                    bad.append(msg)

    if bad:
        print("参照条文の指定に問題があります:")
        for b in bad:
            print("  -", b)
        sys.exit(1)

    old = load_old()
    if old and {k: v for k, v in old.items() if k != "asof"} == data:
        print("unchanged:", OUT)
        return
    data["asof"] = datetime.datetime.now(JST).strftime("%Y-%m-%d")
    with open(OUT, "w", encoding="utf-8") as f:
        f.write(HEAD + "window.PETIT_JOUBUN = " +
                json.dumps(data, ensure_ascii=False, separators=(",", ":")) + ";\n")
    print("wrote:", OUT, os.path.getsize(OUT), "bytes,", len(data["arts"]), "articles")


if __name__ == "__main__":
    main()
