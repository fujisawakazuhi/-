#!/usr/bin/env python3
"""為替レート履歴を Googleスプレッドシートへ転記するための補助スクリプト。

Claudeの定期タスク（Googleスプレッドシート連携）が使う。スプレッドシートの
「日次レート」タブは tools/bankrate/history.csv と同じ列構成で、日付の昇順に並ぶ。
毎回「シートにある最新の数日分」を書き直し、それ以降の新しい日付を追記する
（遅れて取得された値や、みずほの手動更新も反映されるように）。

  python3 scripts/sheet_rows.py plan --sheet-dates a_col.json [--csv tools/bankrate/history.csv]
      a_col.json: get_values('日次レート'!A:A) の結果（{"values": [[...], ...]} でも [[...], ...] でも可）
      出力(JSON): start_row / clear_range / write_range / rows / values
        → clear_range を batch_clear_values でクリアし、write_range に values を update_values で書く
  python3 scripts/sheet_rows.py verify --plan plan.json --written written.json
      written.json: 書き込み後に get_values(plan の check_range) した結果。plan の values と照合する。
"""
import argparse, csv, json, re, sys

TAB = "日次レート"
LAST_COL = "N"   # 14列（日付〜最安）
OVERLAP = 3      # 書き直す直近の日数（シート上の最新日を含む）


def norm_date(s):
    m = re.match(r"\s*(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})", str(s))
    return f"{m.group(1)}-{int(m.group(2)):02d}-{int(m.group(3)):02d}" if m else None


def load_values(path):
    with open(path, encoding="utf-8") as f:
        d = json.load(f)
    if isinstance(d, dict):
        d = d.get("values") or []
    return d


def cell(v):
    """CSVの文字列を、シートに書く値（数値は数値のまま）にする。"""
    if v == "":
        return ""
    if re.fullmatch(r"-?\d+", v):
        return int(v)
    if re.fullmatch(r"-?\d+\.\d*(e-?\d+)?|-?\d+e-?\d+", v, re.I):
        return float(v)
    return v


def read_csv(path):
    with open(path, encoding="utf-8-sig") as f:
        rows = list(csv.reader(f))
    return rows[0], rows[1:]


def plan(args):
    header, rows = read_csv(args.csv)
    col_a = load_values(args.sheet_dates)
    sheet_dates = [norm_date(r[0]) if r else None for r in col_a]  # 1行目は見出し
    data_dates = [d for d in sheet_dates[1:] if d]
    if not col_a:
        start_row, cutoff, out = 1, "", [header]
    else:
        uniq = sorted(set(data_dates))
        cutoff = uniq[-args.overlap] if len(uniq) >= args.overlap else (uniq[0] if uniq else "")
        start_row = None
        for i, d in enumerate(sheet_dates[1:], start=2):
            if d and d >= cutoff:
                start_row = i
                break
        if start_row is None:
            start_row = len(col_a) + 1
        out = []
    out += [[cell(v) for v in r] for r in rows if r and r[0] >= cutoff]
    end_row = start_row + len(out) - 1
    res = {
        "start_row": start_row,
        "cutoff": cutoff,
        "clear_range": f"'{TAB}'!A{start_row}:{LAST_COL}",
        "write_range": f"'{TAB}'!A{start_row}:{LAST_COL}{end_row}",
        "check_range": f"'{TAB}'!A{start_row}:{LAST_COL}{end_row}",
        "rows": len(out),
        "values": out,
    }
    json.dump(res, sys.stdout, ensure_ascii=False)
    print()


def same(want, got):
    if want == "":
        return got in ("", None)
    if isinstance(want, (int, float)):
        try:
            g = float(str(got).replace(",", ""))
        except ValueError:
            return False
        return abs(g - want) <= 1e-6 * max(1.0, abs(want))
    if norm_date(want) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(want)):
        return norm_date(got) == want
    return str(got) == str(want)


def verify(args):
    with open(args.plan, encoding="utf-8") as f:
        p = json.load(f)
    got = load_values(args.written)
    bad = 0
    for i, row in enumerate(p["values"]):
        g = got[i] if i < len(got) else []
        for j, w in enumerate(row):
            gv = g[j] if j < len(g) else ""
            if not same(w, gv):
                bad += 1
                if bad <= 20:
                    print(f"MISMATCH row {p['start_row'] + i} col {j + 1}: want {w!r} got {gv!r}")
    if len(got) > len(p["values"]):
        extra = [r for r in got[len(p["values"]):] if any(str(c).strip() for c in r)]
        if extra:
            bad += len(extra)
            print(f"MISMATCH: {len(extra)} unexpected rows after the written block")
    print("OK" if not bad else f"NG ({bad} mismatches)")
    return 0 if not bad else 1


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("plan")
    a.add_argument("--sheet-dates", required=True)
    a.add_argument("--csv", default="tools/bankrate/history.csv")
    a.add_argument("--overlap", type=int, default=OVERLAP)
    b = sub.add_parser("verify")
    b.add_argument("--plan", required=True)
    b.add_argument("--written", required=True)
    args = ap.parse_args()
    if args.cmd == "plan":
        plan(args)
        return 0
    return verify(args)


if __name__ == "__main__":
    sys.exit(main())
