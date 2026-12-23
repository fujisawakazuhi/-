/* ============================================================
   petit.js — 10秒プチ勉強のエンジン（予備試験の科目をまとめて出題）
   各科目の petit-data.js が window.PETIT_DECKS に科目を1つずつ登録する：
     { key:"minpo", name:"民法", fields:{id:名前}, cards:[...] }
   参照条文は joubun.js（scripts/build_joubun.py が e-Gov から自動生成）が window.PETIT_JOUBUN[key] に入れる。

   カードの形（t = 種類）
     kihan / hanrei / num : { id, t, f, q, a, c? }      … 考える → 答えを見る → 自己採点
     ana                  : { id, t, f, q, a?, c? }     … q の {…} が空欄
     ox                   : { id, t, f, q, ans:true|false, e, c? }
     erabu                : { id, t, f, q, ch:[…], ans:正解の番号, e, c? }
     ronten / ate / nagare / tensaku : { id, t, f, q, h, a, c? } … 論文の答案を書く力をみる形式（論点発見・あてはめ・
                            答案構成・答案添削）。h は「💡 ヒント」ボタンで出す手がかり
   文中の **…** は強調、改行は \n、【…】は小さな見出し（論点・規範・あてはめ など）。
   どのカードにも x:"…" で「💡 解説」（理由・趣旨・関連知識）を付けられる。答えの後に表示する。
   どのカードにも j:["114-2", "民:423の6", …] で参照条文を付けられる（書き方は scripts/build_joubun.py）。

   記録はこの端末の localStorage にだけ保存する（通信なし）。カードは "科目キー:id" で区別する。
     petit-yobi-v1          … カードごとの [覚えた度合い0〜4, 回答数, ◎数, △数, 最後に答えた時刻(秒), 連続◎の回数]、XP、設定
                              （連続◎が0＝最後が×・△＝「苦手」、3以上＝「習得」。覚えた度合いは出やすさの調整用）
     petit-yobi-log-YYYYMM  … 回答ログ。1回答 = [時刻(秒), "科目キー:id", 結果]（結果 2=◎・正解 1=△ 0=×・不正解）
   「📊 分析」で科目・分野・形式ごとの正答率や苦手を集計し、CSV・JSON に書き出せる。
   科目別ページだったころの記録（petit-<科目キー>-v1）は、初回に覚えた度合いとXPを引き継ぐ。
   ============================================================ */
(function () {
  "use strict";

  /* ---------------- 科目とカード ---------------- */
  var ORDER = ["kenpo", "gyosei", "minpo", "kaisha", "minso", "keiho", "keiso"];
  var NAMES = { kenpo: "憲法", gyosei: "行政法", minpo: "民法", kaisha: "商法", minso: "民訴", keiho: "刑法", keiso: "刑訴" };
  var DECKS = [];
  (window.PETIT_DECKS || (window.PETIT_DATA ? [window.PETIT_DATA] : [])).forEach(function (d) {
    if (!d || !d.key || !d.fields || !d.cards || !d.cards.length) return;
    if (DECKS.some(function (x) { return x.key === d.key; })) return;
    DECKS.push(d);
  });
  if (!DECKS.length) return;
  function rank(k) { var i = ORDER.indexOf(k); return i < 0 ? ORDER.length : i; }
  DECKS.sort(function (a, b) { return rank(a.key) - rank(b.key); });

  var TYPES = {
    /* w: 出やすさの倍率（論文の答案を書く力に近い形式ほど多めに出す）　ask: 自己採点のときの問いかけ */
    ronten: { label: "論点発見",   short: "論点",   ico: "🔍", reveal: true,  w: 3,   hint: "何が問題になる？ どの条文の、どの文言？", ask: "論点と条文に気づけた？" },
    kihan:  { label: "規範",       short: "規範",   ico: "📜", reveal: true,  w: 1,   hint: "論文に書く形で、頭の中で言ってみる" },
    hanrei: { label: "判例",       short: "判例",   ico: "⚖️", reveal: true,  w: 1,   hint: "結論 ＋ 理由をひとこと" },
    ate:    { label: "あてはめ",   short: "あて",   ico: "🧩", reveal: true,  w: 3,   hint: "決め手の事実 → その評価 → 結論", ask: "決め手の事実と評価を言えた？" },
    nagare: { label: "答案構成",   short: "構成",   ico: "🗂", reveal: true,  w: 3,   hint: "書く順番を、見出しだけで言ってみる", ask: "順番どおりに言えた？" },
    tensaku:{ label: "答案添削",   short: "添削",   ico: "🖍", reveal: true,  w: 3,   hint: "減点されるのはどこ？ 自分ならどう書く？", ask: "まずい点に気づけた？" },
    ana:    { label: "条文穴埋め", short: "穴埋", ico: "✏️", reveal: true,  w: 0.6, hint: "ピンクの空欄に入る言葉は？" },
    num:    { label: "数字",       short: "数字",   ico: "🔢", reveal: true,  w: 0.6, hint: "期間・金額を即答" },
    ox:     { label: "○×",        short: "○×",    ico: "⭕", reveal: false, w: 0.6, hint: "" },
    erabu:  { label: "えらぶ",     short: "選択", ico: "🔀", reveal: false, w: 0.6, hint: "" }
  };
  var TYPE_IDS = Object.keys(TYPES);
  /* 試験で使う力（形式をまとめたもの。分析と、設定の「○○だけ」に使う） */
  var SKILLS = [
    { id: "mitsukeru", ico: "🔍", name: "論点を見つける",       types: ["ronten"] },
    { id: "kihan",     ico: "📜", name: "規範と理由を書く",     types: ["kihan", "hanrei"] },
    { id: "ate",       ico: "🧩", name: "事実をあてはめる",     types: ["ate"] },
    { id: "kumitate",  ico: "🗂", name: "答案を組み立てる・直す", types: ["nagare", "tensaku"] },
    { id: "chishiki",  ico: "📕", name: "条文・知識",           types: ["ana", "num", "ox", "erabu"] }
  ];
  var ESSAY = ["ronten", "ate", "nagare", "tensaku"], KNOW = ["ana", "num", "ox", "erabu"];

  var CARDS = [], BY = {}, FIELDS = [], DECK = {}, FIELD = {};
  DECKS.forEach(function (d) {
    d.name = d.name || NAMES[d.key] || d.key;
    DECK[d.key] = d;
    Object.keys(d.fields).forEach(function (f) {
      var o = { k: d.key + ":" + f, d: d, name: d.fields[f] };
      FIELDS.push(o);
      FIELD[o.k] = o;
    });
    d.cards.forEach(function (c) {
      var k = d.key + ":" + c.id;
      if (BY[k] || !d.fields[c.f] || !TYPES[c.t]) return;
      c.k = k;
      c.fk = d.key + ":" + c.f;
      c.d = d;
      BY[k] = c;
      CARDS.push(c);
    });
  });

  /* まだ出ていないカード・苦手なカードほど出やすくする */
  var WEIGHT_NEW = 5, WEIGHT = [8, 5, 3, 1.5, 0.6];
  var BOX_MAX = 4, MASTER = 3;
  var RES = ["×", "△", "◎"];

  /* ---------------- 保存 ---------------- */
  var KEY = "petit-yobi-v1", LOGP = "petit-yobi-log-";

  function lsGet(k) { try { return window.localStorage.getItem(k); } catch (e) { return null; } }
  function lsSet(k, v) { try { window.localStorage.setItem(k, v); return true; } catch (e) { return false; } }
  function lsDel(k) { try { window.localStorage.removeItem(k); } catch (e) { /* 消せなくても動く */ } }
  function lsKeys(prefix) {
    var out = [];
    try {
      for (var i = 0; i < window.localStorage.length; i++) {
        var k = window.localStorage.key(i);
        if (k && k.indexOf(prefix) === 0) out.push(k);
      }
    } catch (e) { /* 使えなければ空 */ }
    return out.sort();
  }

  function defaults() {
    return { v: 1, c: {}, xp: 0, combo: 0, best: 0, day: { d: "", n: 0 },
             set: { offD: [], offF: [], offT: [], weak: false }, mig: {} };
  }
  function strs(a, ok) {
    return Array.isArray(a) ? a.filter(function (x) { return typeof x === "string" && ok(x); }) : [];
  }
  function load() {
    var s = defaults();
    try {
      var o = JSON.parse(lsGet(KEY) || "null");
      if (o && typeof o === "object") {
        if (o.c && typeof o.c === "object") s.c = o.c;
        ["xp", "combo", "best"].forEach(function (k) { if (typeof o[k] === "number") s[k] = o[k]; });
        if (o.day && typeof o.day.d === "string" && typeof o.day.n === "number") s.day = o.day;
        if (o.set && typeof o.set === "object") {
          s.set.offD = strs(o.set.offD, function (k) { return !!DECK[k]; });
          s.set.offF = strs(o.set.offF, function (k) { return !!FIELD[k]; });
          s.set.offT = strs(o.set.offT, function (k) { return !!TYPES[k]; });
          s.set.weak = !!o.set.weak;
        }
        if (o.mig && typeof o.mig === "object") s.mig = o.mig;
      }
    } catch (e) { /* 読めなければ初期状態で動かす */ }
    return s;
  }
  function save() {
    var s = JSON.stringify(S);
    if (lsSet(KEY, s)) return;
    var old = lsKeys(LOGP);            /* 容量いっぱいなら、いちばん古い月のログを消してもう一度 */
    if (old.length > 1) { lsDel(old[0]); lsSet(KEY, s); }
  }
  var S = load();

  function today() { return dayKey(new Date()); }
  function dayKey(d) { return d.getFullYear() + "-" + (d.getMonth() + 1) + "-" + d.getDate(); }
  function todayCount() { return S.day.d === today() ? S.day.n : 0; }
  function now() { return Math.floor(Date.now() / 1000); }

  /* カードの記録 [覚えた度合い, 回答数, ◎数, △数, 最後に答えた時刻, 連続◎の回数] */
  function rec(k) {
    var r = S.c[k];
    if (!Array.isArray(r)) return null;
    while (r.length < 5) r.push(0);
    if (r.length < 6) r.push(streakOf(r[0]));
    return r;
  }
  /* 覚えた度合いだけ分かる記録（科目別ページ時代）から連続◎を見積もる。
     2以上なら最後は◎。1は「△」か「×のあと◎1回」か分からないので苦手側に倒す */
  function streakOf(box) { return box >= 2 ? box : 0; }
  function isWeak(k) { var r = rec(k); return !!r && r[5] === 0; }

  /* 科目別ページだったころの記録を引き継ぐ（科目ごとに1回だけ） */
  function migrate() {
    var changed = false;
    DECKS.forEach(function (d) {
      if (S.mig[d.key]) return;
      S.mig[d.key] = 1;
      changed = true;
      var o = null;
      try { o = JSON.parse(lsGet("petit-" + d.key + "-v1") || "null"); } catch (e) { o = null; }
      if (!o || typeof o !== "object") return;
      if (o.c && typeof o.c === "object") {
        Object.keys(o.c).forEach(function (id) {
          var k = d.key + ":" + id, r = o.c[id];
          if (!BY[k] || S.c[k] || !Array.isArray(r)) return;
          var b = Math.max(0, Math.min(BOX_MAX, r[0] | 0));
          S.c[k] = [b, 0, 0, 0, 0, streakOf(b)];
        });
      }
      if (typeof o.xp === "number" && o.xp > 0) S.xp += o.xp;
      if (typeof o.best === "number" && o.best > S.best) S.best = o.best;
      if (o.day && o.day.d === today() && typeof o.day.n === "number") {
        if (S.day.d !== today()) S.day = { d: today(), n: 0 };
        S.day.n += o.day.n;
      }
    });
    if (changed) save();
  }
  migrate();

  /* ---------------- 回答ログ（月ごとに分けて保存） ---------------- */
  function chunkKey(t) {
    var d = new Date(t * 1000);
    return LOGP + (d.getFullYear() * 100 + d.getMonth() + 1);
  }
  function readChunk(k) {
    try { var a = JSON.parse(lsGet(k) || "[]"); return Array.isArray(a) ? a : []; } catch (e) { return []; }
  }
  function logAdd(k, g, t) {
    var ck = chunkKey(t), a = readChunk(ck);
    a.push([t, k, g]);
    var s = JSON.stringify(a);
    for (var i = 0; i < 3 && !lsSet(ck, s); i++) {
      var old = lsKeys(LOGP).filter(function (x) { return x !== ck; });
      if (!old.length) return;
      lsDel(old[0]);
    }
  }
  function okEntry(e) {
    return Array.isArray(e) && typeof e[0] === "number" && typeof e[1] === "string" &&
      (e[2] === 0 || e[2] === 1 || e[2] === 2);
  }
  function allLogs() {
    var out = [];
    lsKeys(LOGP).forEach(function (ck) { readChunk(ck).forEach(function (e) { if (okEntry(e)) out.push(e); }); });
    out.sort(function (a, b) { return a[0] - b[0]; });
    return out;
  }

  /* g: 2=◎・正解 1=△ 0=×・不正解 */
  function record(c, g) {
    var t = now();
    var r = rec(c.k) || [0, 0, 0, 0, 0, 0];
    r[0] = g === 2 ? Math.min(BOX_MAX, (r[0] | 0) + 1) : g;
    r[1]++;
    if (g === 2) r[2]++; else if (g === 1) r[3]++;
    r[4] = t;
    r[5] = g === 2 ? r[5] + 1 : 0;
    S.c[c.k] = r;
    logAdd(c.k, g, t);
  }

  /* ---------------- レベル ---------------- */
  /* LV n に必要な累計XP = 15 × n(n-1)/2 （LV2=15, LV3=45, LV4=90 …） */
  function lvOf(xp) { return Math.floor((1 + Math.sqrt(1 + 8 * xp / 15)) / 2); }
  function xpFor(lv) { return 15 * lv * (lv - 1) / 2; }

  /* ---------------- 要素 ---------------- */
  function $(id) { return document.getElementById(id); }
  var elCard = $("ptCard"),
      elType = $("ptType"), elField = $("ptField"), elQ = $("ptQ"), elHint = $("ptHint"),
      elA = $("ptA"), elRow = $("ptRow"), elStats = $("ptStats"), elLv = $("ptLv"),
      elSheet = $("ptSheet"), elToast = $("ptToast");
  var elPanel = elSheet.querySelector(".pt-panel");
  /* カード右上の「◀ 前の問題」（さっき答えた問題を見返す） */
  var elBack = el("button", "pt-back", "◀ 前の問題");
  elBack.type = "button";
  elBack.id = "ptBack";
  elBack.hidden = true;
  elBack.setAttribute("aria-label", "さっき答えた問題を見返す");
  elBack.addEventListener("click", function () { back(); });
  elCard.querySelector(".pt-tags").appendChild(elBack);

  function esc(s) {
    return String(s).replace(/[&<>"]/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c];
    });
  }
  function fmt(s) {
    return esc(s)
      .replace(/\*\*(.+?)\*\*/g, "<b>$1</b>")
      .replace(/\{(.+?)\}/g, '<span class="pt-blank">$1</span>')
      .replace(/【(.+?)】/g, '<span class="pt-lb">$1</span>')
      .replace(/\n/g, "<br>");
  }
  /* 問題文。事例のある形式は、事例をふつうの太さ、最後の行（問い）を太字にして読みやすくする */
  function qHtml(c) {
    var i = ESSAY.indexOf(c.t) < 0 ? -1 : c.q.lastIndexOf("\n");
    elQ.classList.toggle("case", i > 0);
    return i > 0 ? fmt(c.q.slice(0, i)) + '<span class="pt-ask">' + fmt(c.q.slice(i + 1)) + "</span>" : fmt(c.q);
  }
  function plain(s) { return String(s || "").replace(/\*\*|[{}]/g, "").replace(/【(.+?)】/g, "$1：").replace(/\n/g, " "); }
  function btn(html, cls, fn, label) {
    var b = document.createElement("button");
    b.type = "button";
    b.className = "pt-btn " + (cls || "");
    b.innerHTML = html;
    if (label) b.setAttribute("aria-label", label);
    b.addEventListener("click", fn);
    return b;
  }
  function el(tag, cls, html) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (html != null) e.innerHTML = html;
    return e;
  }

  /* ---------------- 参照条文 ---------------- */
  var REF = /^(?:([^:]+):)?(\d+(?:の\d+)*)(?:-(\d+)(?:-(柱|\d+(?:の\d+)*)(?:-([^-]+))?)?)?$/;
  function zen(n) { return String(n).replace(/\d/g, function (d) { return "０１２３４５６７８９".charAt(+d); }); }
  function numLabel(n, unit) {          /* "423の6" → "423条の6"、"2の2" → "2号の2" */
    var p = String(n).split("の");
    return p[0] + unit + (p.length > 1 ? "の" + p.slice(1).join("の") : "");
  }
  function lawLine(t, s, cls) {
    return '<div class="' + cls + '">' + (t ? '<span class="pt-lno">' + esc(t) + "</span>" : "") + esc(s) + "</div>";
  }
  function itemsHtml(its, onlyItem, onlySub) {
    var h = "";
    its.forEach(function (it) {
      if (onlyItem && it.n !== onlyItem) return;
      h += lawLine(it.t, it.s, "pt-li");
      (it.u || []).forEach(function (u) { if (!onlySub || u.t === onlySub) h += lawLine(u.t, u.s, "pt-lu"); });
    });
    return h;
  }
  function refHtml(J, ref) {
    var m = REF.exec(ref);
    if (!m) return "";
    var lk = m[1] || "", law = J.laws[lk], art = J.arts[(lk ? lk + ":" : "") + m[2]];
    if (!law || !art) return "";
    var label = law.n + numLabel(m[2], "条"), body = "";
    if (!m[3]) {                         /* 条全体 */
      art.p.forEach(function (p, k) {
        body += lawLine(k ? zen(p.n) : "", p.s, "pt-lp") + itemsHtml(p.i || []);
      });
    } else {
      var p = art.p.filter(function (x) { return x.n === m[3]; })[0];
      if (!p) return "";
      if (art.np > 1) label += (/\d$/.test(label) ? "第" : "") + m[3] + "項";
      body += lawLine("", p.s, "pt-lp");
      if (m[4] === "柱") {
        label += "柱書";
      } else if (m[4]) {
        var key = m[4].replace(/の/g, "_");
        if (!(p.i || []).some(function (x) { return x.n === key; })) return "";
        label += numLabel(m[4], "号") + (m[5] || "");
        body += itemsHtml(p.i, key, m[5]);
      } else {
        body += itemsHtml(p.i || []);
      }
    }
    return '<div class="pt-lref"><div class="pt-lh"><b>' + esc(label) + "</b>" +
      (art.c ? "（" + esc(art.c) + "）" : "") + "</div>" + body + "</div>";
  }
  function lawBox(c) {
    var J = (window.PETIT_JOUBUN || {})[c.d.key];
    if (!J || !J.laws || !c.j || !c.j.length) return "";
    var h = "";
    c.j.forEach(function (r) { h += refHtml(J, r); });
    if (!h) return "";
    return '<div class="pt-law"><div class="pt-law-h">📖 参照条文</div>' + h +
      '<div class="pt-law-src">e-Gov法令検索の現行法（' + esc(J.asof) + " 取得）</div></div>";
  }

  /* ---------------- 出題 ---------------- */
  var cur = null, phase = "q", recent = [];
  var hintOn = false;                    /* いまの問題でヒントを開いたか（見返しから戻っても開いたままにする） */
  /* さっき答えた問題（「◀ 前の問題」で見返す）。rv は見返している履歴の番号（-1 ならいまの問題を表示中）、
     livePhase は見返しに入る前のいまの問題の状態 */
  var HIST_MAX = 30, SKEY = "petit-yobi-tab", hist = [], rv = -1, livePhase = "q";

  function inSet(c) {
    var s = S.set;
    return s.offD.indexOf(c.d.key) < 0 && s.offF.indexOf(c.fk) < 0 && s.offT.indexOf(c.t) < 0;
  }
  function pool() {
    return CARDS.filter(function (c) { return inSet(c) && (!S.set.weak || isWeak(c.k)); });
  }
  function filtered() {
    var s = S.set;
    return !!(s.offD.length || s.offF.length || s.offT.length || s.weak);
  }
  function pick() {
    var p = pool();
    if (!p.length) return null;
    var keep = Math.min(12, Math.floor(p.length / 2));
    var ban = recent.slice(-keep);
    var cand = p.filter(function (c) { return ban.indexOf(c.k) < 0; });
    if (!cand.length) cand = p;
    var total = 0, w = cand.map(function (c) {
      var r = rec(c.k);
      var x = (r ? WEIGHT[Math.min(r[0], BOX_MAX)] : WEIGHT_NEW) * TYPES[c.t].w;
      total += x;
      return x;
    });
    var v = Math.random() * total;
    for (var i = 0; i < cand.length; i++) { v -= w[i]; if (v <= 0) return cand[i]; }
    return cand[cand.length - 1];
  }

  function next() { show(pick()); }

  function enter() {
    elCard.classList.remove("enter");
    void elCard.offsetWidth;
    elCard.classList.add("enter");
  }

  function show(c) {
    cur = c;
    rv = -1;
    elCard.classList.remove("rv");
    enter();
    if (!c) { showEmpty(); paintBack(); ssSave(); return; }
    recent.push(c.k);
    if (recent.length > 40) recent.shift();
    phase = "q";
    hintOn = false;
    renderQ(c);
    paintBack();
    ssSave();
  }

  /* 問題を出す（記録や出題の履歴は変えない。いまの問題に戻るときにも使う） */
  function renderQ(c) {
    var T = TYPES[c.t];
    elType.className = "pt-tag t-" + c.t;
    elType.textContent = T.ico + " " + T.label;
    /* 出題中は科目だけ。どの分野の問題かを見抜くのも試験で問われる力なので、分野は答えたあとに出す */
    elField.innerHTML = "<b>" + esc(c.d.name) + "</b>";
    elField.hidden = false;
    elQ.innerHTML = qHtml(c);
    paintHint(c);
    elA.hidden = true;
    elA.innerHTML = "";
    elCard.classList.toggle("tap", T.reveal);

    elRow.innerHTML = "";
    if (T.reveal) {
      if (c.h && !hintOn) elRow.appendChild(btn("💡 ヒント", "tip", showHint));
      elRow.appendChild(btn("答えを見る ▼<small>カードをタップでも</small>", "main " + (c.h && !hintOn ? "" : "wide"), reveal));
    } else if (c.t === "ox") {
      elRow.appendChild(btn("○", "big", function () { answer(0); }, "まる"));
      elRow.appendChild(btn("×", "big", function () { answer(1); }, "ばつ"));
    } else {
      /* 短い選択肢は横一列（親指で届く・問題文を隠さない）、長いものだけ縦に積む */
      var stack = c.ch.some(function (l) { return l.length > 7; }) && c.ch.length > 2;
      c.ch.forEach(function (label, i) {
        var b = btn(esc(label), "ch", function () { answer(i); });
        if (stack) b.classList.add("wide");
        elRow.appendChild(b);
      });
    }
    scrollToCard();
  }

  /* 問題文の下のひとこと。ヒントを開いたあとは、その問題の手がかりに変える */
  function paintHint(c) {
    var on = !!c.h && hintOn;
    elHint.classList.toggle("on", on);
    if (on) elHint.innerHTML = '<b>💡 ヒント</b> ' + fmt(c.h);
    else elHint.textContent = TYPES[c.t].hint;
  }
  function showHint() {
    if (phase !== "q" || !cur || !cur.h || hintOn) return;
    hintOn = true;
    paintHint(cur);
    var tip = elRow.querySelector(".pt-btn.tip"), main = elRow.querySelector(".pt-btn.main");
    if (main) main.classList.add("wide");
    if (tip) {
      if (document.activeElement === tip && main) main.focus({ preventScroll: true });
      elRow.removeChild(tip);
    }
  }
  function say(text) {                   /* ヒント欄をふつうの文に戻して書く */
    elHint.classList.remove("on");
    elHint.textContent = text;
  }

  function scrollToCard() {
    var top = elCard.getBoundingClientRect().top;
    if (top < 0) window.scrollTo(0, Math.max(0, window.pageYOffset + top - 90));
  }

  function showEmpty() {
    phase = "empty";
    elType.className = "pt-tag";
    elType.textContent = "…";
    elField.hidden = true;
    say("");
    elQ.classList.remove("case");
    elA.hidden = true;
    elCard.classList.remove("tap");
    elRow.innerHTML = "";
    var anyBase = CARDS.some(inSet);
    if (S.set.weak && anyBase) {
      elQ.innerHTML = '<div class="pt-empty">この条件の<b>苦手カード（×・△）はありません</b> 🎉<br>「苦手だけ」をオフにすると全カードから出ます。</div>';
      elRow.appendChild(btn("苦手だけをオフにする", "main wide", function () {
        S.set.weak = false; save(); paintStats(); next();
      }));
    } else {
      elQ.innerHTML = '<div class="pt-empty">出題する<b>科目・分野・種類を1つ以上</b>選んでください。</div>';
      elRow.appendChild(btn("⚙ 設定をひらく", "main wide", function () { openSheet("set"); }));
    }
  }

  /* 答えたあとは分野も出す（どの分野の問題だったかの答え合わせ） */
  function showField(c) {
    elField.innerHTML = "<b>" + esc(c.d.name) + "</b> · " + esc(c.d.fields[c.f]);
  }

  function explain(c) {
    var h = "";
    if (c.c) h += '<span class="pt-cite">' + fmt(c.c) + "</span>";
    if (c.x) h += '<div class="pt-x"><span class="pt-x-h">💡 解説</span>' + fmt(c.x) + "</div>";
    return h + resumeLink(c) + lawBox(c);
  }

  /* この論点のレジュメ（別ページ。shiho/<科目>/resume.html の、このカードを入れた節に飛ぶ）。
     出題の流れを切らないよう新しいタブで開く。 */
  function resumeLink(c) {
    if (!(window.PETIT_RESUME || {})[c.d.key]) return "";
    return '<a class="pt-rz" href="' + c.d.key + "/resume.html#c-" + encodeURIComponent(c.id) +
      '" target="_blank" rel="noopener">📘 この論点をレジュメで復習<small>別のタブで開きます ↗</small></a>';
  }

  /* 自分で答えを思い出す形式の答え（穴埋めは問題文の空欄も開ける） */
  function answerBody(c) {
    if (c.t === "ana") {
      Array.prototype.forEach.call(elQ.querySelectorAll(".pt-blank"), function (e) { e.classList.add("on"); });
      return c.a ? fmt(c.a) : "";
    }
    return fmt(c.a);
  }

  /* ○×・えらぶ の答え合わせ（i: 押した選択肢の番号） */
  function resultHtml(c, i) {
    var right = c.t === "ox" ? (c.ans ? 0 : 1) : c.ans;
    var labels = c.t === "ox" ? ["○", "×"] : c.ch;
    var h = i === right ? '<span class="pt-res ok">⭕ 正解！</span>' : '<span class="pt-res ng">❌ ざんねん</span>';
    h += '<ul class="pt-chs">';
    labels.forEach(function (l, k) {
      var cls = k === right ? "right" : (k === i ? "wrong" : "");
      h += '<li class="' + cls + '">' + (k === right ? "✓ " : "") + esc(l) + "</li>";
    });
    return h + "</ul>" + fmt(c.e);
  }

  function reveal() {
    if (phase !== "q" || !cur) return;
    phase = "a";
    paintReveal(cur);
    ssSave();
  }
  function paintReveal(c) {
    elA.innerHTML = answerBody(c) + explain(c);
    elA.hidden = false;
    showField(c);
    say(TYPES[c.t].ask || "どれくらい言えた？");
    elCard.classList.remove("tap");

    elRow.innerHTML = "";
    elRow.appendChild(btn("× まだ<small>1</small>", "bad", function () { rate(0); }));
    elRow.appendChild(btn("△ あやしい<small>2</small>", "mid", function () { rate(1); }));
    elRow.appendChild(btn("◎ 言えた<small>3</small>", "good", function () { rate(2); }));
  }

  /* g: 0=まだ 1=あやしい 2=言えた */
  function rate(g) {
    if (phase !== "a" || !cur) return;
    record(cur, g);
    score(g === 2, g + 1);
    pushHist({ c: cur, g: g });
    next();
  }

  /* i: 押した選択肢の番号 */
  function answer(i) {
    if (phase !== "q" || !cur) return;
    phase = "r";
    var c = cur;
    var ok = i === (c.t === "ox" ? (c.ans ? 0 : 1) : c.ans);
    record(c, ok ? 2 : 0);
    score(ok, ok ? 3 : 1);
    pushHist({ c: c, i: i });
    paintResult(c, i);
    paintBack();
    ssSave();
  }
  function paintResult(c, i) {
    elA.innerHTML = resultHtml(c, i) + explain(c);
    elA.hidden = false;
    showField(c);
    say("");
    elCard.classList.add("tap");

    elRow.innerHTML = "";
    elRow.appendChild(btn("次へ ▶<small>カードをタップでも</small>", "main wide", next));
  }

  /* ---------------- さっきの問題を見返す ----------------
     答えた問題を新しい順に最大 HIST_MAX 枚おぼえておき、カード右上の「◀ 前の問題」で見返す。
     見返しは表示だけで、記録・XP・出やすさは変えない。「いまの問題に戻る」で元の状態（答える前／答えを見たところ／
     答え合わせのところ）に戻る。履歴といまの問題はこのタブの sessionStorage にも置き、スマホでレジュメを別タブで
     開いている間にこのタブが読み直されても元に戻せるようにする（タブを閉じると消える）。 */
  function pushHist(e) {
    hist.push(e);
    if (hist.length > HIST_MAX) hist.shift();
  }
  /* 見返しの対象になる履歴の数（答え合わせ中のいまの問題は、もう履歴の最後に入っているので除く） */
  function pastLen() { return hist.length - ((rv >= 0 ? livePhase : phase) === "r" ? 1 : 0); }
  function backTarget() { return rv >= 0 ? rv - 1 : pastLen() - 1; }
  function paintBack() { elBack.hidden = rv >= 0 || backTarget() < 0; }

  function back() {
    var k = backTarget();
    if (k < 0) return;
    if (rv < 0) livePhase = phase;
    review(k);
  }
  function review(k) {
    var e = hist[k], c = e.c, T = TYPES[c.t];
    rv = k;
    phase = "v";
    enter();
    elCard.classList.add("rv");
    elCard.classList.remove("tap");
    elType.className = "pt-tag t-" + c.t;
    elType.textContent = T.ico + " " + T.label;
    elField.hidden = false;
    showField(c);
    elQ.innerHTML = qHtml(c);
    var ago = pastLen() - k;
    say("📖 " + ago + "問前の問題を見返しています（記録は変わりません）");
    var h = e.i != null ? resultHtml(c, e.i)
      : '<span class="pt-res ' + ["ng", "mid", "ok"][e.g] + '">そのときの自己採点：' + ["× まだ", "△ あやしい", "◎ 言えた"][e.g] + "</span><br>" + answerBody(c);
    elA.innerHTML = h + explain(c);
    elA.hidden = false;

    elRow.innerHTML = "";
    var older = btn("◀ もっと前", "", function () { if (rv > 0) review(rv - 1); }, "さらに前の問題を見返す");
    if (k === 0) older.disabled = true;
    elRow.appendChild(older);
    elRow.appendChild(btn("いまの問題に戻る ▶", "main", toNow));
    paintBack();
    scrollToCard();
  }
  function forward() {
    if (rv < 0) return;
    if (rv + 1 < pastLen()) review(rv + 1);
    else toNow();
  }
  function toNow() {
    if (rv < 0) return;
    rv = -1;
    elCard.classList.remove("rv");
    enter();
    restore(livePhase);
  }
  /* いまの問題を p の状態で出し直す（記録は変えない） */
  function restore(p) {
    var last = hist[hist.length - 1];
    if (!cur || p === "empty") { showEmpty(); }
    else {
      phase = p === "r" && !(last && last.c === cur && last.i != null) ? "q" : p;
      renderQ(cur);
      if (phase === "a") paintReveal(cur);
      else if (phase === "r") paintResult(cur, last.i);
    }
    paintBack();
  }

  function ssSave() {
    try {
      window.sessionStorage.setItem(SKEY, JSON.stringify({
        h: hist.map(function (e) { return e.i != null ? { k: e.c.k, i: e.i } : { k: e.c.k, g: e.g }; }),
        cur: cur ? cur.k : null, p: phase
      }));
    } catch (e) { /* 保存できなくても動く */ }
  }
  function ssLoad() {
    var o = null;
    try { o = JSON.parse(window.sessionStorage.getItem(SKEY) || "null"); } catch (e) { o = null; }
    if (!o || typeof o !== "object") return false;
    (Array.isArray(o.h) ? o.h : []).forEach(function (x) {
      var c = x && BY[x.k];
      if (!c) return;
      if (typeof x.i === "number" && c.t !== "ox" && c.t !== "erabu") return;
      if (typeof x.i === "number") pushHist({ c: c, i: x.i });
      else if (x.g === 0 || x.g === 1 || x.g === 2) pushHist({ c: c, g: x.g });
    });
    var c = BY[o.cur];
    if (!c || ["q", "a", "r"].indexOf(o.p) < 0) return false;
    cur = c;
    recent.push(c.k);
    restore(o.p);
    return true;
  }

  function score(good, xp) {
    var before = lvOf(S.xp);
    S.xp += xp;
    S.combo = good ? S.combo + 1 : 0;
    if (S.combo > S.best) S.best = S.combo;
    var d = today();
    if (S.day.d !== d) S.day = { d: d, n: 0 };
    S.day.n++;
    save();
    var after = lvOf(S.xp);
    paintStats();
    if (after > before) toast("LEVEL UP!  LV." + after);
    else if (good && S.combo > 0 && S.combo % 10 === 0) toast("🔥 " + S.combo + " COMBO!");
  }

  /* ---------------- 表示（ステータス） ---------------- */
  function cardState(list) {
    var o = { total: list.length, seen: 0, master: 0, weak: 0 };
    list.forEach(function (c) {
      var r = rec(c.k);
      if (!r) return;
      o.seen++;
      if (r[5] >= MASTER) o.master++;
      if (r[5] === 0) o.weak++;
    });
    return o;
  }
  function onDecks() { return DECKS.filter(function (d) { return S.set.offD.indexOf(d.key) < 0; }); }
  function sameTypes(a, b) { return a.length === b.length && a.every(function (t) { return b.indexOf(t) >= 0; }); }
  function typesLabel() {
    var on = TYPE_IDS.filter(function (t) { return S.set.offT.indexOf(t) < 0; });
    if (!on.length) return "形式なし";
    if (sameTypes(on, ESSAY)) return "「事例・答案」のみ";
    var sk = SKILLS.filter(function (k) { return sameTypes(on, k.types); })[0];
    if (sk) return "「" + sk.name + "」のみ";
    return on.length <= 4 ? on.map(function (t) { return TYPES[t].label; }).join("・") + "のみ" : "一部の形式のみ";
  }
  function filterLabel() {
    var s = S.set, ds = onDecks(), parts = [];
    if (ds.length === 1) {
      var fs = FIELDS.filter(function (f) { return f.d === ds[0] && s.offF.indexOf(f.k) < 0; });
      var all = FIELDS.filter(function (f) { return f.d === ds[0]; }).length;
      parts.push(ds[0].name + (fs.length === 1 && all > 1 ? "・" + fs[0].name : (fs.length < all ? "の一部の分野" : "")) + "のみ");
    } else if (s.offD.length) {
      parts.push(ds.length ? (ds.length <= 3 ? ds.map(function (d) { return d.name; }).join("・") : ds.length + "科目") + "のみ" : "科目なし");
    } else if (s.offF.length) {
      parts.push("一部の分野のみ");
    }
    if (s.offT.length) parts.push(typesLabel());
    if (s.weak) parts.push("苦手だけ");
    return parts.join("／");
  }
  function paintStats() {
    var lv = lvOf(S.xp), lo = xpFor(lv), hi = xpFor(lv + 1);
    var pct = Math.max(0, Math.min(100, (S.xp - lo) / (hi - lo) * 100));
    if (elLv) elLv.textContent = "LV." + lv;
    var h =
      '<span class="pt-stat">今日 ' + todayCount() + "問</span>" +
      '<span class="pt-stat' + (S.combo >= 3 ? " hot" : "") + '">🔥 ' + S.combo + "</span>" +
      '<span class="pt-stat">習得 ' + cardState(CARDS).master + "/" + CARDS.length + "</span>" +
      '<span class="pt-stat pt-xp" title="次のレベルまで ' + (hi - S.xp) + ' XP">LV.' + lv +
      ' <span class="meter"><i style="width:' + pct.toFixed(1) + '%"></i></span></span>';
    if (filtered()) {
      h += '<button type="button" class="pt-stat pt-filt" id="ptFilt" aria-label="しぼり込みを解除して全科目から出題">🎯 ' +
        esc(filterLabel()) + " <span>✕</span></button>";
    }
    elStats.innerHTML = h;
    var fb = $("ptFilt");
    if (fb) fb.addEventListener("click", function () {
      S.set = { offD: [], offF: [], offT: [], weak: false };
      save();
      paintStats();
      toast("全科目から出題");
      next();
    });
  }

  var toastTimer = 0;
  function toast(msg) {
    if (!elToast) return;
    elToast.textContent = msg;
    elToast.hidden = false;
    elToast.classList.remove("show");
    void elToast.offsetWidth;
    elToast.classList.add("show");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(function () { elToast.hidden = true; }, 1700);
  }

  /* ---------------- 操作 ---------------- */
  elCard.addEventListener("click", function (e) {
    if (e.target.closest && e.target.closest("button,a")) return;
    if (phase === "q" && cur && TYPES[cur.t].reveal) reveal();
    else if (phase === "r") next();
  });

  document.addEventListener("keydown", function (e) {
    if (e.altKey || e.ctrlKey || e.metaKey) return;
    if (!elSheet.hidden) { if (e.key === "Escape") closeSheet(); return; }
    var tag = e.target && e.target.tagName;
    var k = e.key;
    /* ← 前の問題を見返す　→ 新しいほうへ（最後はいまの問題）　Esc いまの問題に戻る */
    if (k === "ArrowLeft") { if (tag !== "INPUT") back(); return; }
    if (phase === "v") {
      if (k === "ArrowRight") forward();
      else if (k === "Escape") toNow();
      else if ((k === " " || k === "Enter") && tag !== "BUTTON" && tag !== "A") { e.preventDefault(); toNow(); }
      return;
    }
    if (k === " " || k === "Enter") {
      if (tag === "BUTTON" || tag === "A" || tag === "INPUT") return;
      if (phase === "q" && cur && TYPES[cur.t].reveal) { e.preventDefault(); reveal(); }
      else if (phase === "r") { e.preventDefault(); next(); }
      return;
    }
    if ((k === "h" || k === "H") && phase === "q") { showHint(); return; }
    var n = parseInt(k, 10);
    if (!isNaN(n) && n >= 1) {
      if (phase === "a" && n <= 3) rate(n - 1);
      else if (phase === "q" && cur && !TYPES[cur.t].reveal) {
        var len = cur.t === "ox" ? 2 : cur.ch.length;
        if (n <= len) answer(n - 1);
      }
      return;
    }
    if (phase === "q" && cur && cur.t === "ox") {
      if (k === "o" || k === "O") answer(0);
      else if (k === "x" || k === "X") answer(1);
    }
  });

  /* 別のタブで記録が変わったら読み直す（上書きで消さないため） */
  window.addEventListener("storage", function (e) {
    if (e.key !== KEY) return;
    S = load();
    paintStats();
  });

  /* ---------------- シート（設定・分析） ---------------- */
  var sheetMode = "set", dirty = false, lastFocus = null;

  function openSheet(mode) {
    sheetMode = mode;
    dirty = false;
    lastFocus = document.activeElement;
    elSheet.setAttribute("aria-label", mode === "ana" ? "分析" : "出題の設定");
    buildSheet();
    elSheet.hidden = false;
    elPanel.scrollTop = 0;
    elPanel.setAttribute("tabindex", "-1");
    try { elPanel.focus({ preventScroll: true }); } catch (e) { elPanel.focus(); }
  }
  function buildSheet() {
    var st = elPanel.scrollTop;
    elPanel.innerHTML = "";
    if (sheetMode === "ana") buildAna(); else buildSet();
    elPanel.scrollTop = st;
  }
  /* go: true なら閉じたあと次のカードへ、false なら出題はそのまま（呼んだ側が出す） */
  function closeSheet(go) {
    elSheet.hidden = true;
    save();
    paintStats();
    if (lastFocus && lastFocus.focus && document.body.contains(lastFocus)) lastFocus.focus();
    if (go === false) return;
    if (go === true || dirty || phase === "empty") next();
  }
  function switchSheet(mode) {
    sheetMode = mode;
    elSheet.setAttribute("aria-label", mode === "ana" ? "分析" : "出題の設定");
    elPanel.scrollTop = 0;
    buildSheet();
  }
  $("ptGear").addEventListener("click", function () { openSheet("set"); });
  if ($("ptAna")) $("ptAna").addEventListener("click", function () { openSheet("ana"); });
  elSheet.addEventListener("click", function (e) { if (e.target === elSheet) closeSheet(); });

  function toggleIn(arr, v) {
    var i = arr.indexOf(v);
    if (i < 0) arr.push(v); else arr.splice(i, 1);
  }
  function setOff(arr, keys, off) {          /* keys をまとめて出題しない（off）／する */
    keys.forEach(function (k) {
      var i = arr.indexOf(k);
      if (off && i < 0) arr.push(k);
      if (!off && i >= 0) arr.splice(i, 1);
    });
  }
  function chip(label, n, on, fn) {
    var b = el("button", "pt-chip", esc(label) + '<span class="n">' + n + "</span>");
    b.type = "button";
    b.setAttribute("aria-pressed", on ? "true" : "false");
    b.addEventListener("click", function () { fn(); dirty = true; buildSheet(); });
    return b;
  }
  function sw(on, fn) {
    var b = el("button", "pt-sw");
    b.type = "button";
    b.setAttribute("aria-pressed", on ? "true" : "false");
    b.textContent = on ? "ON" : "OFF";
    b.addEventListener("click", function () { fn(); dirty = true; buildSheet(); });
    return b;
  }
  function mini(label, fn) {
    var b = el("button", "pt-mini");
    b.type = "button";
    b.textContent = label;
    b.addEventListener("click", function () { fn(); dirty = true; buildSheet(); });
    return b;
  }
  function head(tag, text) { var h = el(tag); h.textContent = text; elPanel.appendChild(h); return h; }
  function countWhere(fn) { var n = 0; CARDS.forEach(function (c) { if (fn(c)) n++; }); return n; }

  function buildSet() {
    var s = S.set;
    head("h2", "⚙ 出題の設定");

    var h3 = head("h3", "科目");
    var keys = DECKS.map(function (d) { return d.key; });
    h3.appendChild(mini("すべて", function () { setOff(s.offD, keys, false); }));
    h3.appendChild(mini("なし", function () { setOff(s.offD, keys, true); }));
    var box = el("div", "pt-chips");
    DECKS.forEach(function (d) {
      box.appendChild(chip(d.name, d.cards.length, s.offD.indexOf(d.key) < 0, function () { toggleIn(s.offD, d.key); }));
    });
    elPanel.appendChild(box);

    var ds = onDecks();
    if (ds.length) {
      h3 = head("h3", "分野");
      var fk = FIELDS.filter(function (f) { return s.offD.indexOf(f.d.key) < 0; }).map(function (f) { return f.k; });
      h3.appendChild(mini("すべて", function () { setOff(s.offF, fk, false); }));
      h3.appendChild(mini("なし", function () { setOff(s.offF, fk, true); }));
      ds.forEach(function (d) {
        if (ds.length > 1) elPanel.appendChild(el("div", "pt-fgrp", esc(d.name)));
        box = el("div", "pt-chips");
        FIELDS.forEach(function (f) {
          if (f.d !== d) return;
          box.appendChild(chip(f.name, countWhere(function (c) { return c.fk === f.k; }),
            s.offF.indexOf(f.k) < 0, function () { toggleIn(s.offF, f.k); }));
        });
        elPanel.appendChild(box);
      });
    }

    h3 = head("h3", "種類");
    h3.appendChild(mini("すべて", function () { setOff(s.offT, TYPE_IDS, false); }));
    h3.appendChild(mini("なし", function () { setOff(s.offT, TYPE_IDS, true); }));
    function only(list) { return function () { setOff(s.offT, TYPE_IDS, true); setOff(s.offT, list, false); }; }
    h3.appendChild(mini("事例・答案だけ", only(ESSAY)));
    h3.appendChild(mini("条文・知識だけ", only(KNOW)));
    box = el("div", "pt-chips");
    TYPE_IDS.forEach(function (t) {
      box.appendChild(chip(TYPES[t].ico + " " + TYPES[t].label, countWhere(function (c) { return c.t === t; }),
        s.offT.indexOf(t) < 0, function () { toggleIn(s.offT, t); }));
    });
    elPanel.appendChild(box);

    head("h3", "オプション");
    var weakN = cardState(CARDS).weak;
    var row = el("div", "pt-opt");
    row.appendChild(el("div", null, "苦手だけ出す<small>×・△を付けた／間違えたカードだけ（いま " + weakN + " 枚）</small>"));
    row.appendChild(sw(s.weak, function () { s.weak = !s.weak; }));
    elPanel.appendChild(row);

    head("h3", "記録");
    var st = cardState(CARDS);
    elPanel.appendChild(el("div", "pt-prog",
      "出題済み <b>" + st.seen + "</b> / " + st.total + " 枚 ・ 習得（3回連続◎・正解）<b>" + st.master +
      "</b> 枚 ・ 苦手 <b>" + st.weak + "</b> 枚<br>累計 <b>" + S.xp + "</b> XP ・ 最高コンボ <b>" + S.best +
      "</b><br>記録はこの端末のブラウザにだけ保存されます。"));
    elPanel.appendChild(btn("📊 分析・記録の書き出し", "soft", function () { switchSheet("ana"); }));
    elPanel.appendChild(btn("とじる", "main", function () { closeSheet(); }));
  }

  /* ---------------- 分析 ---------------- */
  var PERIODS = [["all", "全期間", 0], ["30", "直近30日", 30], ["7", "直近7日", 7]];
  var period = "all", openDecks = {};

  function tally() { return { n: 0, g: 0, m: 0 }; }
  function add(t, g) { t.n++; if (g === 2) t.g++; else if (g === 1) t.m++; }
  function get(o, k) { return o[k] || (o[k] = tally()); }
  function pct(t) { return t.n ? Math.round(t.g / t.n * 100) : null; }
  function dayStart(daysAgo) {
    var d = new Date();
    d.setHours(0, 0, 0, 0);
    d.setDate(d.getDate() - daysAgo);
    return d;
  }
  function md(d) { return (d.getMonth() + 1) + "/" + d.getDate(); }
  function wd(d) { return "日月火水木金土".charAt(d.getDay()); }

  function compute(logs) {
    var days = 0;
    PERIODS.forEach(function (p) { if (p[0] === period) days = p[2]; });
    var since = days ? dayStart(days - 1).getTime() / 1000 : 0;
    var o = { all: tally(), D: {}, F: {}, T: {}, DT: {}, days: {} };
    logs.forEach(function (e) {
      if (e[0] < since) return;
      var c = BY[e[1]];
      if (!c) return;                        /* 削除したカードは数えない */
      add(o.all, e[2]);
      add(get(o.D, c.d.key), e[2]);
      add(get(o.F, c.fk), e[2]);
      add(get(o.T, c.t), e[2]);
      add(get(o.DT, c.d.key + "|" + c.t), e[2]);
      o.days[dayKey(new Date(e[0] * 1000))] = 1;
    });
    return o;
  }

  /* ◎△× の割合を細い帯で（数は横に文字で出す） */
  function barHtml(t) {
    if (!t.n) return '<span class="an-bar none" aria-hidden="true"></span>';
    var b = t.n - t.g - t.m, h = '<span class="an-bar" aria-hidden="true">';
    [["g", t.g], ["m", t.m], ["b", b]].forEach(function (p) {
      if (p[1]) h += '<i class="' + p[0] + '" style="flex-grow:' + p[1] + '"></i>';
    });
    return h + "</span>";
  }
  function counts(t) {
    return t.n ? "◎" + t.g + " △" + t.m + " ×" + (t.n - t.g - t.m) : "まだ回答なし";
  }
  function rowHtml(name, t, extra) {
    var p = pct(t);
    return '<span class="an-h"><span class="an-tw" aria-hidden="true"></span><span class="an-name">' + name + "</span>" +
      '<span class="an-pct">' + (p == null ? "—" : p + "<small>%</small>") + "</span></span>" +
      barHtml(t) + '<span class="an-sub">' + counts(t) + (extra ? " ・ " + extra : "") + "</span>";
  }
  function stateText(st) {
    return "出題済み " + st.seen + "/" + st.total + " ・ 習得 " + st.master + (st.weak ? " ・ 苦手 " + st.weak : "");
  }
  function sec(title, note) {
    var s = el("section", "an-sec");
    var h = el("h3");
    h.textContent = title;
    if (note) h.appendChild(el("small", null, esc(note)));
    s.appendChild(h);
    elPanel.appendChild(s);
    return s;
  }
  function read(s, text) {                   /* タップ・フォーカスした棒やマスの値を表示する行 */
    var r = el("div", "an-read");
    r.setAttribute("aria-live", "polite");
    r.textContent = text;
    s.appendChild(r);
    s.addEventListener("click", tip);
    s.addEventListener("focusin", tip);
    s.addEventListener("mouseover", tip);
    function tip(e) {
      var t = e.target.closest && e.target.closest("[data-tip]");
      if (t) r.textContent = t.getAttribute("data-tip");
    }
    return r;
  }
  function focusOn(dk, fk) {
    S.set = {
      offD: DECKS.filter(function (d) { return d.key !== dk; }).map(function (d) { return d.key; }),
      offF: fk ? FIELDS.filter(function (f) { return f.d.key === dk && f.k !== fk; }).map(function (f) { return f.k; }) : [],
      offT: [], weak: false
    };
    save();
    closeSheet(true);
    toast("🎯 " + DECK[dk].name + (fk ? "・" + FIELD[fk].name : "") + " だけ出題");
  }
  function focusTypes(sk) {
    S.set = { offD: [], offF: [], offT: TYPE_IDS.filter(function (t) { return sk.types.indexOf(t) < 0; }), weak: false };
    save();
    closeSheet(true);
    toast("🎯 「" + sk.name + "」だけ出題");
  }
  function focusBtn(label, fn) {
    var b = el("button", "an-go");
    b.type = "button";
    b.textContent = label;
    b.addEventListener("click", fn);
    return b;
  }

  function buildAna() {
    var logs = allLogs(), o = compute(logs);
    head("h2", "📊 分析");
    elPanel.appendChild(el("div", "an-key",
      '<span><i class="g"></i>◎ できた・正解</span><span><i class="m"></i>△ あやしい</span><span><i class="b"></i>× まだ・不正解</span>'));

    /* 直近14日（期間の切り替えに関係なく固定） */
    var s = sec("最近14日の回答");
    var dd = [], max = 1;
    for (var i = 13; i >= 0; i--) {
      var d = dayStart(i);
      dd.push({ d: d, k: dayKey(d), t: tally() });
    }
    var idx = {};
    dd.forEach(function (x, j) { idx[x.k] = j; });
    var from = dd[0].d.getTime() / 1000;
    logs.forEach(function (e) {
      if (e[0] < from) return;
      var j = idx[dayKey(new Date(e[0] * 1000))];
      if (j != null) add(dd[j].t, e[2]);
    });
    dd.forEach(function (x) { if (x.t.n > max) max = x.t.n; });
    var PH = 84;
    var cols = '<div class="an-ymax">最大 ' + max + "問</div>";
    dd.forEach(function (x, j) {
      var t = x.t, tipText = (j === 13 ? "今日" : md(x.d)) + "（" + wd(x.d) + "） " + t.n + "問" + (t.n ? "　" + counts(t) : "");
      var h = "";
      [["g", t.g], ["m", t.m], ["b", t.n - t.g - t.m]].forEach(function (p) {
        if (p[1]) h += '<i class="' + p[0] + '" style="height:' + Math.max(2, Math.round(p[1] / max * PH)) + 'px"></i>';
      });
      cols += '<button type="button" class="an-col' + (j === 13 ? " now" : "") + '" data-tip="' + esc(tipText) +
        '" aria-label="' + esc(tipText) + '">' + h + "</button>";
    });
    s.appendChild(el("div", "an-cols", cols));
    s.appendChild(el("div", "an-axis", "<span>" + md(dd[0].d) + "</span><span>" + md(dd[7].d) + "</span><span>今日</span>"));
    var t0 = dd[13].t;
    read(s, "今日 " + t0.n + "問" + (t0.n ? "　" + counts(t0) : "") + "（棒をタップで各日の内訳）");
    var tb = "<table><tr><th>日付</th><th>回答</th><th>◎</th><th>△</th><th>×</th></tr>";
    dd.slice().reverse().forEach(function (x) {
      tb += "<tr><td>" + md(x.d) + "（" + wd(x.d) + "）</td><td>" + x.t.n + "</td><td>" + x.t.g + "</td><td>" + x.t.m +
        "</td><td>" + (x.t.n - x.t.g - x.t.m) + "</td></tr>";
    });
    var det = el("details", "an-tbl", "<summary>表で見る</summary>" + tb + "</table>");
    s.appendChild(det);

    /* 集計期間 */
    var pr = el("div", "an-per");
    pr.appendChild(el("span", "an-per-l", "集計期間"));
    PERIODS.forEach(function (p) {
      var b = el("button", "pt-chip", esc(p[1]));
      b.type = "button";
      b.setAttribute("aria-pressed", period === p[0] ? "true" : "false");
      b.addEventListener("click", function () { period = p[0]; buildSheet(); });
      pr.appendChild(b);
    });
    elPanel.appendChild(pr);

    var st = cardState(CARDS), ap = pct(o.all);
    elPanel.appendChild(el("div", "an-tiles",
      '<div class="an-tile"><div class="l">回答数</div><div class="v">' + o.all.n + '</div><div class="s">' +
        Object.keys(o.days).length + "日分</div></div>" +
      '<div class="an-tile"><div class="l">正答率（◎・正解）</div><div class="v">' + (ap == null ? "—" : ap + "<small>%</small>") +
        '</div><div class="s">' + (o.all.n ? "△" + o.all.m + " ×" + (o.all.n - o.all.g - o.all.m) : "まだ回答なし") + "</div></div>" +
      '<div class="an-tile"><div class="l">習得（いま）</div><div class="v">' + st.master + '</div><div class="s">/ ' + st.total +
        " 枚（出題済み " + st.seen + "）</div></div>" +
      '<div class="an-tile"><div class="l">苦手（いま）</div><div class="v">' + st.weak + '</div><div class="s">×・△が最後のカード</div></div>'));

    /* 試験で使う力（形式をまとめて見る） */
    s = sec("試験で使う力", "論文は 見つける → 規範 → あてはめ → 組み立て");
    SKILLS.forEach(function (sk) {
      var t = tally();
      sk.types.forEach(function (ty) {
        var x = o.T[ty];
        if (x) { t.n += x.n; t.g += x.g; t.m += x.m; }
      });
      var r = el("div", "an-row", rowHtml(sk.ico + " <b>" + esc(sk.name) + "</b>", t,
        stateText(cardState(CARDS.filter(function (c) { return sk.types.indexOf(c.t) >= 0; })))));
      r.querySelector(".an-h").appendChild(focusBtn("集中", function () { focusTypes(sk); }));
      s.appendChild(r);
    });

    /* 科目別（タップで分野別） */
    s = sec("科目別", "タップで分野別");
    DECKS.forEach(function (d) {
      var t = o.D[d.key] || tally();
      var det = el("details", "an-d");
      if (openDecks[d.key]) det.open = true;
      det.addEventListener("toggle", function () { openDecks[d.key] = det.open; });
      det.appendChild(el("summary", "an-row", rowHtml("<b>" + esc(d.name) + "</b>", t,
        stateText(cardState(d.cards.filter(function (c) { return BY[c.k] === c; }))))));
      var inner = el("div", "an-in");
      inner.appendChild(focusBtn("▶ " + d.name + "だけ出題", function () { focusOn(d.key); }));
      FIELDS.forEach(function (f) {
        if (f.d !== d) return;
        var ft = o.F[f.k] || tally();
        var r = el("div", "an-row an-f", rowHtml(esc(f.name), ft,
          stateText(cardState(CARDS.filter(function (c) { return c.fk === f.k; })))));
        r.querySelector(".an-h").appendChild(focusBtn("集中", function () { focusOn(d.key, f.k); }));
        inner.appendChild(r);
      });
      det.appendChild(inner);
      s.appendChild(det);
    });

    /* 形式別 */
    s = sec("形式別");
    TYPE_IDS.forEach(function (ty) {
      var t = o.T[ty] || tally();
      s.appendChild(el("div", "an-row", rowHtml(TYPES[ty].ico + " " + esc(TYPES[ty].label), t,
        stateText(cardState(CARDS.filter(function (c) { return c.t === ty; }))))));
    });

    /* 科目 × 形式 */
    s = sec("科目 × 形式の正答率", "3問以上で表示");
    var g = '<table class="an-grid"><thead><tr><th></th>';
    TYPE_IDS.forEach(function (ty) { g += '<th scope="col">' + esc(TYPES[ty].short) + "</th>"; });
    g += "</tr></thead><tbody>";
    DECKS.forEach(function (d) {
      g += '<tr><th scope="row">' + esc(d.name) + "</th>";
      TYPE_IDS.forEach(function (ty) {
        var t = o.DT[d.key + "|" + ty] || tally(), p = pct(t);
        var has = d.cards.some(function (c) { return c.t === ty; });
        var cls = !has ? "hx" : t.n < 3 ? "hn" : p < 40 ? "h0" : p < 60 ? "h1" : p < 80 ? "h2" : p < 90 ? "h3" : "h4";
        var tipText = d.name + " × " + TYPES[ty].label + "：" + (has ? (t.n ? t.n + "問 " + counts(t) + "（正答率 " + p + "%）" : "まだ回答なし") : "カードなし");
        g += '<td class="' + cls + '" tabindex="0" data-tip="' + esc(tipText) + '">' + (has && t.n >= 3 ? p : has ? "·" : "") + "</td>";
      });
      g += "</tr>";
    });
    s.appendChild(el("div", "an-gwrap", g + "</tbody></table>"));
    s.appendChild(el("div", "an-scale",
      '<span><i class="h0"></i>〜39%</span><span><i class="h1"></i>40〜59</span><span><i class="h2"></i>60〜79</span>' +
      '<span><i class="h3"></i>80〜89</span><span><i class="h4"></i>90%〜</span><span><i class="hn"></i>3問未満</span>'));
    read(s, "マスをタップで内訳");

    /* 苦手な分野 */
    s = sec("苦手な分野 TOP5", "期間内に5問以上答えた分野");
    var wf = FIELDS.filter(function (f) { return o.F[f.k] && o.F[f.k].n >= 5; })
      .sort(function (a, b) { return pct(o.F[a.k]) - pct(o.F[b.k]) || o.F[b.k].n - o.F[a.k].n; })
      .slice(0, 5);
    if (!wf.length) s.appendChild(el("p", "an-none", "まだありません。どの分野も5問以上答えると、正答率の低い順に出ます。"));
    wf.forEach(function (f) {
      var r = el("div", "an-row", rowHtml("<b>" + esc(f.d.name) + "</b>・" + esc(f.name), o.F[f.k]));
      r.querySelector(".an-h").appendChild(focusBtn("集中", function () { focusOn(f.d.key, f.k); }));
      s.appendChild(r);
    });

    /* 苦手カード */
    var weak = CARDS.filter(function (c) { return isWeak(c.k); });
    s = sec("苦手カード（" + weak.length + "枚）", "×・△が最後のカード。タップで出題");
    weak.sort(function (a, b) {
      var ra = rec(a.k), rb = rec(b.k);
      return (rb[1] - rb[2]) - (ra[1] - ra[2]) || rb[4] - ra[4];
    });
    if (!weak.length) s.appendChild(el("p", "an-none", "いまはありません。"));
    var ul = el("ul", "an-wl");
    weak.slice(0, 15).forEach(function (c) {
      var r = rec(c.k), miss = r[1] - r[2];
      var b = el("button", null,
        '<span class="an-wt">' + esc(c.d.name) + "・" + esc(c.d.fields[c.f]) + " ／ " + TYPES[c.t].ico + " " + esc(TYPES[c.t].label) +
        (r[1] ? " ／ ◎以外 " + miss + "/" + r[1] + "回" : "") + "</span>" + esc(plain(c.q).slice(0, 56)) + (plain(c.q).length > 56 ? "…" : ""));
      b.type = "button";
      b.addEventListener("click", function () { closeSheet(false); show(c); });
      var li = el("li");
      li.appendChild(b);
      ul.appendChild(li);
    });
    if (weak.length) {
      s.appendChild(ul);
      if (weak.length > 15) s.appendChild(el("p", "an-none", "ほか " + (weak.length - 15) + " 枚"));
      s.appendChild(focusBtn("▶ 苦手カードだけ出題（全科目）", function () {
        S.set = { offD: [], offF: [], offT: [], weak: true };
        save();
        closeSheet(true);
        toast("🎯 苦手カードだけ出題");
      }));
    }

    /* データ */
    s = sec("記録のデータ");
    var first = logs.length ? new Date(logs[0][0] * 1000) : null;
    s.appendChild(el("p", "an-none", "回答ログ <b>" + logs.length + "</b> 件" +
      (first ? "（" + first.getFullYear() + "/" + md(first) + "〜）" : "") +
      "。記録はこの端末のブラウザにだけ保存されます。ブラウザのデータを消すと記録も消えるので、ときどきバックアップしてください。"));
    var bx = el("div", "an-data");
    bx.appendChild(btn("📄 回答ログ（CSV）", "soft", exportLog));
    bx.appendChild(btn("📄 カード別の集計（CSV）", "soft", exportCards));
    bx.appendChild(btn("💾 バックアップ（JSON）", "soft", exportJson));
    var file = el("input");
    file.type = "file";
    file.accept = ".json,application/json";
    file.hidden = true;
    file.addEventListener("change", function () { if (file.files && file.files[0]) importJson(file.files[0]); });
    bx.appendChild(btn("📥 バックアップから戻す", "soft", function () { file.click(); }));
    bx.appendChild(file);
    s.appendChild(bx);
    var rs = el("button", "pt-reset");
    rs.type = "button";
    rs.textContent = "記録をリセット";
    rs.addEventListener("click", resetAll);
    s.appendChild(rs);

    elPanel.appendChild(btn("とじる", "main", function () { closeSheet(); }));
  }

  /* ---------------- 書き出し・読み込み ---------------- */
  function pad(n) { return (n < 10 ? "0" : "") + n; }
  function stamp(d) { d = d || new Date(); return d.getFullYear() + pad(d.getMonth() + 1) + pad(d.getDate()); }
  function dateTime(d) {
    return d.getFullYear() + "-" + pad(d.getMonth() + 1) + "-" + pad(d.getDate()) + " " + pad(d.getHours()) + ":" + pad(d.getMinutes());
  }
  function csv(rows) {
    return "﻿" + rows.map(function (r) {
      return r.map(function (v) {
        v = String(v);
        return /[",\r\n]/.test(v) ? '"' + v.replace(/"/g, '""') + '"' : v;
      }).join(",");
    }).join("\r\n") + "\r\n";
  }
  function download(name, text, type) {
    try {
      var a = document.createElement("a");
      a.href = URL.createObjectURL(new Blob([text], { type: type }));
      a.download = name;
      document.body.appendChild(a);
      a.click();
      setTimeout(function () { URL.revokeObjectURL(a.href); a.parentNode.removeChild(a); }, 1500);
    } catch (e) { toast("保存できませんでした"); }
  }
  function resLabel(c, g) {
    if (c && !TYPES[c.t].reveal) return g === 2 ? "正解" : "不正解";
    return RES[g];
  }
  function exportLog() {
    var rows = [["日時", "科目", "分野", "形式", "カードID", "結果", "結果コード(2=◎正解 1=△ 0=×不正解)", "問題"]];
    allLogs().forEach(function (e) {
      var c = BY[e[1]];
      rows.push([dateTime(new Date(e[0] * 1000)), c ? c.d.name : (DECK[e[1].split(":")[0]] || { name: e[1].split(":")[0] }).name, c ? c.d.fields[c.f] : "",
        c ? TYPES[c.t].label : "", e[1], resLabel(c, e[2]), e[2], c ? plain(c.q).slice(0, 80) : "（削除済みのカード）"]);
    });
    download("petit-log-" + stamp() + ".csv", csv(rows), "text/csv;charset=utf-8");
  }
  function exportCards() {
    var rows = [["科目", "分野", "形式", "カードID", "状態", "連続◎・正解", "回答数", "◎・正解", "△", "×・不正解", "正答率(%)", "最後に答えた日時", "問題"]];
    CARDS.forEach(function (c) {
      var r = rec(c.k);
      rows.push([c.d.name, c.d.fields[c.f], TYPES[c.t].label, c.k,
        !r ? "未出題" : r[5] >= MASTER ? "習得" : r[5] === 0 ? "苦手" : "途中", r ? r[5] : "", r ? r[1] : 0, r ? r[2] : 0, r ? r[3] : 0, r ? r[1] - r[2] - r[3] : 0,
        r && r[1] ? Math.round(r[2] / r[1] * 100) : "", r && r[4] ? dateTime(new Date(r[4] * 1000)) : "", plain(c.q).slice(0, 80)]);
    });
    download("petit-cards-" + stamp() + ".csv", csv(rows), "text/csv;charset=utf-8");
  }
  function exportJson() {
    var logs = {};
    lsKeys(LOGP).forEach(function (k) { logs[k] = readChunk(k); });
    download("petit-backup-" + stamp() + ".json",
      JSON.stringify({ app: "petit-yobi", v: 1, at: new Date().toISOString(), state: S, logs: logs }), "application/json");
  }
  function importJson(f) {
    var rd = new FileReader();
    rd.onload = function () {
      var o = null;
      try { o = JSON.parse(rd.result); } catch (e) { o = null; }
      if (!o || o.app !== "petit-yobi" || !o.state || typeof o.state !== "object" || !o.logs || typeof o.logs !== "object") {
        window.alert("このプチ勉強のバックアップファイルではないようです。");
        return;
      }
      if (!window.confirm("この端末の記録を、バックアップの内容で置き換えます。よろしいですか？")) return;
      lsKeys(LOGP).forEach(lsDel);
      Object.keys(o.logs).forEach(function (k) {
        if (/^petit-yobi-log-\d{6}$/.test(k) && Array.isArray(o.logs[k])) lsSet(k, JSON.stringify(o.logs[k].filter(okEntry)));
      });
      lsSet(KEY, JSON.stringify(o.state));
      S = load();
      save();
      paintStats();
      buildSheet();
      toast("バックアップから戻しました");
    };
    rd.readAsText(f);
  }
  function resetAll() {
    if (!window.confirm("覚えた度合い・XP・コンボ・回答ログをすべて消します。よろしいですか？（設定は残ります）")) return;
    var keep = S.set, mig = S.mig;
    S = defaults();
    S.set = keep;
    S.mig = mig;
    lsKeys(LOGP).forEach(lsDel);
    save();
    paintStats();
    buildSheet();
  }

  /* ---------------- 開始 ---------------- */
  if ($("ptDecks")) {
    $("ptDecks").textContent = "収録：" + DECKS.map(function (d) { return d.name + " " + d.cards.length; }).join("・") +
      "（計 " + CARDS.length + " 枚）";
  }
  paintStats();
  if (!ssLoad()) next();
})();
