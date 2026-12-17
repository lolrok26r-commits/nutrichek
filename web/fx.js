/* NutriChek — fx.js: water scrollbars with smooth wheel, scroll-to-bottom, slider jelly, ripples. Loaded after app.js. */
(function () {
  'use strict';
  var motionQuery = matchMedia('(prefers-reduced-motion: reduce)'), reduced;
  function syncMotion() {
    reduced = motionQuery.matches || document.documentElement.dataset.motion === 'off';
    if (reduced) {
      document.querySelectorAll('.rip-clip, .theme-wave').forEach(function (n) { n.remove(); });
      document.querySelectorAll('.kb-eye.hint').forEach(function (n) { n.classList.remove('hint'); });
    }
  }
  syncMotion();
  motionQuery.addEventListener('change', syncMotion);
  new MutationObserver(syncMotion).observe(document.documentElement, { attributes: true, attributeFilter: ['data-motion'] });
  var layer = document.createElement('div');
  layer.id = 'wsb-layer';
  document.body.appendChild(layer);

  var bars = new Set(), running = false;
  function loop() {
    var busy = false;
    bars.forEach(function (b) { if (b.tick()) busy = true; });
    if (busy) requestAnimationFrame(loop); else running = false;
  }
  function wake() { if (!running) { running = true; requestAnimationFrame(loop); } }
  function clamp(v, a, b) { return Math.max(a, Math.min(b, v)); }

  // Last pointer position: the thumb stays visible while the pointer is at the right edge of a
  // scroller, even though the thumb is a separate element (pointerenter/pointerleave alone race).
  var ptr = { x: null, y: null };
  addEventListener('pointermove', function (e) { ptr.x = e.clientX; ptr.y = e.clientY; wake(); }, { passive: true });

  /* smooth, water-like wheel scrolling: the target moves at once, the page flows after it */
  function glide(b) {
    if (b.anim) return;
    b.anim = true;
    (function step() {
      var sc = b.sc;
      if (b.goal == null) { b.anim = false; return; }
      var d = b.goal - sc.scrollTop;
      if (Math.abs(d) < 0.6) { sc.scrollTop = b.goal; b.goal = null; b.anim = false; return; }
      sc.scrollTop += Math.sign(d) * Math.max(1, Math.abs(d) * 0.16);
      requestAnimationFrame(step);
    })();
  }

  function attach(sc) {
    if (sc._wsb) return;
    var th = document.createElement('div');
    th.className = 'wsb';
    th.innerHTML = '<i></i>';
    layer.appendChild(th);
    var b = { sc: sc, th: th, y: 0, h: 0, st: 0, op: 0, until: 0, drag: false, hover: false, hoverThumb: false, ready: false, goal: null, anim: false };
    sc._wsb = b; bars.add(b);

    b.tick = function () {
      if (!sc.isConnected) { th.remove(); bars.delete(b); return false; }
      var r = sc.getBoundingClientRect(), ch = sc.clientHeight, sh = sc.scrollHeight;
      var can = r.width > 0 && r.height > 40 && sh > ch + 2;
      var want = 0;
      if (can) {
        var now = performance.now();
        var nearEdge = ptr.x != null && ptr.x >= r.right - 18 && ptr.y >= r.top && ptr.y <= r.bottom;
        if (b.drag || b.hover || b.hoverThumb || now < b.until || nearEdge) {
          var probeX = ptr.x != null ? ptr.x : r.right - 8;
          var probeY = ptr.y != null ? ptr.y : r.top + r.height / 2;
          var hit = document.elementFromPoint(probeX, probeY);
          want = hit && (sc.contains(hit) || th.contains(hit)) ? 1 : 0;
        }
      }
      var tH = Math.max(34, (r.height - 8) * ch / Math.max(1, sh));
      var travel = r.height - 8 - tH;
      var tY = r.top + 4 + travel * (sc.scrollTop / Math.max(1, sh - ch));
      if (!b.ready) { b.y = tY; b.h = tH; b.ready = true; }
      var prev = b.y;
      b.y += (tY - b.y) * 0.2;                         // the thumb lags behind and flows
      b.h += (tH - b.h) * 0.2;
      var v = b.y - prev;
      b.st += (Math.min(36, Math.abs(v) * 2.4) - b.st) * 0.3;   // it stretches while it moves
      b.op += ((b.drag ? 1 : want) - b.op) * 0.18;      // while dragging the thumb never fades
      var yy = b.y - (v > 0 ? b.st : 0);
      th.style.height = (b.h + b.st) + 'px';
      th.style.transform = 'translate3d(' + (r.right - 14) + 'px,' + yy + 'px,0)';
      th.style.opacity = b.op.toFixed(3);
      th.classList.toggle('show', b.op > 0.05);
      return want || b.op > 0.01 || b.st > 0.3 || Math.abs(tY - b.y) > 0.3 || Math.abs(tH - b.h) > 0.3;
    };

    sc.addEventListener('scroll', function () {
      b.until = performance.now() + 1400;
      if (!b.anim) b.goal = null;
      wake();
    }, { passive: true });
    sc.addEventListener('pointerenter', function () { b.hover = true; wake(); });
    sc.addEventListener('pointerleave', function () { b.hover = false; wake(); });
    // The thumb is a separate element above the scroller, so moving onto it fires pointerleave on
    // the scroller. Keep it shown while the pointer is on the thumb, otherwise it hides under the
    // cursor and cannot be grabbed.
    th.addEventListener('pointerenter', function () { b.hoverThumb = true; wake(); });
    th.addEventListener('pointerleave', function () { b.hoverThumb = false; wake(); });
    sc.addEventListener('wheel', function (e) {
      if (reduced || e.ctrlKey || e.shiftKey || e.defaultPrevented) return;
      if (e.target.closest && e.target.closest('textarea')) return;
      var max = sc.scrollHeight - sc.clientHeight;
      if (max <= 0) return;
      var cur = b.goal == null ? sc.scrollTop : b.goal;
      if ((e.deltaY < 0 && cur <= 0) || (e.deltaY > 0 && cur >= max)) { b.goal = null; return; }
      e.preventDefault(); e.stopPropagation();
      var d = e.deltaY;
      if (e.deltaMode === 1) d *= 40; else if (e.deltaMode === 2) d *= sc.clientHeight;
      b.goal = clamp(cur + d, 0, max);
      glide(b);
    }, { passive: false });

    th.addEventListener('pointerdown', function (e) {
      e.preventDefault();
      try { th.setPointerCapture(e.pointerId); } catch (err) { /* pointer capture is optional */ }
      b.drag = true; b.goal = null; th.classList.add('drag');
      var y0 = e.clientY, s0 = sc.scrollTop;
      var travel = Math.max(1, sc.getBoundingClientRect().height - 8 - b.h);
      var range = sc.scrollHeight - sc.clientHeight;
      function mv(ev) { sc.scrollTop = s0 + (ev.clientY - y0) * range / travel; }
      function up() {
        b.drag = false; th.classList.remove('drag');
        th.removeEventListener('pointermove', mv); th.removeEventListener('pointerup', up); th.removeEventListener('pointercancel', up);
        window.removeEventListener('pointermove', mv); window.removeEventListener('pointerup', up); window.removeEventListener('pointercancel', up);
      }
      th.addEventListener('pointermove', mv); th.addEventListener('pointerup', up); th.addEventListener('pointercancel', up);
      // keep dragging even if the pointer leaves the thumb, the scroller or the window
      window.addEventListener('pointermove', mv); window.addEventListener('pointerup', up); window.addEventListener('pointercancel', up);
      wake();
    });
    if (window.ResizeObserver) {
      var ro = new ResizeObserver(wake);
      ro.observe(sc);
      if (sc.firstElementChild) ro.observe(sc.firstElementChild);
    }
  }

  var SEL = '.scroller, .wn-body, .dl-body', timer;
  function scan() { document.querySelectorAll(SEL).forEach(attach); }
  scan();
  new MutationObserver(function () { clearTimeout(timer); timer = setTimeout(scan, 120); }).observe(document.body, { childList: true, subtree: true });
  addEventListener('resize', wake);

  /* scroll-to-bottom button for the conversation */
  var tw = document.getElementById('thread-wrap');
  if (tw) {
    var bt = document.createElement('button');
    bt.type = 'button'; bt.className = 'to-bottom'; bt.setAttribute('aria-label', 'Вниз'); bt.title = 'Вниз';
    bt.innerHTML = '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><path d="M6 9l6 6 6-6"/></svg>';
    layer.appendChild(bt);
    var upd = function () {
      var r = tw.getBoundingClientRect();
      bt.style.left = (r.right - 62) + 'px'; bt.style.top = (r.bottom - 62) + 'px';
      bt.classList.toggle('on', r.width > 0 && tw.scrollHeight - tw.scrollTop - tw.clientHeight > 240);
    };
    tw.addEventListener('scroll', upd, { passive: true });
    addEventListener('resize', upd);
    if (window.ResizeObserver) { var ro2 = new ResizeObserver(upd); ro2.observe(tw); var th0 = document.getElementById('thread'); if (th0) ro2.observe(th0); }
    bt.addEventListener('click', function () {
      var wb = tw._wsb; if (!wb) return;
      wb.goal = tw.scrollHeight - tw.clientHeight; glide(wb);
    });
    upd();
  }

  /* slider: the thumb stretches like jelly while it is pulled */
  var rg = document.getElementById('scale-input'), rw = document.getElementById('scale-rg');
  if (rg && rw) {
    var last = +rg.value, jt;
    rg.addEventListener('input', function () {
      var v = +rg.value, d = Math.abs(v - last); last = v;
      rw.style.setProperty('--jx', Math.min(6, d / 5 * 3));
      clearTimeout(jt); jt = setTimeout(function () { rw.style.setProperty('--jx', 0); }, 90);
    });
  }

  /* water ripple on buttons */
  document.addEventListener('pointerdown', function (e) {
    if (reduced || e.button !== 0 || !e.isPrimary) return;
    var h = e.target.closest && e.target.closest('.btn, .icon-btn, .mode, .gear');
    if (!h || h.id === 'dl-btn' || h.matches(':disabled, [aria-disabled="true"]')) return;
    var r = h.getBoundingClientRect();
    if (!r.width || !r.height) return;
    var x = clamp((e.clientX - r.left) / r.width, 0, 1);
    var y = clamp((e.clientY - r.top) / r.height, 0, 1);
    var size = 2 * Math.hypot(Math.max(x, 1 - x) * h.clientWidth, Math.max(y, 1 - y) * h.clientHeight);
    var prev = h.querySelector(':scope > .rip-clip');
    if (prev) prev.remove();
    var clip = document.createElement('span'), dot = document.createElement('span');
    clip.className = 'rip-clip';
    clip.setAttribute('aria-hidden', 'true');
    dot.className = 'rip';
    dot.style.cssText = 'width:' + size + 'px;height:' + size + 'px;left:' + x * 100 + '%;top:' + y * 100 + '%';
    clip.appendChild(dot);
    h.appendChild(clip);
    function clearRipple() { clearTimeout(timer); clip.remove(); }
    var timer = setTimeout(clearRipple, 1000);
    dot.addEventListener('animationend', clearRipple);
    dot.addEventListener('animationcancel', clearRipple);
  }, true);

  /* a soft wave of the new theme spreads from the toggle while the background and the colours change */
  var tt = document.getElementById('theme-toggle'), ttClick = 0;
  if (tt) {
    tt.addEventListener('click', function () { ttClick = performance.now(); }, true);   // capture: runs before the app switches the theme
    new MutationObserver(function () {
      document.querySelectorAll('.empty-state').forEach(function (e) { e.classList.add('reveal-skip'); });   // one big animation at a time
      if (reduced || performance.now() - ttClick > 800) return;
      var r = tt.getBoundingClientRect(), dark = document.documentElement.dataset.theme === 'dark';
      var w = document.createElement('div');
      w.className = 'theme-wave';
      w.style.cssText = 'left:' + (r.left + r.width / 2) + 'px;top:' + (r.top + r.height / 2) + 'px;--s:' +
        (Math.max(innerWidth, innerHeight) * 1.5 / 30).toFixed(1) + ';background:radial-gradient(circle,' +
        (dark ? 'rgba(14,26,52,.9)' : 'rgba(240,247,243,.9)') + ' 0 45%,transparent 72%)';
      document.body.appendChild(w);
      setTimeout(function () { w.remove(); }, 1400);
    }).observe(document.documentElement, { attributes: true, attributeFilter: ['data-theme'] });
  }

  /* the first time, the eye of a folder pulses softly, so that one notices it can be pressed */
  var kbl = document.getElementById('kb-list');
  if (kbl) {
    var hinted = false;
    try { hinted = !!localStorage.getItem('nc-eye-hint'); } catch (e) { /* storage is optional */ }
    if (!hinted) {
      var tryHint = function () {
        var eye = kbl.querySelector('.kb-eye');
        if (reduced || !eye || eye._hint) return;
        eye._hint = true;
        eye.classList.add('hint');
        var stop = function () { eye.classList.remove('hint'); try { localStorage.setItem('nc-eye-hint', '1'); } catch (e) { /* optional */ } };
        eye.addEventListener('pointerenter', stop, { once: true });
        setTimeout(stop, 6000);
      };
      new MutationObserver(tryHint).observe(kbl, { childList: true });
      tryHint();
    }
  }
})();
