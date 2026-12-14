#!/usr/bin/env python3
"""プチ勉強のレジュメ（分野別のまとめページ）を作る。

  原稿  scripts/resume/<科目キー>.txt
  出力  shiho/<科目キー>/resume.html   … 科目ごとのレジュメ
        shiho/resume-index.js          … レジュメのある科目の一覧（petit.js が答えの下にリンクを出す）

原稿の書き方（1行ずつ）：
  = <分野キー>              分野の始まり（見出しは petit-data.js の fields の名前）
  == <見出し> | <id> <id>…  節の始まり。| の後ろにこの節で復習できるカードの id を並べる
  - 文                      箇条書き（行頭を2字下げた「  - 」は1段下の箇条書き）
  | a | b |                 表（1行目が見出し行）
  それ以外の行              段落
  文中の **太字** は強調。条数は特記なき限りその科目の基本法（カードと同じ）。

カードはすべて、どれか1つの節（そのカードの分野の節）に入れること。入っていないカードや
2つ以上の節に入っているカードがあるとエラーにする。
"""
import html
import json
import os
import re
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "scripts", "resume")
# 科目キー → (ページの見出し, 条数の既定の法律の説明)
SUBJECT = {
    "kenpo": ("憲法", "条数は特記なき限り日本国憲法。"),
    "gyosei": ("行政法", "条数の前に法律名（行訴法・行手法・行審法・国賠法など）を付けています。"),
    "minpo": ("民法", "条数は特記なき限り民法。"),
    "kaisha": ("商法", "条数は特記なき限り会社法。商法総則・商行為・手形小切手は法律名（商法・手形法・小切手法）を付けています。"),
    "minso": ("民事訴訟法", "条数は特記なき限り民事訴訟法。"),
    "keiho": ("刑法", "条数は特記なき限り刑法。"),
    "keiso": ("刑事訴訟法", "条数は特記なき限り刑事訴訟法。"),
}
ORDER = ["kenpo", "gyosei", "minpo", "kaisha", "minso", "keiho", "keiso"]
ICON = ('data:image/svg+xml,%3Csvg xmlns=%22http://www.w3.org/2000/svg%22 viewBox=%220 0 16 16%22 '
        'shape-rendering=%22crispEdges%22%3E%3Cg fill=%22%233a3352%22%3E%3Crect x=%223%22 y=%222%22 '
        'width=%2210%22 height=%2212%22/%3E%3C/g%3E%3Cg fill=%22%23fff%22%3E%3Crect x=%225%22 y=%225%22 '
        'width=%226%22 height=%221%22/%3E%3Crect x=%225%22 y=%228%22 width=%226%22 height=%221%22/%3E'
        '%3Crect x=%225%22 y=%2211%22 width=%224%22 height=%221%22/%3E%3C/g%3E%3C/svg%3E')


def load_deck(key):
    js = ("global.window={};require(process.argv[1]);const D=window.PETIT_DECKS[0];"
          "console.log(JSON.stringify({name:D.name,fields:D.fields,cards:D.cards.map(c=>[c.id,c.f])}))")
    out = subprocess.run(["node", "-e", js, os.path.join(ROOT, "shiho", key, "petit-data.js")],
                         check=True, capture_output=True, text=True).stdout
    return json.loads(out)


def inline(s):
    s = html.escape(s, quote=False)
    s = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", s)
    if "**" in s:
        raise ValueError("太字の ** が閉じていない: " + s)
    return s


def parse(key, deck):
    """原稿を [(分野キー, [(見出し, [id], [行])])] にする"""
    fields, errs = [], []
    path = os.path.join(SRC, key + ".txt")
    for no, raw in enumerate(open(path, encoding="utf-8"), 1):
        line = raw.rstrip("\n")
        if not line.strip() or line.startswith("#"):
            continue
        if line.startswith("== "):
            if not fields:
                errs.append(f"{no}: 分野の前に節がある")
                continue
            head, _, ids = line[3:].partition("|")
            fields[-1][1].append((head.strip(), ids.split(), []))
        elif line.startswith("= "):
            fk = line[2:].strip()
            if fk not in deck["fields"]:
                errs.append(f"{no}: 知らない分野 {fk}")
            fields.append((fk, []))
        else:
            if not fields or not fields[-1][1]:
                errs.append(f"{no}: 節の外に本文がある")
                continue
            fields[-1][1][-1][2].append(line)
    # カードの割り当てを確かめる
    field_of = {cid: f for cid, f in deck["cards"]}
    seen = {}
    for fk, secs in fields:
        for head, ids, _ in secs:
            for cid in ids:
                if cid not in field_of:
                    errs.append(f"[{fk}] {head}: 知らないカード {cid}")
                elif field_of[cid] != fk:
                    errs.append(f"[{fk}] {head}: {cid} は分野 {field_of[cid]} のカード")
                if cid in seen:
                    errs.append(f"{cid} が2つの節に入っている（{seen[cid]} / {head}）")
                seen[cid] = head
    missing = [cid for cid, _ in deck["cards"] if cid not in seen]
    if missing:
        errs.append("どの節にも入っていないカード: " + " ".join(missing))
    order = list(deck["fields"])
    got = [fk for fk, _ in fields]
    if got != order:
        errs.append(f"分野の並びが fields と違う: {got}")
    return fields, errs


def body_html(lines):
    out, i = [], 0
    while i < len(lines):
        ln = lines[i]
        if ln.startswith("- "):
            items = []
            while i < len(lines) and (lines[i].startswith("- ") or lines[i].startswith("  - ")):
                if lines[i].startswith("- "):
                    items.append([inline(lines[i][2:]), []])
                else:
                    if not items:
                        raise ValueError("1段下の箇条書きの前に箇条書きがない: " + lines[i])
                    items[-1][1].append(inline(lines[i][4:]))
                i += 1
            h = "<ul>"
            for top, subs in items:
                h += "<li>" + top
                if subs:
                    h += "<ul>" + "".join("<li>" + s + "</li>" for s in subs) + "</ul>"
                h += "</li>"
            out.append(h + "</ul>")
        elif ln.startswith("|"):
            rows = []
            while i < len(lines) and lines[i].startswith("|"):
                rows.append([c.strip() for c in lines[i].strip().strip("|").split("|")])
                i += 1
            h = '<div class="tblwrap"><table class="tbl"><thead><tr>'
            h += "".join("<th>" + inline(c) + "</th>" for c in rows[0]) + "</tr></thead><tbody>"
            for r in rows[1:]:
                h += "<tr>" + "".join(("<th>" if k == 0 else "<td>") + inline(c) + ("</th>" if k == 0 else "</td>")
                                      for k, c in enumerate(r)) + "</tr>"
            out.append(h + "</tbody></table></div>")
        elif ln.startswith("  - "):
            raise ValueError("1段下の箇条書きの前に箇条書きがない: " + ln)
        else:
            out.append("<p>" + inline(ln) + "</p>")
            i += 1
    return "\n".join(out)


def page(key, deck, fields):
    title, note = SUBJECT[key]
    n_cards = len(deck["cards"])
    toc, main = [], []
    for fi, (fk, secs) in enumerate(fields, 1):
        fname = deck["fields"][fk]
        toc.append(f'<li><a href="#f-{fk}">{fi}　{html.escape(fname)}</a><ol>' +
                   "".join(f'<li><a href="#{fk}-{si}">{fi}-{si}　{inline(h)}</a></li>'
                           for si, (h, _, _) in enumerate(secs, 1)) + "</ol></li>")
        main.append(f'<h2 class="chap" id="f-{fk}">{fi}　{html.escape(fname)}</h2>')
        for si, (head, ids, lines) in enumerate(secs, 1):
            anchors = "".join(f'<span class="cid" id="c-{cid}"></span>' for cid in ids)
            main.append(f'<section class="sec rz" id="{fk}-{si}">{anchors}\n'
                        f'<h3>{fi}-{si}　{inline(head)}</h3>\n{body_html(lines)}\n</section>')
    return f"""<!DOCTYPE html>
<html lang="ja">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<meta name="description" content="司法試験予備試験・{title}の分野別レジュメ。プチ勉強カードの論点と関連知識を簡潔に復習できる。">
<title>{title} レジュメ · 司法試験 · マイポータル</title>
<link rel="icon" href="{ICON}">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=DotGothic16&display=swap" rel="stylesheet">
<link rel="stylesheet" href="../../assets/sakura.css">
<link rel="stylesheet" href="../../assets/shiho.css">
<link rel="stylesheet" href="../../assets/resume.css">
</head>
<body>
<!-- 自動生成：scripts/build_resume.py（原稿は scripts/resume/{key}.txt）。手で編集しないこと。 -->

<div class="bar">
  <a class="logo" href="../../">✿</a>
  <a class="brand" href="../../">PORTAL</a>
  <span class="crumb">/ <a href="../">司法試験</a> / <span class="cur">{deck["name"]}レジュメ</span></span>
  <span class="lv">LV.1</span>
</div>

<main class="wrap">
  <h1 class="page-title" id="top">{title} レジュメ</h1>
  <p class="sub">プチ勉強カード（この科目は{n_cards}枚）の論点を分野ごとに簡潔にまとめた復習用のレジュメ。{note}2026年12月時点の現行法による。</p>

  <div class="howto">
    <b>▶ 使い方</b><br>
    プチ勉強の答えの下にある<b>「📘 この論点をレジュメで復習」</b>から開くと、そのカードの論点の節に飛び、枠が光ります。前後の節も関連知識の確認に使えます。問題に戻るときはこのタブを閉じてください。
  </div>

  <nav class="toc"><div class="toc-h">目次</div><ol>
{chr(10).join(toc)}
  </ol></nav>

{chr(10).join(main)}

  <p class="rz-end"><a href="#top">↑ 目次へ</a>　<a href="../petit.html">⚡ プチ勉強へ</a></p>
</main>

<footer class="foot">
  <div class="inner"><span>個人用ポータル</span><a href="./">← {deck["name"]}</a></div>
</footer>

<script src="../../assets/scene.js" defer></script>
</body>
</html>
"""


def main():
    keys = [k for k in ORDER if os.path.exists(os.path.join(SRC, k + ".txt"))]
    bad = False
    built = []
    for key in keys:
        deck = load_deck(key)
        fields, errs = parse(key, deck)
        if errs:
            bad = True
            print(f"[{key}] エラー {len(errs)}件")
            for e in errs:
                print("  ", e)
            continue
        out = page(key, deck, fields)
        path = os.path.join(ROOT, "shiho", key, "resume.html")
        old = open(path, encoding="utf-8").read() if os.path.exists(path) else None
        if old != out:
            open(path, "w", encoding="utf-8").write(out)
        nsec = sum(len(s) for _, s in fields)
        print(f"[{key}] {'updated' if old != out else 'unchanged'}: {len(fields)}分野 {nsec}節 カード{len(deck['cards'])}枚")
        built.append(key)
    idx = ("/* レジュメのある科目（自動生成：scripts/build_resume.py）。petit.js が答えの下にリンクを出す。 */\n"
           "window.PETIT_RESUME = " + json.dumps({k: 1 for k in built}) + ";\n")
    ipath = os.path.join(ROOT, "shiho", "resume-index.js")
    if not os.path.exists(ipath) or open(ipath, encoding="utf-8").read() != idx:
        open(ipath, "w", encoding="utf-8").write(idx)
    if bad:
        sys.exit(1)


if __name__ == "__main__":
    main()
