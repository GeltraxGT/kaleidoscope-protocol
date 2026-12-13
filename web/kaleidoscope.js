"use strict";
/* Kaleidoscope Protocol — in-browser simulation.
   One stored wedge of shards; mirrors regenerate the full pattern.
   Corruption flips individual mirrored copies; symmetry detection
   compares copies of the same shard, majority vote repairs them. */

(function () {
  var canvas = document.getElementById("scope");
  var ctx = canvas.getContext("2d");
  var loading = document.getElementById("loading");
  var statusEl = document.getElementById("status");
  var mirrorsEl = document.getElementById("mirrors");
  var shardsEl = document.getElementById("shards");
  var speedEl = document.getElementById("speed");
  var corruptBtn = document.getElementById("corrupt");
  var repairBtn = document.getElementById("repair");
  var pauseBtn = document.getElementById("pause");
  var reseedBtn = document.getElementById("reseed");

  var reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)");

  /* ---------- numbers in words ---------- */
  var ONES = ["zero","one","two","three","four","five","six","seven","eight","nine",
    "ten","eleven","twelve","thirteen","fourteen","fifteen","sixteen","seventeen",
    "eighteen","nineteen"];
  var TENS = ["","","twenty","thirty","forty","fifty","sixty","seventy","eighty","ninety"];
  function words(n) {
    n = Math.round(n);
    if (n < 20) return ONES[n];
    if (n < 100) return TENS[Math.floor(n / 10)] + (n % 10 ? "-" + ONES[n % 10] : "");
    if (n < 1000) return ONES[Math.floor(n / 100)] + " hundred" +
      (n % 100 ? " and " + words(n % 100) : "");
    if (n < 100000) return words(Math.floor(n / 1000)) + " thousand" +
      (n % 1000 ? " " + words(n % 1000) : "");
    return String(n);
  }
  function cap(s) { return s.charAt(0).toUpperCase() + s.slice(1); }

  /* ---------- seeded wedge ---------- */
  var seed = 20261213;
  function rng() { // mulberry32 — deterministic per seed
    seed |= 0; seed = (seed + 0x6D2B79F5) | 0;
    var t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  }
  var PALETTE = ["#e8b34b", "#c2503e", "#2f7f7a", "#4fb3a9", "#e5d7b8",
                 "#b4652f", "#7a9e43", "#d98a4b", "#5b7fa6", "#a63d5c"];
  var shards = [];       // the stored wedge: {r, a, size, hue, shape, spin}
  var corrupted = {};    // "shardIndex:sector" -> true (flipped copies)
  var totals = { corrupted: 0, detected: 0, repaired: 0 };
  var angle = 0;
  var running = !reducedMotion.matches;
  var repairFlashUntil = 0;

  function makeWedge(count) {
    shards = [];
    for (var i = 0; i < count; i++) {
      shards.push({
        r: 0.12 + Math.pow(rng(), 0.7) * 0.82,   // distance from centre
        a: rng(),                                 // position across the wedge, 0..1
        size: 0.035 + rng() * 0.075,
        colour: PALETTE[Math.floor(rng() * PALETTE.length)],
        shape: Math.floor(rng() * 3),             // 0 diamond, 1 triangle, 2 petal
        spin: (rng() - 0.5) * 1.6,
        drift: 0.4 + rng() * 0.9
      });
    }
    corrupted = {};
  }

  /* ---------- counters ---------- */
  function mirrors() { return parseInt(mirrorsEl.value, 10); }
  function speed() { return parseInt(speedEl.value, 10); }

  function updateCounters() {
    var m = mirrors(), n = shards.length, cells = n * m;
    document.getElementById("mirrors-out").textContent = words(m) + " sectors";
    document.getElementById("shards-out").textContent = words(n) + " shards";
    document.getElementById("speed-out").textContent =
      speed() === 0 ? "still" : words(speed()) + " percent";
    document.getElementById("counter-cells").innerHTML =
      cap(words(n)) + " stored shards, mirrored " + words(m) +
      " ways, make <strong>" + words(cells) + " cells</strong> of pattern.";
    // Toy accounting: 6 bytes per stored shard, 6 bytes per full cell.
    var wedgeBytes = n * 6, fullBytes = cells * 6;
    document.getElementById("counter-storage").innerHTML =
      "Storing the wedge alone takes <strong>" + words(wedgeBytes) + " bytes</strong>; " +
      "storing the full pattern would take <strong>" + words(fullBytes) + " bytes</strong> — " +
      "about " + words(m) + " times as much, for exactly the same picture.";
    var pending = Object.keys(corrupted).length;
    document.getElementById("counter-repair").innerHTML =
      "So far <strong>" + words(totals.corrupted) + "</strong> copies corrupted, " +
      "<strong>" + words(totals.detected) + "</strong> detected by symmetry, " +
      "<strong>" + words(totals.repaired) + "</strong> repaired by majority vote" +
      (pending ? ", and <strong>" + words(pending) + "</strong> still disagreeing right now." : ".");
    repairBtn.disabled = pending === 0;
  }

  function setStatus(text, kind) {
    statusEl.textContent = text;
    statusEl.className = kind || "";
  }

  /* ---------- drawing ---------- */
  function drawShard(x, y, size, rot, colour, shape, bad, flash) {
    ctx.save();
    ctx.translate(x, y);
    ctx.rotate(rot);
    ctx.beginPath();
    if (shape === 0) {          // diamond
      ctx.moveTo(0, -size); ctx.lineTo(size * 0.62, 0);
      ctx.lineTo(0, size); ctx.lineTo(-size * 0.62, 0);
    } else if (shape === 1) {   // triangle
      ctx.moveTo(0, -size); ctx.lineTo(size * 0.85, size * 0.7);
      ctx.lineTo(-size * 0.85, size * 0.7);
    } else {                    // petal
      ctx.moveTo(0, -size);
      ctx.quadraticCurveTo(size * 0.9, 0, 0, size);
      ctx.quadraticCurveTo(-size * 0.9, 0, 0, -size);
    }
    ctx.closePath();
    ctx.fillStyle = bad ? "#3a3f46" : colour;
    ctx.globalAlpha = bad ? 0.95 : 0.88;
    ctx.fill();
    ctx.globalAlpha = 1;
    if (bad) {                  // disagreement marker: dashed ring + cross
      ctx.setLineDash([4, 3]);
      ctx.strokeStyle = "#ff7a5c"; ctx.lineWidth = 2;
      ctx.beginPath(); ctx.arc(0, 0, size * 1.25, 0, Math.PI * 2); ctx.stroke();
      ctx.setLineDash([]);
      ctx.beginPath();
      ctx.moveTo(-size * 0.5, -size * 0.5); ctx.lineTo(size * 0.5, size * 0.5);
      ctx.moveTo(size * 0.5, -size * 0.5); ctx.lineTo(-size * 0.5, size * 0.5);
      ctx.stroke();
    } else if (flash) {
      ctx.strokeStyle = "#8fd18a"; ctx.lineWidth = 2;
      ctx.beginPath(); ctx.arc(0, 0, size * 1.2, 0, Math.PI * 2); ctx.stroke();
    }
    ctx.restore();
  }

  function draw(now) {
    var W = canvas.width, cx = W / 2, cy = W / 2, R = W * 0.47;
    var m = mirrors(), wedge = (Math.PI * 2) / m;
    ctx.clearRect(0, 0, W, W);
    ctx.fillStyle = "#101317";
    ctx.fillRect(0, 0, W, W);
    // rim
    ctx.beginPath(); ctx.arc(cx, cy, R + 8, 0, Math.PI * 2);
    ctx.strokeStyle = "#39434f"; ctx.lineWidth = 2; ctx.stroke();
    ctx.save();
    ctx.beginPath(); ctx.arc(cx, cy, R, 0, Math.PI * 2); ctx.clip();

    var flash = now < repairFlashUntil;
    for (var s = 0; s < m; s++) {
      var flip = (s % 2 === 1); // alternate sectors are mirror images
      for (var i = 0; i < shards.length; i++) {
        var sh = shards[i];
        var local = flip ? (1 - sh.a) : sh.a;
        var theta = angle + s * wedge + local * wedge;
        var wobble = reducedMotion.matches ? 0 :
          Math.sin(now / 1400 * sh.drift + i) * 0.012;
        var rr = (sh.r + wobble) * R;
        var x = cx + Math.cos(theta) * rr;
        var y = cy + Math.sin(theta) * rr;
        var bad = !!corrupted[i + ":" + s];
        drawShard(x, y, sh.size * R, theta + sh.spin * (flip ? -1 : 1) + angle * 0.6,
                  sh.colour, sh.shape, bad, flash && s % 3 === 0);
      }
    }
    // stored-wedge outline (sector 0)
    ctx.beginPath();
    ctx.moveTo(cx, cy);
    ctx.arc(cx, cy, R, angle, angle + wedge);
    ctx.closePath();
    ctx.fillStyle = "rgba(242,234,217,0.05)"; ctx.fill();
    ctx.strokeStyle = "rgba(242,234,217,0.65)"; ctx.lineWidth = 1.5;
    ctx.setLineDash([6, 5]); ctx.stroke(); ctx.setLineDash([]);
    // centre hub
    ctx.beginPath(); ctx.arc(cx, cy, 7, 0, Math.PI * 2);
    ctx.fillStyle = "#e8b34b"; ctx.fill();
    ctx.restore();
  }

  var last = null;
  function frame(now) {
    if (last === null) last = now;
    var dt = Math.min(now - last, 100); last = now;
    if (running) angle += (speed() / 100) * 0.35 * (dt / 1000);
    draw(now);
    requestAnimationFrame(frame);
  }

  /* ---------- corruption & repair ---------- */
  function corrupt() {
    var m = mirrors();
    var want = Math.max(3, Math.round(shards.length * m * 0.04));
    var added = 0, guard = 0;
    while (added < want && guard++ < want * 40) {
      var i = Math.floor(Math.random() * shards.length);
      var s = Math.floor(Math.random() * m);
      var key = i + ":" + s;
      if (!corrupted[key]) { corrupted[key] = true; added++; }
    }
    totals.corrupted += added;
    // Detection: a flipped copy disagrees with the other m-1 copies of its
    // shard. As long as fewer than half the copies of a shard flipped, the
    // majority still names the truth, so every flip here is detected.
    totals.detected += added;
    updateCounters();
    setStatus(cap(words(added)) + " mirrored copies were flipped. Symmetry check: each one " +
      "disagrees with the other " + words(m - 1) + " copies of its shard, so all " +
      words(added) + " are detected — look for the dashed rings. Nothing repaired yet.", "bad");
    if (!running) draw(performance.now());
  }

  function repair() {
    var pending = Object.keys(corrupted).length;
    if (!pending) return;
    corrupted = {};
    totals.repaired += pending;
    repairFlashUntil = performance.now() + 900;
    updateCounters();
    setStatus("Majority vote across the " + words(mirrors()) + " copies of each shard restored " +
      words(pending) + " flipped copies to the wedge original. Pattern is symmetric again.", "good");
    if (!running) draw(performance.now());
  }

  /* ---------- wiring ---------- */
  function syncPause() {
    pauseBtn.textContent = running ? "Pause turning" : "Resume turning";
    pauseBtn.setAttribute("aria-pressed", running ? "false" : "true");
  }
  mirrorsEl.addEventListener("input", function () {
    corrupted = {}; // sector indices changed; old flips no longer map
    updateCounters(); if (!running) draw(performance.now());
  });
  shardsEl.addEventListener("input", function () {
    makeWedge(parseInt(shardsEl.value, 10));
    updateCounters(); if (!running) draw(performance.now());
  });
  speedEl.addEventListener("input", updateCounters);
  corruptBtn.addEventListener("click", corrupt);
  repairBtn.addEventListener("click", repair);
  pauseBtn.addEventListener("click", function () {
    running = !running; syncPause();
    setStatus(running ? "Turning again." : "Paused. The pattern holds still; counters and repair still work.");
  });
  reseedBtn.addEventListener("click", function () {
    seed = Math.floor(Math.random() * 1e9);
    makeWedge(parseInt(shardsEl.value, 10));
    updateCounters();
    setStatus("A new wedge of " + words(shards.length) + " shards was cut. Same mirrors, new pattern.");
    if (!running) draw(performance.now());
  });
  canvas.addEventListener("keydown", function (e) {
    var k = e.key.toLowerCase();
    if (k === "c") { e.preventDefault(); corrupt(); }
    else if (k === "r") { e.preventDefault(); repair(); }
    else if (k === " " || k === "spacebar") { e.preventDefault(); pauseBtn.click(); }
  });
  if (reducedMotion.addEventListener) {
    reducedMotion.addEventListener("change", function () {
      if (reducedMotion.matches) { running = false; syncPause(); }
    });
  }

  /* ---------- init ---------- */
  makeWedge(parseInt(shardsEl.value, 10));
  if (reducedMotion.matches) {
    document.getElementById("speed-note").textContent =
      "Your system asks for reduced motion, so the barrel starts still. Press “Resume turning” if you want it to move.";
  }
  syncPause();
  updateCounters();
  requestAnimationFrame(function (now) {
    draw(now);
    loading.hidden = true;
    setStatus(reducedMotion.matches
      ? "Ready, and holding still for reduced motion. Corrupt some copies, then repair them by majority."
      : "Ready. The barrel is turning — corrupt some copies, then repair them by majority.");
    requestAnimationFrame(frame);
  });
})();
