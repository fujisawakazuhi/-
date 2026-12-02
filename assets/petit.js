/* ============================================================
   petit.js — 10秒プチ勉強のエンジン
   window.PETIT_DATA = { key, fields:{id:名前}, cards:[...] } を読んで1枚ずつ出題する。

   カードの形（t = 種類）
     kihan / hanrei / num : { id, t, f, q, a, c? }      … 考える → 答えを見る → 自己採点
     ana                  : { id, t, f, q, a?, c? }     … q の {…} が空欄
     ox                   : { id, t, f, q, ans:true|false, e, c? }
     erabu                : { id, t, f, q, ch:[…], ans:正解の番号, e, c? }
   文中の **…** は強調、改行は \n。
   どのカードにも x:"…" で「💡 解説」（理由・趣旨・関連知識）を付けられる。答えの後に表示する。
   どのカードにも j:["114-2", "民:423の6", …] で参照条文を付けられる（書き方は scripts/build_joubun.py）。
   条文の本文は window.PETIT_JOUBUN（joubun.js。e-Gov から自動生成）から引く。無ければ表示しないだけ。

   記録（覚えた度合い・XP・今日の問題数・設定）はこの端末の localStorage にだけ保存する。
   通信なし。
   ============================================================ */
(function () {
  "use strict";

  var D = window.PETIT_DATA;
  if (!D || !D.cards || !D.cards.length) return;

  var KEY = "petit-" + D.key + "-v1";
  var TYPES = {
    kihan:  { label: "規範",       ico: "📜", reveal: true,  hint: "論文に書く形で、頭の中で言ってみる" },
    hanrei: { label: "判例",       ico: "⚖️", reveal: true,  hint: "結論 ＋ 理由をひとこと" },
    ana:    { label: "条文穴埋め", ico: "✏️", reveal: true,  hint: "ピンクの空欄に入る言葉は？" },
    num:    { label: "数字",       ico: "🔢", reveal: true,  hint: "期間・金額を即答" },
    ox:     { label: "○×",        ico: "⭕", reveal: false, hint: "" },
    erabu:  { label: "えらぶ",     ico: "🔀", reveal: false, hint: "" }
  };
  var TYPE_IDS = Object.keys(TYPES);
  var FIELD_IDS = Object.keys(D.fields);
  /* まだ出ていないカード・苦手なカードほど出やすくする */
  var WEIGHT_NEW = 5, WEIGHT = [8, 5, 3, 1.5, 0.6];
  var BOX_MAX = 4, MASTER = 3;

  var byId = {};
  D.cards.forEach(function (c) { byId[c.id] = c; });

  /* ---------------- 保存 ---------------- */
  function defaults() {
    return { c: {}, xp: 0, combo: 0, best: 0, day: { d: "", n: 0 },
             set: { types: TYPE_IDS.slice(), fields: FIELD_IDS.slice(), weak: false } };
  }
  function load() {
    var s = defaults();
    try {
      var raw = window.localStorage.getItem(KEY);
      if (raw) {
        var o = JSON.parse(raw);
        if (o && typeof o === "object") {
          if (o.c && typeof o.c === "object") s.c = o.c;
          if (typeof o.xp === "number") s.xp = o.xp;
          if (typeof o.combo === "number") s.combo = o.combo;
          if (typeof o.best === "number") s.best = o.best;
          if (o.day && typeof o.day.d === "string") s.day = o.day;
          if (o.set) {
            if (Array.isArray(o.set.types)) s.set.types = o.set.types.filter(function (t) { return TYPES[t]; });
            if (Array.isArray(o.set.fields)) s.set.fields = o.set.fields.filter(function (f) { return D.fields[f]; });
            s.set.weak = !!o.set.weak;
          }
        }
      }
    } catch (e) { /* 読めなければ初期状態で動かす */ }
    return s;
  }
  function save() {
    try { window.localStorage.setItem(KEY, JSON.stringify(S)); } catch (e) { /* 保存できなくても動く */ }
  }
  var S = load();

  function today() {
    var d = new Date();
    return d.getFullYear() + "-" + (d.getMonth() + 1) + "-" + d.getDate();
  }
  function todayCount() { return S.day.d === today() ? S.day.n : 0; }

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

  function esc(s) {
    return String(s).replace(/[&<>"]/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c];
    });
  }
  function fmt(s) {
    return esc(s)
      .replace(/\*\*(.+?)\*\*/g, "<b>$1</b>")
      .replace(/\{(.+?)\}/g, '<span class="pt-blank">$1</span>')
      .replace(/\n/g, "<br>");
  }
  function btn(html, cls, fn, label) {
    var b = document.createElement("button");
    b.type = "button";
    b.className = "pt-btn " + (cls || "");
    b.innerHTML = html;
    if (label) b.setAttribute("aria-label", label);
    b.addEventListener("click", fn);
    return b;
  }

  /* ---------------- 参照条文 ---------------- */
  var J = window.PETIT_JOUBUN || null;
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
  function refHtml(ref) {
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
    if (!J || !c.j || !c.j.length) return "";
    var h = "";
    c.j.forEach(function (r) { h += refHtml(r); });
    if (!h) return "";
    return '<div class="pt-law"><div class="pt-law-h">📖 参照条文</div>' + h +
      '<div class="pt-law-src">e-Gov法令検索の現行法（' + esc(J.asof) + " 取得）</div></div>";
  }

  /* ---------------- 出題 ---------------- */
  var cur = null, phase = "q", recent = [];

  function isWeak(id) { var r = S.c[id]; return !!r && r[0] <= 1; }
  function pool() {
    return D.cards.filter(function (c) {
      if (S.set.types.indexOf(c.t) < 0) return false;
      if (S.set.fields.indexOf(c.f) < 0) return false;
      if (S.set.weak && !isWeak(c.id)) return false;
      return true;
    });
  }
  function pick() {
    var p = pool();
    if (!p.length) return null;
    var keep = Math.min(12, Math.floor(p.length / 2));
    var ban = recent.slice(-keep);
    var cand = p.filter(function (c) { return ban.indexOf(c.id) < 0; });
    if (!cand.length) cand = p;
    var total = 0, w = cand.map(function (c) {
      var r = S.c[c.id];
      var x = r ? WEIGHT[Math.min(r[0], BOX_MAX)] : WEIGHT_NEW;
      total += x;
      return x;
    });
    var v = Math.random() * total;
    for (var i = 0; i < cand.length; i++) { v -= w[i]; if (v <= 0) return cand[i]; }
    return cand[cand.length - 1];
  }

  function next() {
    var c = pick();
    cur = c;
    elCard.classList.remove("enter");
    void elCard.offsetWidth;
    elCard.classList.add("enter");
    if (!c) { showEmpty(); return; }
    recent.push(c.id);
    if (recent.length > 40) recent.shift();
    phase = "q";

    var T = TYPES[c.t];
    elType.className = "pt-tag t-" + c.t;
    elType.textContent = T.ico + " " + T.label;
    elField.textContent = D.fields[c.f];
    elField.hidden = false;
    elQ.innerHTML = fmt(c.q);
    elHint.textContent = T.hint;
    elA.hidden = true;
    elA.innerHTML = "";
    elCard.classList.toggle("tap", T.reveal);

    elRow.innerHTML = "";
    if (T.reveal) {
      elRow.appendChild(btn("答えを見る ▼<small>カードをタップでも</small>", "main wide", reveal));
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
    var top = elCard.getBoundingClientRect().top;
    if (top < 0) window.scrollTo(0, Math.max(0, window.pageYOffset + top - 90));
  }

  function showEmpty() {
    phase = "empty";
    elType.className = "pt-tag";
    elType.textContent = "…";
    elField.hidden = true;
    elHint.textContent = "";
    elA.hidden = true;
    elCard.classList.remove("tap");
    elRow.innerHTML = "";
    if (S.set.weak && pool().length === 0 && S.set.types.length && S.set.fields.length) {
      elQ.innerHTML = '<div class="pt-empty">この条件の<b>苦手カード（×・△）はありません</b> 🎉<br>「苦手だけ」をオフにすると全カードから出ます。</div>';
      elRow.appendChild(btn("苦手だけをオフにする", "main wide", function () {
        S.set.weak = false; save(); next();
      }));
    } else {
      elQ.innerHTML = '<div class="pt-empty">出題する<b>種類と分野を1つ以上</b>選んでください。</div>';
      elRow.appendChild(btn("⚙ 設定をひらく", "main wide", openSheet));
    }
  }

  function reveal() {
    if (phase !== "q" || !cur) return;
    phase = "a";
    var c = cur, h = "";
    if (c.t === "ana") {
      Array.prototype.forEach.call(elQ.querySelectorAll(".pt-blank"), function (el) { el.classList.add("on"); });
      if (c.a) h += fmt(c.a);
    } else {
      h += fmt(c.a);
    }
    if (c.c) h += '<span class="pt-cite">' + fmt(c.c) + "</span>";
    if (c.x) h += '<div class="pt-x"><span class="pt-x-h">💡 解説</span>' + fmt(c.x) + "</div>";
    h += lawBox(c);
    elA.innerHTML = h;
    elA.hidden = false;
    elHint.textContent = "どれくらい言えた？";
    elCard.classList.remove("tap");

    elRow.innerHTML = "";
    elRow.appendChild(btn("× まだ<small>1</small>", "bad", function () { rate(0); }));
    elRow.appendChild(btn("△ あやしい<small>2</small>", "mid", function () { rate(1); }));
    elRow.appendChild(btn("◎ 言えた<small>3</small>", "good", function () { rate(2); }));
  }

  /* g: 0=まだ 1=あやしい 2=言えた */
  function rate(g) {
    if (phase !== "a" || !cur) return;
    var r = S.c[cur.id] || [0, 0];
    r[0] = g === 2 ? Math.min(BOX_MAX, r[0] + 1) : g;
    r[1]++;
    S.c[cur.id] = r;
    score(g === 2, g + 1);
    next();
  }

  /* i: 押した選択肢の番号 */
  function answer(i) {
    if (phase !== "q" || !cur) return;
    phase = "r";
    var c = cur;
    var right = c.t === "ox" ? (c.ans ? 0 : 1) : c.ans;
    var ok = i === right;
    var labels = c.t === "ox" ? ["○", "×"] : c.ch;

    var r = S.c[c.id] || [0, 0];
    r[0] = ok ? Math.min(BOX_MAX, r[0] + 1) : 0;
    r[1]++;
    S.c[c.id] = r;
    score(ok, ok ? 3 : 1);

    var h = ok ? '<span class="pt-res ok">⭕ 正解！</span>' : '<span class="pt-res ng">❌ ざんねん</span>';
    h += '<ul class="pt-chs">';
    labels.forEach(function (l, k) {
      var cls = k === right ? "right" : (k === i ? "wrong" : "");
      h += '<li class="' + cls + '">' + (k === right ? "✓ " : "") + esc(l) + "</li>";
    });
    h += "</ul>";
    h += fmt(c.e);
    if (c.c) h += '<span class="pt-cite">' + fmt(c.c) + "</span>";
    if (c.x) h += '<div class="pt-x"><span class="pt-x-h">💡 解説</span>' + fmt(c.x) + "</div>";
    h += lawBox(c);
    elA.innerHTML = h;
    elA.hidden = false;
    elHint.textContent = "";
    elCard.classList.add("tap");

    elRow.innerHTML = "";
    elRow.appendChild(btn("次へ ▶<small>カードをタップでも</small>", "main wide", next));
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
  function mastered() {
    var n = 0;
    D.cards.forEach(function (c) { var r = S.c[c.id]; if (r && r[0] >= MASTER) n++; });
    return n;
  }
  function paintStats() {
    var lv = lvOf(S.xp), lo = xpFor(lv), hi = xpFor(lv + 1);
    var pct = Math.max(0, Math.min(100, (S.xp - lo) / (hi - lo) * 100));
    if (elLv) elLv.textContent = "LV." + lv;
    elStats.innerHTML =
      '<span class="pt-stat">今日 ' + todayCount() + "問</span>" +
      '<span class="pt-stat' + (S.combo >= 3 ? " hot" : "") + '">🔥 ' + S.combo + "</span>" +
      '<span class="pt-stat">習得 ' + mastered() + "/" + D.cards.length + "</span>" +
      '<span class="pt-stat pt-xp" title="次のレベルまで ' + (hi - S.xp) + ' XP">LV.' + lv +
      ' <span class="meter"><i style="width:' + pct.toFixed(1) + '%"></i></span></span>';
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
    if (k === " " || k === "Enter") {
      if (tag === "BUTTON" || tag === "A" || tag === "INPUT") return;
      if (phase === "q" && cur && TYPES[cur.t].reveal) { e.preventDefault(); reveal(); }
      else if (phase === "r") { e.preventDefault(); next(); }
      return;
    }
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

  /* ---------------- 設定シート ---------------- */
  var dirty = false;
  function toggleIn(arr, v) {
    var i = arr.indexOf(v);
    if (i < 0) arr.push(v); else arr.splice(i, 1);
  }
  function countWhere(fn) { var n = 0; D.cards.forEach(function (c) { if (fn(c)) n++; }); return n; }

  function chip(label, n, on, fn) {
    var b = document.createElement("button");
    b.type = "button";
    b.className = "pt-chip";
    b.setAttribute("aria-pressed", on ? "true" : "false");
    b.innerHTML = esc(label) + '<span class="n">' + n + "</span>";
    b.addEventListener("click", function () { fn(); dirty = true; buildSheet(); });
    return b;
  }
  function sw(on, fn) {
    var b = document.createElement("button");
    b.type = "button";
    b.className = "pt-sw";
    b.setAttribute("aria-pressed", on ? "true" : "false");
    b.textContent = on ? "ON" : "OFF";
    b.addEventListener("click", function () { fn(); dirty = true; buildSheet(); });
    return b;
  }
  function allNone(arr, all) {
    var span = document.createElement("span");
    var a = document.createElement("button");
    a.type = "button"; a.className = "pt-mini"; a.textContent = "すべて";
    a.addEventListener("click", function () { arr.length = 0; all.forEach(function (x) { arr.push(x); }); dirty = true; buildSheet(); });
    var z = document.createElement("button");
    z.type = "button"; z.className = "pt-mini"; z.textContent = "なし";
    z.addEventListener("click", function () { arr.length = 0; dirty = true; buildSheet(); });
    span.appendChild(a); span.appendChild(z);
    return span;
  }

  function buildSheet() {
    var p = elSheet.querySelector(".pt-panel");
    p.innerHTML = "";
    var h2 = document.createElement("h2");
    h2.textContent = "⚙ 出題の設定";
    p.appendChild(h2);

    var h3 = document.createElement("h3");
    h3.textContent = "種類";
    h3.appendChild(allNone(S.set.types, TYPE_IDS));
    p.appendChild(h3);
    var box = document.createElement("div");
    box.className = "pt-chips";
    TYPE_IDS.forEach(function (t) {
      box.appendChild(chip(TYPES[t].ico + " " + TYPES[t].label, countWhere(function (c) { return c.t === t; }),
        S.set.types.indexOf(t) >= 0, function () { toggleIn(S.set.types, t); }));
    });
    p.appendChild(box);

    h3 = document.createElement("h3");
    h3.textContent = "分野";
    h3.appendChild(allNone(S.set.fields, FIELD_IDS));
    p.appendChild(h3);
    box = document.createElement("div");
    box.className = "pt-chips";
    FIELD_IDS.forEach(function (f) {
      box.appendChild(chip(D.fields[f], countWhere(function (c) { return c.f === f; }),
        S.set.fields.indexOf(f) >= 0, function () { toggleIn(S.set.fields, f); }));
    });
    p.appendChild(box);

    h3 = document.createElement("h3");
    h3.textContent = "オプション";
    p.appendChild(h3);
    var weakN = countWhere(function (c) { return isWeak(c.id); });
    [
      ["苦手だけ出す", "×・△を付けた／間違えたカードだけ（いま " + weakN + " 枚）", S.set.weak, function () { S.set.weak = !S.set.weak; }]
    ].forEach(function (o) {
      var row = document.createElement("div");
      row.className = "pt-opt";
      var l = document.createElement("div");
      l.innerHTML = esc(o[0]) + "<small>" + esc(o[1]) + "</small>";
      row.appendChild(l);
      row.appendChild(sw(o[2], o[3]));
      p.appendChild(row);
    });

    h3 = document.createElement("h3");
    h3.textContent = "記録";
    p.appendChild(h3);
    var seen = countWhere(function (c) { return !!S.c[c.id]; });
    var prog = document.createElement("div");
    prog.className = "pt-prog";
    prog.innerHTML = "出題済み <b>" + seen + "</b> / " + D.cards.length + " 枚 ・ 習得（3回連続◎・正解）<b>" + mastered() +
      "</b> 枚 ・ 苦手 <b>" + weakN + "</b> 枚<br>累計 <b>" + S.xp + "</b> XP ・ 最高コンボ <b>" + S.best +
      "</b><br>記録はこの端末のブラウザにだけ保存されます。";
    p.appendChild(prog);
    var rs = document.createElement("button");
    rs.type = "button";
    rs.className = "pt-reset";
    rs.textContent = "記録をリセット";
    rs.addEventListener("click", function () {
      if (!window.confirm("覚えた度合い・XP・コンボの記録を消します。よろしいですか？（設定は残ります）")) return;
      var keep = S.set;
      S = defaults();
      S.set = keep;
      save();
      dirty = true;
      paintStats();
      buildSheet();
    });
    p.appendChild(rs);

    p.appendChild(btn("とじる", "main", closeSheet));
  }

  var lastFocus = null;
  function openSheet() {
    dirty = false;
    lastFocus = document.activeElement;
    buildSheet();
    elSheet.hidden = false;
    var f = elSheet.querySelector("button");
    if (f) f.focus();
  }
  function closeSheet() {
    elSheet.hidden = true;
    save();
    if (lastFocus && lastFocus.focus) lastFocus.focus();
    if (dirty || phase === "empty") next();
  }
  $("ptGear").addEventListener("click", openSheet);
  elSheet.addEventListener("click", function (e) { if (e.target === elSheet) closeSheet(); });

  /* ---------------- 開始 ---------------- */
  paintStats();
  next();
})();
