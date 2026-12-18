/* NutriChek — front-end logic. Talks to Python through window.pywebview.api.* */
(() => {
  'use strict';

  /* ------------------------------------------------------------ helpers */
  const $ = (sel, root = document) => root.querySelector(sel);
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const motionPref = window.matchMedia('(prefers-reduced-motion: reduce)');
  let reduced = motionPref.matches || ['calm','off'].includes(document.documentElement.dataset.motion);
  new MutationObserver(() => {
    reduced = motionPref.matches || ['calm','off'].includes(document.documentElement.dataset.motion);
  }).observe(document.documentElement, { attributes:true, attributeFilter:['data-motion'] });
  const raf2 = () => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));
  function focusBack(node) {           // after a panel closes, the keyboard goes back where it was
    if (!node || !document.contains(node) || typeof node.focus !== 'function') return;
    try { node.focus({ preventScroll: true }); } catch (e) { try { node.focus(); } catch (e2) { /* ignore */ } }
  }

  function el(tag, cls, html) {
    const n = document.createElement(tag);
    if (cls) n.className = cls;
    if (html != null) n.innerHTML = html;
    return n;
  }
  function plural(n, forms) {
    const a = Math.abs(n) % 100, b = a % 10;
    if (a > 10 && a < 20) return forms[2];
    if (b > 1 && b < 5) return forms[1];
    if (b === 1) return forms[0];
    return forms[2];
  }

  /* -------------------------------------------------------------- icons */
  const svg = (inner) =>
    `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${inner}</svg>`;

  function gearPath() {            // 8-tooth gear, generated so the geometry is exact
    const cx = 12, cy = 12, rOut = 10, rIn = 7.6, teeth = 8;
    const pt = (r, deg) => {
      const a = (deg * Math.PI) / 180;
      return `${(cx + r * Math.cos(a)).toFixed(2)} ${(cy + r * Math.sin(a)).toFixed(2)}`;
    };
    let d = '';
    for (let i = 0; i < teeth; i++) {
      const c = (360 / teeth) * i;
      const pts = [pt(rIn, c - 17), pt(rOut, c - 9), pt(rOut, c + 9), pt(rIn, c + 17)];
      d += (i === 0 ? 'M' : 'L') + pts.join(' L');
    }
    return `<path d="${d}Z"/><circle cx="12" cy="12" r="3.2"/>`;
  }

  const ICONS = {
    plus: svg('<path d="M12 5v14M5 12h14"/>'),
    pencil: svg('<path d="M4 20h4L19 9l-4-4L4 16v4z"/><path d="M13.5 6.5l4 4"/>'),
    trash: svg('<g class="tr-lid"><path d="M4 7h16"/><path d="M9 7V4h6v3"/></g><path d="M6 7l1 13h10l1-13"/><path d="M10 11v5M14 11v5"/>'),
    check: svg('<path d="M5 12.5l4.5 4.5L19 7.5" pathLength="1"/>'),
    x: svg('<path d="M6 6l12 12"/><path d="M18 6L6 18"/>'),
    file: svg('<path d="M6 3h8l4 4v14H6z"/><path d="M14 3v4h4M9 12h6M9 16h6"/>'),
    send: svg('<path d="M12 19V5M6 11l6-6 6 6"/>'),
    warning: svg('<path d="M12 4l9 16H3z"/><path d="M12 10v4M12 17v.5"/>'),
    swap: svg('<path d="M4 8h13l-3-3M20 16H7l3 3"/>'),
    list: svg('<path d="M9 6h11M9 12h11M9 18h11M4 6h1M4 12h1M4 18h1"/>'),
    chat: svg('<path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z"/>'),
    spark: svg('<path d="M12 3v5M12 16v5M3 12h5M16 12h5M6 6l3 3M15 15l3 3M18 6l-3 3M9 15l-3 3"/>'),
    chevron: svg('<path d="M6 9l6 6 6-6"/>'),
    speaker: svg('<path class="sp-body" d="M4 9.5v5h3.5l4.5 4v-13l-4.5 4z"/><path class="sp-w1" d="M15.4 9.3a3.7 3.7 0 0 1 0 5.4"/><path class="sp-w2" d="M18.3 6.6a7.6 7.6 0 0 1 0 10.8"/>'),
    page: svg('<path d="M7 3h7l4 4v14H7z"/><path d="M14 3v4h4"/><path d="M10 12h5M10 16h5"/>'),
    coin: svg('<circle class="co-r" cx="12" cy="12" r="8.5"/><path class="co-p" d="M10 16.6V7.8h3.1a2.3 2.3 0 0 1 0 4.6H10M8.9 14.4h4.9"/>'),
    wave: svg('<path class="wv-1" d="M4 10v4"/><path class="wv-2" d="M8 6.5v11"/><path class="wv-3" d="M12 3.5v17"/><path class="wv-4" d="M16 7.5v9"/><path class="wv-5" d="M20 10v4"/>'),
    pause: svg('<path d="M9 5.5v13M15 5.5v13"/>'),
    play: svg('<path d="M8 5.5v13l10.5-6.5z"/>'),
    stop: svg('<rect x="6.5" y="6.5" width="11" height="11" rx="2"/>'),
    word: svg('<path d="M6 3h8l4 4v14H6z"/><path d="M14 3v4h4M9 11l1.2 6 1.8-5 1.8 5 1.2-6"/>'),
    search: svg('<circle cx="11" cy="11" r="6.5"/><path d="M16 16l4.5 4.5"/>'),
    star: svg('<path d="M12 3.5l2.6 5.4 5.9.8-4.3 4.1 1 5.9L12 16.9 6.8 19.7l1-5.9L3.5 9.7l5.9-.8z"/>'),
    chart: svg('<path class="ch-1" d="M4 20V10"/><path class="ch-2" d="M10 20V4"/><path class="ch-3" d="M16 20v-7"/><path d="M21 20H3"/>'),
    download: svg('<path class="dl-arrow" d="M12 4v11M7 11l5 5 5-5"/><path class="dl-tray" d="M5 20h14"/>'),
    globe: svg('<circle cx="12" cy="12" r="9"/><path class="gl-m" d="M12 3c2.5 2.6 3.8 5.6 3.8 9S14.5 18.4 12 21c-2.5-2.6-3.8-5.6-3.8-9S9.5 5.6 12 3z"/><path d="M3.6 9h16.8M3.6 15h16.8"/>'),
    copy: svg('<rect class="cp-f" x="8" y="8" width="11" height="12"/><path class="cp-b" d="M5 16V4h10"/>'),
    note: svg('<path d="M5 4h14v13l-4 4H5z"/><path d="M15 21v-4h4M8 9h8M8 13h5"/>'),
    book: svg('<path d="M4 5h6a2 2 0 0 1 2 2v13a2 2 0 0 0-2-2H4zM20 5h-6a2 2 0 0 0-2 2v13a2 2 0 0 1 2-2h6z"/>'),
    pin: svg('<path d="M9 4h6l-1 5 3 3v2H7v-2l3-3zM12 14v6"/>'),
    upload: svg('<path class="up-arrow" d="M12 16V5M7 9l5-5 5 5"/><path class="dl-tray" d="M5 20h14"/>'),
    eye: svg('<path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>'),
    eyeOff: svg('<path d="M3 11c2 3.4 5.2 5.4 9 5.4s7-2 9-5.4M6.2 14.9l-1.8 2.4M12 16.6V20M17.8 14.9l1.8 2.4"/>'),
    folder: svg('<path d="M3 7a2 2 0 0 1 2-2h4l2 2.5h8a2 2 0 0 1 2 2V18a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z"/>'),
    dots: svg('<circle cx="5.5" cy="12" r="1.2"/><circle cx="12" cy="12" r="1.2"/><circle cx="18.5" cy="12" r="1.2"/>'),
    edit: svg('<path d="M4 20l1-4 11-11 3 3L8 19zM14 7l3 3"/>'),
    mkHit: svg('<path d="M5 12.5l4.5 4.5L19 7.5"/>'),
    mkWeak: svg('<path d="M3.5 12c2.2-4 4.4-4 8.5 0s6.3 4 8.5 0"/>'),
    mkNone: svg('<path d="M6 6l12 12M18 6L6 18"/>'),
    gear: svg(gearPath()),
    tag: svg('<path d="M4 4h7l9 9-7 7-9-9z"/><circle cx="8.5" cy="8.5" r="1.4"/>'),
  };
  Object.keys(ICONS).forEach((k) => { ICONS[k] = ICONS[k].replace('<svg ', `<svg class="ic ic-${k}" `); });   // a hook per icon
  /* one eye for both states: the lid closes and opens (see .kb-eye in fx.css) */
  const EYE = '<svg class="eye" viewBox="0 0 24 24" aria-hidden="true"><path class="eye-o" d="M2 12C2 12 5.6 5 12 5S22 12 22 12S18.4 19 12 19S2 12 2 12Z"/>' +
    '<g class="eye-iris"><circle cx="12" cy="12" r="3"/></g><path class="eye-lash" d="M8.2 15.7l-1.3 2.3M15.8 15.7l1.3 2.3"/></svg>';
  function folderSvg(ext) {
    const t = (ext || '').toUpperCase().slice(0, 4);
    const paper = t
      ? `<g class="fi-paper e-${t.toLowerCase()}"><rect x="8" y="1.5" width="16" height="17" rx="2.2"/><text x="16" y="12.6" text-anchor="middle" font-size="${t.length > 3 ? 5.1 : 6.3}">${t}</text></g>`
      : '';
    return '<svg class="fi" viewBox="0 0 32 28" aria-hidden="true">' +
      '<path class="fi-back" d="M3 6.5A2.5 2.5 0 0 1 5.5 4h6.2l2.6 3H26.5A2.5 2.5 0 0 1 29 9.5v13A2.5 2.5 0 0 1 26.5 25h-21A2.5 2.5 0 0 1 3 22.5z"/>' +
      paper + '<path class="fi-front" d="M2.6 12.5h26.8l-1.5 10.4a2.5 2.5 0 0 1-2.5 2.1H6.6a2.5 2.5 0 0 1-2.5-2.1z"/></svg>';
  }
  function dominantExt(f) {                           // the file type there is most of in the folder
    const n = {};
    (f.documents || []).forEach((d) => {
      const m = /\.([A-Za-z0-9]{2,5})$/.exec(d.name || '');
      if (m) n[m[1].toLowerCase()] = (n[m[1].toLowerCase()] || 0) + 1;
    });
    let best = '', c = 0;
    Object.keys(n).forEach((k) => { if (n[k] > c) { c = n[k]; best = k; } });
    return best;
  }
  function fillIcons(root = document) {
    root.querySelectorAll('[data-icon]').forEach((n) => {
      if (!n.firstElementChild) n.innerHTML = ICONS[n.dataset.icon] || '';
    });
  }

  /* -------------------------------------------------------------- state */
  const store = {
    get(k, d) { try { const v = localStorage.getItem(k); return v === null ? d : v; } catch (e) { return d; } },
    set(k, v) { try { localStorage.setItem(k, v); } catch (e) { /* storage may be unavailable */ } },
  };
  const S = {
    sessions: [],
    documents: [],       // every file of the library (flat)
    folders: [],         // folders with their files; `visible` is the eye of the active session
    usage: null,         // tokens by day, from the backend (all model calls, not tied to sessions)
    marks: {},           // file id -> 'hit' | 'weak' | 'none' for the last answer
    cited: null,         // the file the last answer quotes
    activeId: null,
    settings: null,
    runs: {},            // sessionId -> running work: {kind:'ask'|'batch', ...}; sessions work in the background
    drafts: {},          // sessionId -> unsent text
    unread: new Set(),   // sessions that finished something while not in view
    notices: {},         // sessionId -> error to show when the session is opened
    trash: [],           // sessions deleted in this run, restorable until the app closes
    picker: null,
    switching: 0,
    upload: null,
    batchOpen: false,
    side: null,          // open side panel: 'search' | 'marks' | 'stats' | 'export' | 'tags'
    tags: {},            // sessionId -> [tag, ...]
    collections: [],     // [{name, count}] built from the tags of all chats
    tagFilter: store.get('nc-tag-filter', '') || '',
    features: {},
    version: '',
    mode: ['check', 'explain', 'chat'].includes(store.get('nc-mode', 'check')) ? store.get('nc-mode', 'check') : 'check',
    lastMode: ['check', 'explain'].includes(store.get('nc-mode', 'check')) ? store.get('nc-mode', 'check') : 'check',
    think: store.get('nc-think', '0') === '1',
    scale: 1,
  };
  const activeRun = () => S.runs[S.activeId] || null;
  const askOptions = (force) => ({ reasoning: !!(force || S.think) });

  /* ---------------------------------------------------------------- API */
  async function call(name, ...args) {
    const api = window.pywebview && window.pywebview.api;
    if (!api || typeof api[name] !== 'function') {
      return { ok: false, code: 'internal', error: 'Нет связи с приложением. Перезапустите NutriChek.' };
    }
    try {
      return await api[name](...args);
    } catch (e) {
      return { ok: false, code: 'internal', error: 'Что-то пошло не так. Попробуйте ещё раз.' };
    }
  }
  function whenReady() {
    return new Promise((resolve) => {
      if (window.pywebview && window.pywebview.api) return resolve();
      window.addEventListener('pywebviewready', () => resolve(), { once: true });
      setTimeout(resolve, 4000);
    });
  }

  /* ------------------------------------------------------ soft removal */
  function softRemove(node, cls = 'removing', ms = 300) {
    if (!node || !node.parentNode) return Promise.resolve();
    node.classList.add(cls);
    return sleep(reduced ? 0 : ms).then(() => node.remove());
  }

  /* ----------------------------------------------------------- scrollers */
  function bindScrollers() {
    document.querySelectorAll('.scroller').forEach((sc) => {
      let t;
      sc.addEventListener('scroll', () => {
        sc.classList.add('is-scrolling');
        clearTimeout(t);
        t = setTimeout(() => sc.classList.remove('is-scrolling'), 2000);
      }, { passive: true });
    });
  }

  /* -------------------------------------------------------------- scale */
  const fullScaleMotion = () => document.documentElement.dataset.motion === 'normal' && !document.hidden;
  let scaleFrame = 0, visibleScale = 1;
  function applyScale(v, instant) {
    const n = Math.min(1.5, Math.max(0.85, Number(v) || 1));
    const stage = $('#stage');
    const start = visibleScale, at = performance.now();
    const slider = $('#scale-input');
    const drag = slider.matches(':active');
    const pane = slider.closest('.panel-body');
    const anchor = !instant && pane && slider.closest('#settings.open') && slider.getBoundingClientRect();
    const center = anchor && anchor.top + anchor.height / 2;
    const anchored = anchor && center >= pane.getBoundingClientRect().top && center <= pane.getBoundingClientRect().bottom;
    if (anchored) window.ncMotion?.stop();
    const ms = drag ? 110 : 360;
    cancelAnimationFrame(scaleFrame);
    function paint(now) {
      const t = instant || document.documentElement.dataset.motion !== 'normal' ?
        1 : Math.min(1, Math.max(0,(now-at)/ms));
      visibleScale = t === 1 ? n : start + (n-start)*(1-(1-t)**3);
      stage.style.setProperty('--s', String(visibleScale));
      $('#toast')?.style.setProperty('--s', String(visibleScale));
      stage.toggleAttribute('data-scaled', visibleScale !== 1);
      stage.toggleAttribute('data-zooming', t < 1);
      if (anchored) {
        const bounds = pane.getBoundingClientRect(), box = slider.getBoundingClientRect();
        const target = Math.min(bounds.bottom-28, Math.max(center,bounds.top+28));
        pane.scrollTop += (box.top+box.height/2-target)/visibleScale;
      }
      if (t < 1) scaleFrame = requestAnimationFrame(paint);
      else window.dispatchEvent(new Event('nc-scale-end'));
    }
    const resize = anchored && n !== start && fullScaleMotion() && window.ncMotion?.resize;
    if (resize) resize(n, slider, () => paint(at+ms), drag ? 145 : 360);
    else if (instant || n === start) paint(at+ms);
    else scaleFrame = requestAnimationFrame(paint);
    S.scale = n;
    if (S.settings) S.settings.scale = n;
    store.set('nc-scale', String(n));
    const inp = $('#scale-input');
    if (inp) inp.value = String(Math.round(n * 100));
    const lab = $('#scale-value');
    if (lab) lab.textContent = Math.round(n * 100) + '%';
  }
  let scaleTimer = null;
  function nudgeScale(delta, reset) {
    applyScale(reset ? 1 : Math.round(((S.scale || 1) + delta) * 100) / 100);
    clearTimeout(scaleTimer);
    scaleTimer = setTimeout(() => call('set_scale', S.scale), 400);
  }

  /* --------------------------------------------------------------- toast */
  let toastTimer = null;
  function toast(text) {
    const t = $('#toast');
    t.textContent = text;
    t.classList.add('show');
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => t.classList.remove('show'), 2200);
  }
  /* Short messages (the toast and «session deleted · Undo») are shown above the input bar, not over it: the
     bar's place is measured and put into CSS variables. */
  function syncDockVars() {
    const dock = $('#dock');
    if (!dock || $('#stage')?.hasAttribute('data-zooming')) return;
    const r = dock.getBoundingClientRect(), root = document.documentElement.style;
    if (!r.width || !r.height) { ['--dock-up', '--dock-cx', '--dock-w'].forEach((k) => root.removeProperty(k)); return; }
    root.setProperty('--dock-up', Math.round(window.innerHeight - r.top + 12) + 'px');
    root.setProperty('--dock-cx', Math.round(r.left + r.width / 2) + 'px');
    root.setProperty('--dock-w', Math.round(r.width) + 'px');
  }
  function initDockVars() {
    const dock = $('#dock');
    if (!dock) return;
    syncDockVars();
    window.addEventListener('resize', syncDockVars);
    window.addEventListener('nc-scale-end', syncDockVars);
    if (window.ResizeObserver) new ResizeObserver(syncDockVars).observe(dock);   // the bar grows with the text and folds away
  }
  /* ------------------------------------------------ whole words, hyphens by syllables (v1.8)
     Names, titles, hints and the text of the document viewer never break by letters: a long Russian word gets
     break points between syllables (soft hyphens, see hyphen.js), and the browser uses one only when the word does
     not fit. The break points are added to text as it appears, and removed again when text is copied or read back. */
  const plain = (t) => (window.NutriHyphen ? window.NutriHyphen.strip(t) : String(t == null ? '' : t));
  const HY_SEL = '.kb-fd, .lib-name, .doc-name, .viewer-title span, .vc-opt-name, .vc-opt-hint, .dd-label, .rv-t, .tp-note, .undo-text, #toast, .v-p, .v-h, .v-list li, .a-expl, .hint, .empty-note, .mark-q, .mark-a, .hit-snip, .wn-body, .update-text';
  function hyphenateIn(root) {
    const H = window.NutriHyphen;
    if (!H || !root) return;
    const scope = root.nodeType === 1 ? root : root.parentElement;
    if (!scope) return;
    const walker = document.createTreeWalker(scope, NodeFilter.SHOW_TEXT);
    const nodes = [];
    for (let n = walker.nextNode(); n; n = walker.nextNode()) nodes.push(n);
    if (scope.nodeType === 1 && root.nodeType === 3) nodes.push(root);
    nodes.forEach((t) => {
      const v = t.nodeValue, host = t.parentElement;
      if (!v || v.length < 8 || v.indexOf('\u00AD') >= 0 || !host) return;
      if (!host.closest(HY_SEL) || host.closest('input, textarea, script, style, code, pre')) return;
      const h = H.hyphenate(v);
      if (h !== v) t.nodeValue = h;
    });
  }
  function initHyphenation() {
    if (!window.NutriHyphen || !window.MutationObserver) return;
    let queue = new Set(), planned = false;
    const flush = () => { planned = false; const roots = [...queue]; queue = new Set(); roots.forEach((r) => { if (r.isConnected) hyphenateIn(r); }); };
    new MutationObserver((muts) => {
      muts.forEach((m) => { queue.add(m.type === 'characterData' ? m.target : m.target); });
      if (!planned) { planned = true; requestAnimationFrame(flush); }
    }).observe(document.body, { childList: true, subtree: true, characterData: true });
    hyphenateIn(document.body);
    document.addEventListener('copy', (e) => {                    // the break points never reach the clipboard
      const selection = window.getSelection && window.getSelection();
      const sel = String(selection || '');
      if (e.clipboardData && sel && selection.rangeCount === 1) {
        const node = selection.getRangeAt(0).commonAncestorContainer;
        const el = node.nodeType === 1 ? node : node.parentElement;
        const title = el?.closest('.s-title');
        if (title?.title && plain(sel) === plain(title.textContent)) {
          e.clipboardData.setData('text/plain', plain(title.title));
          e.preventDefault();
          return;
        }
      }
      if (sel.indexOf('\u00AD') >= 0 && e.clipboardData) { e.clipboardData.setData('text/plain', plain(sel)); e.preventDefault(); }
    });
  }
  /* A text made shorter for a title: by the end of a sentence or at a word, never in the middle of a word
     (the same rule as backend/textutil.py). */
  function shortenText(text, max) {
    const t = String(text || '').replace(/\s+/g, ' ').trim();
    if (t.length <= max) return t;
    const head = t.slice(0, max);
    let end = -1;
    head.replace(/[.!?…](?=\s)/g, (m, i) => { end = i + 1; return m; });
    if (end >= max * 0.55) return head.slice(0, end).trim();
    const at = head.lastIndexOf(' ');
    const cut = /\s/.test(t.charAt(max)) ? head : (at >= max * 0.4 ? head.slice(0, at) : head);
    return cut.replace(/[\s,;:–—-]+$/, '') + '…';
  }
  function announce(text) {                              // read aloud by screen readers: «answer is ready»
    let r = $('#sr-live');
    if (!r) {
      r = el('div', 'sr-only');
      r.id = 'sr-live';
      r.setAttribute('aria-live', 'polite');
      r.setAttribute('role', 'status');
      document.body.append(r);
    }
    r.textContent = '';
    setTimeout(() => { r.textContent = text; }, 40);
  }
  const PENDING_NOTES = new Set();                       // notes typed but not yet saved
  function flushNotes() { [...PENDING_NOTES].forEach((fn) => fn()); }
  async function copyText(text) {
    try {
      await navigator.clipboard.writeText(text);
      return true;
    } catch (e) {
      const ta = document.createElement('textarea');
      ta.value = text;
      ta.style.cssText = 'position:fixed;left:-9999px;top:0;opacity:0';
      document.body.append(ta);
      ta.select();
      let ok = false;
      try { ok = document.execCommand('copy'); } catch (e2) { ok = false; }
      ta.remove();
      return ok;
    }
  }

  /* -------------------------------------------------------------- theme */
  let paletteTransition, requestedTheme;
  function applyTheme(theme, animate) {
    const root = document.documentElement;
    const morph = animate && root.dataset.motion === 'normal' && !motionPref.matches;
    requestedTheme = theme;
    const update = () => {
      if (requestedTheme !== theme) return;
      root.classList.add('theme-switch');
      root.dataset.theme = theme;
      void root.offsetWidth;
      root.classList.remove('theme-switch');
    };
    paletteTransition?.skipTransition();
    if (morph && document.startViewTransition && !document.hidden) {
      // Crossfade the rendered surfaces once. The live SVG keeps its own timeline.
      const transition = document.startViewTransition(update);
      paletteTransition = transition;
      transition.ready.catch(() => {});
      transition.finished.then(() => {
        if (paletteTransition === transition) paletteTransition = null;
      });
    } else update();
    try { localStorage.setItem('nc-theme', theme); } catch (e) { /* storage may be unavailable */ }
  }
  function toggleTheme() {
    const next = (requestedTheme || document.documentElement.dataset.theme) === 'dark' ? 'light' : 'dark';
    applyTheme(next, true);
    call('set_theme', next);
  }

  /* ----------------------------------------------------------- sessions */
  const DRAG = { active: false };
  const LIVE = {};                                    // sessionId -> text typed so far as the question (shown as the title)
  const titleOf = (s) => LIVE[s.id] || s.title;
  const sizeTitle = (box, text) => { if (box) box.dataset.len = text.length > 70 ? 'xl' : text.length > 38 ? 'l' : 's'; };
  function typeInto(node, text) {                     // set the title directly: no erase, no flicker
    if (!node) return;
    node._target = text;
    clearInterval(node._tt);
    node.title = text;
    if (node.textContent !== text) node.textContent = text;
    node.classList.remove('typing');
  }
  function pruneLive() {                              // a typed title with no question behind it is dropped
    Object.keys(LIVE).forEach((id) => {
      const draft = (id === S.activeId ? qInput.value : S.drafts[id]) || '';
      if (!S.runs[id] && !draft.trim()) delete LIVE[id];
    });
  }
  const FRESH_TITLE = /нов(ая|ый)|new|без назван|untitled/i;
  function liveTitleSync() {
    const sess = activeSession();
    if (!sess) return;
    const text = qInput.value.replace(/\s+/g, ' ').trim().slice(0, 80);
    const eligible = sess.count === 0 && !S.runs[sess.id] && FRESH_TITLE.test(sess.title);
    if (eligible && text) { if (LIVE[sess.id] === text) return; LIVE[sess.id] = text; }
    else if (LIVE[sess.id] && !S.runs[sess.id]) delete LIVE[sess.id];
    else return;
    renderSessions();                                    // the list shows the letters at once, the top bar follows after a pause
    clearTimeout(liveTop);
    if (LIVE[sess.id]) { liveTop = setTimeout(applyLiveTop, 900); return; }
    const span = $('#topbar-title');
    span.classList.remove('typing');
    setTopbarTitle(sess.title, { type: true });
  }
  let liveTop = 0;
  function applyLiveTop() {
    const sess = activeSession();
    if (!sess || !LIVE[sess.id]) return;
    const span = $('#topbar-title'), box = $('.session-name');
    clearInterval(span._tt); span._target = null;
    span.textContent = LIVE[sess.id]; span.title = LIVE[sess.id];
    span.classList.add('typing'); sizeTitle(box, LIVE[sess.id]);
  }
  // Limit only the label. Editing and tooltips always use the full name.
  const graphemes = typeof Intl.Segmenter === 'function' ? new Intl.Segmenter('ru') : null;
  function shortName(name) {
    const text = String(name || '');
    if (text.length <= 30) return text;
    let count = 0;
    for (const part of graphemes ? graphemes.segment(text) : text) {
      if (++count === 31) return text.slice(0, graphemes ? part.index : Array.from(text).slice(0, 30).join('').length).trimEnd() + '…';
    }
    return text;
  }
  function sessionEl(s) {
    const li = el('li', 'session');
    li.dataset.id = s.id;
    li.tabIndex = 0;
    li.innerHTML = `
      <i class="s-glow"></i><i class="bar"></i><i class="s-state" aria-hidden="true"></i>
      <div class="s-main">
        <div class="s-title"></div><div class="s-meta"></div>
        <div class="s-tags" hidden></div>
        <div class="s-rename"><div class="field"><input type="text" maxlength="80" aria-label="Название сессии"></div>
          <button class="s-ok" type="button" data-act="rename-save" aria-label="Сохранить">${ICONS.check}</button></div>
      </div>
      <div class="s-actions">
        <button class="icon-btn sm" type="button" data-act="pin" aria-label="Закрепить" title="Закрепить вверху">${ICONS.pin}</button>
        <button class="icon-btn sm" type="button" data-act="rename" aria-label="Переименовать" title="Переименовать">${ICONS.pencil}</button>
        <button class="icon-btn sm" type="button" data-act="delete" aria-label="Удалить" title="Удалить">${ICONS.trash}</button>
      </div>
      <div class="s-confirm"><span>При закрытии приложения корзина очищается.</span>
        <button class="btn btn-del" type="button" data-act="delete-yes">Удалить</button></div>`;
    li.addEventListener('mouseleave', () => li.classList.remove('confirming'));
    return li;
  }
  function updateSessionEl(li, s) {
    if (!li.classList.contains('renaming')) {
      const t = $('.s-title', li), live = LIVE[s.id];
      const full = live || s.title;
      const visible = shortName(full);
      const label = window.NutriHyphen?.hyphenate(visible) ?? visible;
      if (t.textContent !== label) t.textContent = label;
      t.title = full;
      t.classList.toggle('typing', !!live);
      li._seen = true;
    }
    $('.s-meta', li).textContent = `${s.count} ${plural(s.count, ['вопрос', 'вопроса', 'вопросов'])}`;
    const tagBox = $('.s-tags', li);
    if (tagBox) {
      const names = S.tags[s.id] || [];
      tagBox.hidden = !names.length;
      tagBox.replaceChildren();
      if (names.length) {
        names.slice(0, 2).forEach((name) => {
          const chip = el('i', 's-tag');
          chip.textContent = name;
          tagBox.append(chip);
        });
        if (names.length > 2) {
          const more = el('i', 's-tag more');
          more.textContent = '+' + (names.length - 2);
          tagBox.append(more);
        }
        tagBox.title = names.join(' · ');
      }
    }
    li.classList.toggle('active', s.id === S.activeId);
    li.classList.toggle('pinned', !!s.pinned);
    const pinBtn = $('[data-act="pin"]', li);
    if (pinBtn) {
      pinBtn.classList.toggle('on', !!s.pinned);
      pinBtn.title = s.pinned ? 'Открепить' : 'Закрепить вверху';
      pinBtn.setAttribute('aria-label', pinBtn.title);
    }
    li.classList.toggle('running', !!S.runs[s.id]);
    li.classList.toggle('unread', S.unread.has(s.id) && s.id !== S.activeId);
  }
  function sortedSessions(list = S.sessions) {          // the order the user dragged the sessions into (pinned ones stay on top)
    let order = [];
    try { order = JSON.parse(store.get('nc-session-order', '[]')) || []; } catch (e) { order = []; }
    if (!order.length) return list;
    const idx = new Map(order.map((id, i) => [id, i]));
    return list.map((x, i) => ({ x, i })).sort((a, b) => {
      const pa = a.x.pinned ? 0 : 1, pb = b.x.pinned ? 0 : 1;
      if (pa !== pb) return pa - pb;
      const ia = idx.has(a.x.id) ? idx.get(a.x.id) : -1, ib = idx.has(b.x.id) ? idx.get(b.x.id) : -1;
      return ia !== ib ? ia - ib : a.i - b.i;
    }).map((o) => o.x);
  }
  const tagKey = (name) => String(name || '').toLocaleLowerCase('ru').trim();
  function visibleSessions() {                          // the sidebar shows one collection at a time
    if (!S.tagFilter) return S.sessions;
    const want = tagKey(S.tagFilter);
    return S.sessions.filter((s) => (S.tags[s.id] || []).some((n) => tagKey(n) === want));
  }
  function countUp(node, to, fmt) {
    if (reduced || !isFinite(to)) { node.textContent = fmt(to); return; }
    const t0 = performance.now();
    (function step(now) {
      const k = Math.min(1, (now - t0) / 800), e = 1 - Math.pow(1 - k, 3);
      node.textContent = fmt(to * e);
      if (k < 1 && node.isConnected) requestAnimationFrame(step); else node.textContent = fmt(to);
    })(t0);
  }
  function renderSessions() {
    pruneLive();
    const list = $('#session-list');
    const shown = visibleSessions();
    const existing = new Map();
    [...list.children].forEach((li) => { if (!li.classList.contains('removing')) existing.set(li.dataset.id, li); });
    if (DRAG.active) {                                   // while a session is dragged only the texts are refreshed
      shown.forEach((s) => { const li = existing.get(s.id); if (li) updateSessionEl(li, s); });
      return;
    }
    const reposition = window.ncMotion?.beforeList(list,'id');
    const keep = new Set(shown.map((x) => x.id));
    existing.forEach((li, id) => {                       // the leaving ones are marked first, so the reordering below leaves them where they are
      if (!keep.has(id)) { existing.delete(id); removeSessionEl(li); }
    });
    let prev = null;
    // a session that is still flying away is skipped, so a second render cannot throw it to the bottom of the list
    const nextLive = (n) => { while (n && n.classList.contains('removing')) n = n.nextElementSibling; return n; };
    sortedSessions(shown).forEach((s) => {
      let li = existing.get(s.id);
      if (!li) {
        li = sessionEl(s);
        li.classList.add('entering');
        li.addEventListener('animationend', () => li.classList.remove('entering'), { once: true });
      }
      existing.delete(s.id);
      updateSessionEl(li, s);
      const ref = nextLive(prev ? prev.nextElementSibling : list.firstElementChild);
      if (ref !== li) list.insertBefore(li, ref);
      prev = li;
    });
    if (S.tagFilter && !shown.length && !list.querySelector('.tag-empty:not(.removing)')) {
      list.append(el('li', 'tag-empty', 'В этой подборке пока нет чатов.'));
    }
    reposition?.();
  }
  /* ------------------------------------------------- tags and collections */
  function applyTagsData(data) {
    S.tags = (data && data.by_session) || {};
    S.collections = (data && data.collections) || [];
    if (S.tagFilter && !S.collections.some((c) => tagKey(c.name) === tagKey(S.tagFilter))) {
      S.tagFilter = '';
      store.set('nc-tag-filter', '');
    }
    renderTags();
    renderSessions();
  }

  function setTagFilter(name) {
    S.tagFilter = name || '';
    store.set('nc-tag-filter', S.tagFilter);
    renderTags();
    renderSessions();
    const shown = visibleSessions();
    if (shown.length && !shown.some((s) => s.id === S.activeId)) selectSession(shown[0].id);
  }

  function renderTags() {
    const bar = $('#tag-bar');
    if (!bar) return;
    const items = S.collections || [];
    if (S.tagFilter && !items.some((c) => tagKey(c.name) === tagKey(S.tagFilter))) {   // the collection is gone
      S.tagFilter = '';
      store.set('nc-tag-filter', '');
    }
    bar.hidden = !items.length;
    bar.replaceChildren();
    if (!items.length) return;
    const chip = (label, value, count, on) => {
      const b = el('button', 'tag-chip' + (on ? ' on' : ''));
      b.type = 'button';
      b.setAttribute('aria-pressed', on ? 'true' : 'false');
      const t = el('span', 'tag-label');
      t.textContent = label;
      b.append(t);
      if (count != null) {
        const c = el('i', 'tag-count');
        c.textContent = String(count);
        b.append(c);
      }
      b.addEventListener('click', () => setTagFilter(on ? '' : value));
      return b;
    };
    bar.append(chip('Все чаты', '', S.sessions.length, !S.tagFilter));
    items.forEach((c) => bar.append(chip(c.name, c.name, c.count, tagKey(S.tagFilter) === tagKey(c.name))));
  }

  const tagQueue = {};                                  // one save per chat at a time, latest answer wins
  const tagSeq = {};
  function saveSessionTags(sessionId, names) {
    S.tags[sessionId] = names.slice();                  // the click is shown at once, before the backend answers
    renderTags();
    renderSessions();
    if (S.side === 'tags') rebuildTagsPanel();
    const seq = (tagSeq[sessionId] = (tagSeq[sessionId] || 0) + 1);
    const run = async () => {
      const r = await call('set_session_tags', sessionId, names);
      if (!r.ok) { showToastError(r.error); await refreshTagsSoon(); return; }
      if (seq !== tagSeq[sessionId]) return;            // a newer click has its own answer on the way
      applyTagsData(r.data);
      if (S.side === 'tags') rebuildTagsPanel();
    };
    tagQueue[sessionId] = (tagQueue[sessionId] || Promise.resolve()).then(run, run);
    return tagQueue[sessionId];
  }

  async function refreshTagsSoon() {                    // after a chat is deleted or restored
    const r = await call('get_tags');
    if (r.ok) applyTagsData(r.data);
  }

  function rebuildTagsPanel() {
    const body = $('#side-body');
    if (!body) return;
    const top = body.scrollTop;
    body.replaceChildren();
    buildTags(body);
    body.scrollTop = top;
  }

  function buildTags(body) {
    const sid = S.activeId;
    if (!sid) { body.append(emptyNote('Сначала создайте чат.')); return; }
    const assigned = (S.tags[sid] || []).slice();
    const current = () => (S.tags[sid] || []).slice();     // read at click time: two fast clicks must not lose a tag
    body.append(el('p', 'hint', 'Теги собирают чаты в подборки: нажмите подборку в списке слева, чтобы видеть только её чаты.'));

    const wrap = el('div', 'tag-edit');
    if (!assigned.length) wrap.append(el('span', 'tag-none', 'У этого чата пока нет тегов.'));
    assigned.forEach((name) => {
      const pill = el('span', 'tag-pill');
      const text = el('span');
      text.textContent = name;
      const x = el('button', 'tag-x', ICONS.x);
      x.type = 'button';
      x.setAttribute('aria-label', 'Убрать тег ' + name);
      x.title = 'Убрать тег';
      x.addEventListener('click', () => saveSessionTags(sid, current().filter((n) => tagKey(n) !== tagKey(name))));
      pill.append(text, x);
      wrap.append(pill);
    });
    body.append(wrap);

    const field = el('div', 'field');
    const input = el('input');
    input.type = 'text';
    input.maxLength = 24;
    input.placeholder = 'Новый тег, например «заявки»';
    input.setAttribute('aria-label', 'Новый тег');
    const addBtn = el('button', 'btn btn-soft sm', 'Добавить');
    addBtn.type = 'button';
    const add = () => {
      const value = input.value.trim();
      if (!value) return;
      saveSessionTags(sid, current().concat(value));
      input.value = '';
    };
    addBtn.addEventListener('click', add);
    input.addEventListener('keydown', (e) => { if (e.key === 'Enter') { e.preventDefault(); add(); } });
    field.append(input, addBtn);
    body.append(field);

    body.append(el('div', 'divider', '<b class="dot"></b><span>Все подборки</span>'));
    if (!S.collections.length) body.append(emptyNote('Подборок пока нет — добавьте первый тег.'));
    S.collections.forEach((c) => {
      const on = assigned.some((n) => tagKey(n) === tagKey(c.name));
      const row = el('div', 'tag-row' + (on ? ' on' : ''));
      const name = el('span', 'tname');
      name.textContent = c.name;
      const count = el('span', 'tcount');
      count.textContent = plural(c.count, ['чат', 'чата', 'чатов']);
      const toggle = el('button', 'btn btn-soft sm', on ? 'Убрать' : 'Добавить');
      toggle.type = 'button';
      toggle.setAttribute('aria-pressed', on ? 'true' : 'false');
      toggle.addEventListener('click', () => {
        const now = current();
        const has = now.some((n) => tagKey(n) === tagKey(c.name));
        saveSessionTags(sid, has ? now.filter((n) => tagKey(n) !== tagKey(c.name)) : now.concat(c.name));
      });
      const del = el('button', 'icon-btn sm', ICONS.trash);
      del.type = 'button';
      del.setAttribute('aria-label', 'Удалить подборку ' + c.name);
      del.title = 'Удалить подборку (чаты останутся)';
      del.addEventListener('click', async () => {
        if (!window.confirm('Удалить подборку «' + c.name + '»? Чаты останутся, тег снимется.')) return;
        const r = await call('delete_collection', c.name);
        if (!r.ok) return showToastError(r.error);
        applyTagsData(r.data);
        rebuildTagsPanel();
      });
      row.append(name, count, toggle, del);
      body.append(row);
    });
  }

  function removeSessionEl(li) {
    if (reduced) { li.remove(); return; }
    li.classList.add('removing');
    li.style.pointerEvents = 'none';
    const cs = getComputedStyle(li);
    const h = li.offsetHeight, f = (p) => parseFloat(cs[p]) || 0;
    const box = { h, mt: f('marginTop'), mb: f('marginBottom'), pt: f('paddingTop'), pb: f('paddingBottom'), bt: f('borderTopWidth'), bb: f('borderBottomWidth') };
    li.style.height = h + 'px';
    li.style.zIndex = '3';
    // a step forward, as if it gathers speed, then it rushes away into the depth
    li.animate([
      { transform: 'perspective(700px) translate3d(0,0,0) scale(1)', opacity: 1, filter: 'blur(0px)', offset: 0, easing: 'cubic-bezier(.2,.8,.3,1)' },
      { transform: 'perspective(700px) translate3d(10px,0,90px) scale(1.06)', opacity: 1, filter: 'blur(0px)', offset: 0.28, easing: 'cubic-bezier(.6,0,1,.5)' },
      { transform: 'perspective(700px) translate3d(-40px,0,-380px) scale(.4)', opacity: 0, filter: 'blur(8px)', offset: 1 },
    ], { duration: 760, fill: 'forwards' });
    // the sessions around close the gap smoothly while it is still leaving
    const neighbours = [];
    for (let n = li.nextElementSibling; n; n = n.nextElementSibling) if (!n.classList.contains('removing')) neighbours.push(n);
    setTimeout(() => {
      li.style.overflow = 'hidden';
      li.animate([
        { height: box.h + 'px', marginTop: box.mt + 'px', marginBottom: box.mb + 'px', paddingTop: box.pt + 'px', paddingBottom: box.pb + 'px', borderTopWidth: box.bt + 'px', borderBottomWidth: box.bb + 'px' },
        { height: '0px', marginTop: '0px', marginBottom: '0px', paddingTop: '0px', paddingBottom: '0px', borderTopWidth: '0px', borderBottomWidth: '0px' },
      ], { duration: 560, easing: 'cubic-bezier(.3,.9,.2,1)', fill: 'forwards' });
      neighbours.forEach((n, i) => {                      // a small follow-through, one after another
        if (n.classList.contains('dragging') || n.style.transform) return;
        n.animate([{ transform: 'translateY(0)' }, { transform: 'translateY(-5px)', offset: 0.5 }, { transform: 'translateY(0)' }],
          { duration: 640, delay: i * 34, easing: 'ease-in-out' });
      });
    }, 300);
    setTimeout(() => li.remove(), 980);
  }

  /* Sessions can be dragged to a new place. The others make room smoothly, the dragged one settles into its slot. */
  function bindSessionDrag() {
    const list = $('#session-list');
    if (!list || list._drag) return;
    list._drag = true;
    const scroller = list.closest('.scroller');
    let st = null, suppress = false;
    const items = () => [...list.children].filter((n) => !n.classList.contains('removing'));
    list.addEventListener('click', (e) => { if (suppress) { suppress = false; e.stopPropagation(); e.preventDefault(); } }, true);
    list.addEventListener('pointerdown', (e) => {
      if (e.button !== 0) return;
      const li = e.target.closest('.session');
      if (!li || e.target.closest('button, input, .s-rename, .s-confirm')) return;
      if (li.classList.contains('renaming') || li.classList.contains('confirming') || list.classList.contains('locked')) return;
      st = { li, x0: e.clientX, y0: e.clientY, cy: e.clientY, started: false, pid: e.pointerId };
    });
    function begin() {
      const arr = items();
      st.arr = arr; st.i0 = arr.indexOf(st.li); st.j = st.i0;
      st.sc0 = scroller ? scroller.scrollTop : 0;
      st.tops = arr.map((n) => n.offsetTop); st.hs = arr.map((n) => n.offsetHeight);
      st.gap = arr.length > 1 ? Math.max(0, st.tops[1] - st.tops[0] - st.hs[0]) : 6;
      st.shift = st.hs[st.i0] + st.gap;
      const pin = st.li.classList.contains('pinned');
      st.lo = arr.findIndex((n) => n.classList.contains('pinned') === pin);
      st.hi = arr.length - 1 - [...arr].reverse().findIndex((n) => n.classList.contains('pinned') === pin);   // pinned and normal ones stay apart
      arr.forEach((n) => { if (n !== st.li) n.style.transition = 'transform .4s cubic-bezier(.2,.9,.25,1.06)'; });
      st.li.style.transition = 'none';
      st.li.classList.add('dragging');
      list.classList.add('is-dragging');
      DRAG.active = true;
      try { st.li.setPointerCapture(st.pid); } catch (err) { /* optional */ }
      const tick = () => {
        if (!st || !st.started) return;
        if (scroller) {
          const r = scroller.getBoundingClientRect();
          if (st.cy < r.top + 38) scroller.scrollTop -= 9; else if (st.cy > r.bottom - 38) scroller.scrollTop += 9;
        }
        place();
        st.raf = requestAnimationFrame(tick);
      };
      st.raf = requestAnimationFrame(tick);
    }
    function place() {
      const k = S.scale || 1;
      const dy = (st.cy - st.y0) / k + ((scroller ? scroller.scrollTop : 0) - st.sc0);
      st.li.style.transform = `translate3d(0,${dy}px,0) scale(1.035)`;
      const centre = st.tops[st.i0] + st.hs[st.i0] / 2 + dy;
      let j = 0;
      st.arr.forEach((n, q) => { if (q !== st.i0 && st.tops[q] + st.hs[q] / 2 < centre) j++; });
      j = Math.max(st.lo, Math.min(st.hi, j));
      st.j = j;
      st.arr.forEach((n, q) => {
        if (q === st.i0) return;
        let t = 0;
        if (st.i0 < j && q > st.i0 && q <= j) t = -st.shift;
        else if (j < st.i0 && q >= j && q < st.i0) t = st.shift;
        n.style.transform = t ? `translate3d(0,${t}px,0)` : '';
      });
    }
    window.addEventListener('pointermove', (e) => {
      if (!st || e.pointerId !== st.pid) return;
      st.cy = e.clientY;
      if (!st.started) {
        if (Math.hypot(e.clientX - st.x0, e.clientY - st.y0) < 7) return;
        st.started = true;
        begin();
      }
      place();
    }, { passive: true });
    function end(e) {
      if (!st || (e && e.pointerId !== st.pid)) return;
      const s = st;
      st = null;
      cancelAnimationFrame(s.raf);
      if (!s.started) return;
      suppress = true;
      setTimeout(() => { suppress = false; }, 120);
      let off = 0;
      if (s.j > s.i0) for (let q = s.i0 + 1; q <= s.j; q++) off += s.hs[q] + s.gap;
      else if (s.j < s.i0) for (let q = s.j; q < s.i0; q++) off -= s.hs[q] + s.gap;
      s.li.classList.remove('dragging');
      s.li.classList.add('settling');
      s.li.style.transition = 'transform .46s cubic-bezier(.2,.9,.25,1.12), box-shadow .46s var(--ease)';
      s.li.style.transform = `translate3d(0,${off}px,0) scale(1)`;
      setTimeout(() => {                                 // the glide is over: the real order replaces the transforms
        s.arr.forEach((n) => { n.style.transition = 'none'; n.style.transform = ''; });
        const rest = s.arr.filter((n) => n !== s.li);
        rest.splice(s.j, 0, s.li);
        rest.forEach((n) => list.appendChild(n));
        store.set('nc-session-order', JSON.stringify(rest.map((n) => n.dataset.id)));
        s.li.classList.remove('settling');
        void list.offsetHeight;
        s.arr.forEach((n) => { n.style.transition = ''; });
        list.classList.remove('is-dragging');
        DRAG.active = false;
      }, 480);
    }
    window.addEventListener('pointerup', end);
    window.addEventListener('pointercancel', end);
  }
  function setTopbarTitle(text, opts) {
    const box = $('.session-name');
    const span = $('#topbar-title');
    span.title = text;
    sizeTitle(box, text);
    if (opts && opts.type && !FRESH_TITLE.test(text)) { box.classList.remove('swap'); typeInto(span, text); return; }   // written out letter by letter
    if (span.textContent === text) return;
    box.classList.add('swap');
    setTimeout(() => {
      clearInterval(span._tt); span.classList.remove('typing');
      span.textContent = text; span._target = text;
      box.classList.remove('swap');
    }, reduced ? 0 : 280);
  }
  function showVersion() {
    const h = $('.brand .title');
    if (!h || !S.version) return;
    let v = $('#app-ver');
    if (!v) {
      v = el('small', 'app-ver'); v.id = 'app-ver'; h.after(v);
      v.tabIndex = 0; v.setAttribute('role', 'button');
      v.addEventListener('click', openWhatsNew);
      v.addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); openWhatsNew(); } });
    }
    const raw = String(S.version);
    v.textContent = /^v/i.test(raw) ? raw : 'v' + raw;
    v.title = 'Что нового в этой версии';
    v.setAttribute('aria-label', 'Что нового');
  }
  function activeSession() { return S.sessions.find((s) => s.id === S.activeId); }
  function patchSession(updated) {
    if (!updated) return;
    const i = S.sessions.findIndex((s) => s.id === updated.id);
    const old = i >= 0 ? S.sessions[i] : null;
    if (LIVE[updated.id] && (updated.count > 0 || (old && updated.title !== old.title))) delete LIVE[updated.id];
    if (i >= 0) S.sessions[i] = updated;
    renderSessions();
    if (updated.id === S.activeId) setTopbarTitle(titleOf(updated), { type: true });
  }

  const readingPositions = new Map();
  function moveSessions(change) {
    if (reduced || document.documentElement.dataset.motion==='calm') return change();
    const before = new Map(Array.from(document.querySelectorAll('#session-list .session'),n=>[n,n.getBoundingClientRect().top]));
    change();
    for (const [row,top] of before) {
      if (!row.isConnected) continue;
      const delta = top-row.getBoundingClientRect().top;
      if (Math.abs(delta)>1) row.animate?.([{translate:'0 '+delta+'px'},{translate:'0 0'}],{duration:270,easing:'cubic-bezier(.2,.8,.25,1)'});
    }
  }
  async function selectSession(id, { force = false } = {}) {
    if (!force && id === S.activeId) return;
    if (S.picker && !force) return;               // the picker is answered or cancelled first
    const scroll=$('#thread-wrap');
    if (S.activeId && !$('#thread').classList.contains('leaving')) {
      const nearEnd=scroll.scrollHeight-scroll.scrollTop-scroll.clientHeight < 60;
      if (nearEnd) readingPositions.delete(S.activeId);
      else readingPositions.set(S.activeId,scroll.scrollTop);
    }
    const lastBar=$('#session-list .active .bar')?.getBoundingClientRect();
    saveDraft();
    kbList.querySelectorAll('.proof-source,.proof-parent').forEach(n => n.classList.remove('proof-source','proof-parent'));
    const token = ++S.switching;
    S.activeId = id;
    S.unread.delete(id);
    closeKbMenu();
    renderSessions();
    const bar=$('#session-list .active .bar');
    if (lastBar && bar && !reduced && document.documentElement.dataset.motion !== 'calm') {
      const dy=lastBar.top-bar.getBoundingClientRect().top;
      if (dy) bar.animate?.([{translate:'0 '+dy+'px'},{translate:'0 0'}],{duration:240,easing:'ease-out'});
    }
    const sess = activeSession();
    if (sess) setTopbarTitle(titleOf(sess));
    loadLibrary();
    const thread = $('#thread');
    const hadGreeting = thread.children.length === 1 && thread.firstElementChild.classList.contains('empty-state');
    thread.classList.remove('entering');
    if (!hadGreeting) thread.classList.add('leaving');            // a greeting is not faded out, it would blink
    const [res] = await Promise.all([call('get_messages', id), sleep(reduced || hadGreeting ? 0 : 250)]);
    if (token !== S.switching) return;
    const msgs = res.ok ? res.data : [];
    const keep = hadGreeting && !msgs.length;                     // empty after empty: the greeting stays exactly as it is
    if (!keep) renderThread(msgs);
    setMarksFromMessages(msgs);
    restoreRunView(id);
    resumeBatch(id);
    thread.classList.remove('leaving');
    if (!keep) {
      thread.classList.add('entering');
      setTimeout(() => token === S.switching && thread.classList.remove('entering'), 900);
    }
    scroll.scrollTop = readingPositions.get(id) ?? scroll.scrollHeight;
    if (readingPositions.has(id)) requestAnimationFrame(()=>{
      if (token===S.switching) scroll.scrollTop=readingPositions.get(id);
    });
    qInput.value = S.drafts[id] || '';
    autosize();
    updateHasText();
    liveTitleSync();
    const note = S.notices[id];
    if (note) { delete S.notices[id]; showError(note); }
    syncDock();
    if (!activeRun()) setTimeout(() => { if (token === S.switching && document.activeElement === document.body) qInput.focus(); }, 200);
  }
  function saveDraft() {
    if (S.activeId && !S.picker) S.drafts[S.activeId] = qInput.value;
  }

  async function newSession() {
    if (S.picker) return;
    const r = await call('create_session', S.activeId);
    if (!r.ok) return showToastError(r.error);
    S.sessions.splice(S.sessions.filter((x) => x.pinned).length, 0, r.data);   // below the pinned ones
    await selectSession(r.data.id, { force: true });
    $('#q').focus();
  }

  function startRename(li) {
    const s = S.sessions.find((x) => x.id === li.dataset.id);
    const input = $('.s-rename input', li);
    input.value = s.title;
    li.classList.add('renaming');
    setTimeout(() => { input.focus(); input.select(); }, 120);
  }
  async function finishRename(li, save) {
    const id = li.dataset.id;
    const input = $('.s-rename input', li);
    if (!li.classList.contains('renaming')) return;
    if (!save) { li.classList.remove('renaming'); return; }
    const title = input.value.trim();
    const box = $('.s-rename', li);
    box.classList.remove('saved'); void box.offsetWidth; box.classList.add('saved');   // checkmark stroke
    const r = await call('rename_session', id, title || 'Новая сессия');
    await sleep(reduced ? 0 : 420);
    li.classList.remove('renaming');
    box.classList.remove('saved');
    if (r.ok) patchSession(r.data);
  }
  async function pinSession(li) {
    const s = S.sessions.find((x) => x.id === li.dataset.id);
    if (!s) return;
    const r = await call('pin_session', s.id, !s.pinned);
    if (!r.ok) return showToastError(r.error);
    S.sessions = r.data;
    moveSessions(renderSessions);
    if (!reduced && document.documentElement.dataset.motion!=='calm')
      li.animate?.([{backgroundColor:'var(--glow)'},{backgroundColor:'transparent'}],{duration:440});
  }
  async function deleteSession(li) {
    const id = li.dataset.id;
    const delTitle = $('.s-title', li)?.title || '';
    if (S.picker && id === S.activeId) await cancelPicker();
    await Promise.race([absorbSession(id), sleep(1500)]);   // its tokens and roubles stay in the statistics; a huge session never freezes the window
    const r = await call('delete_session', id);
    if (!r.ok) return showToastError(r.error);
    const wasActive = id === S.activeId;
    const run = S.runs[id];
    if (run && run.timer) clearTimeout(run.timer);
    delete S.runs[id]; delete S.drafts[id]; delete S.notices[id];
    S.unread.delete(id);
    S.sessions = r.data;
    delete S.tags[id];
    if (wasActive) {
      const next = visibleSessions()[0] || S.sessions[0];
      S.activeId = next ? next.id : S.sessions[0].id;
      renderSessions();
      await selectSession(S.activeId, { force: true });
    } else {
      renderSessions();
    }
    refreshTagsSoon();               // collections and the sidebar chips follow the deletion
    refreshTrash();
    showUndo(id, delTitle);
  }
  let undoTimer = 0, undoId = null;
  function showUndo(id, title) {                         // «session deleted · Undo» for 5 seconds
    undoId = id;
    let bar = $('#undo-bar');
    if (!bar) {
      bar = el('div', 'undo-bar', '<span class="undo-text"></span><button class="btn btn-soft sm undo-btn" type="button">Отменить</button><i class="undo-timer"></i>');
      bar.id = 'undo-bar';
      bar.setAttribute('role', 'status');
      document.body.append(bar);
      $('.undo-btn', bar).addEventListener('click', undoDelete);
    }
    $('.undo-text', bar).textContent = 'Сессия «' + shortenText(title, 44) + '» удалена';
    bar.title = title;
    bar.classList.remove('on');
    void bar.offsetWidth;
    bar.classList.add('on');
    const t = $('.undo-timer', bar);
    t.style.animation = 'none'; void t.offsetWidth; t.style.animation = '';
    clearTimeout(undoTimer);
    undoTimer = setTimeout(hideUndo, 5000);
  }
  function hideUndo() { clearTimeout(undoTimer); undoId = null; const b = $('#undo-bar'); if (b) b.classList.remove('on'); }
  async function undoDelete() { const id = undoId; if (!id) return; hideUndo(); await restoreSession(id); }

  /* ------------------------------------------------------- session trash */
  function setupTrash() {
    const brand = $('.brand');
    if (!brand || $('#session-trash')) return;
    const btn = el('button', 'icon-btn trash-btn', ICONS.trash);
    btn.id = 'session-trash';
    btn.type = 'button';
    btn.title = 'Удалённые сессии (хранятся до закрытия приложения)';
    btn.setAttribute('aria-label', 'Удалённые сессии');
    btn.hidden = true;
    brand.append(btn);
    const menu = el('div', 'trash-menu');
    menu.id = 'trash-menu';
    menu.hidden = true;
    document.body.append(menu);
    btn.addEventListener('click', (e) => { e.stopPropagation(); if (menu.hidden) openTrash(); else closeTrash(); });
    document.addEventListener('click', (e) => {
      if (!menu.hidden && !menu.contains(e.target) && !btn.contains(e.target)) closeTrash();
    });
    window.addEventListener('resize', positionTrash);
    window.addEventListener('scroll', positionTrash, true);
  }
  function closeTrash() {
    const m = $('#trash-menu'), b = $('#session-trash');
    if (b) b.classList.remove('open');
    if (!m || m.hidden) return;
    if (reduced) { m.hidden = true; return; }
    m.classList.add('closing');
    clearTimeout(m._ct);
    m._ct = setTimeout(() => { m.hidden = true; m.classList.remove('closing'); }, 260);
  }
  function openTrash() {
    const menu = $('#trash-menu'), btn = $('#session-trash');
    if (!menu || !btn) return;
    clearTimeout(menu._ct);
    menu.classList.remove('closing');
    btn.classList.add('open');                      // the lid lifts while the list is open
    menu.replaceChildren();
    menu.append(el('p', 'trash-note', 'Восстановить можно, пока приложение не закрыто'));
    (S.trash || []).forEach((t, idx) => {
      const item = el('button', 'trash-item');
      item.type = 'button';
      item.title = 'Восстановить: ' + t.title;
      item.style.setProperty('--i', idx);
      const name = el('span', 'trash-name'); name.textContent = t.title;
      const cnt = el('span', 'trash-count'); cnt.textContent = String(t.count);
      item.append(name, cnt);
      item.addEventListener('click', () => { closeTrash(); restoreSession(t.id); });
      menu.append(item);
    });
    menu.hidden = false;
    positionTrash();
  }
  function positionTrash() {
    const menu = $('#trash-menu'), btn = $('#session-trash');
    if (!menu || menu.hidden || !btn) return;
    const r = btn.getBoundingClientRect();
    menu.style.left = Math.max(8, Math.min(r.left, innerWidth - menu.offsetWidth - 8)) + 'px';
    menu.style.top = (r.bottom + 6) + 'px';
  }
  async function refreshTrash() {
    const r = await call('list_trash');
    if (!r.ok) return;
    const before = (S.trash || []).length;
    S.trash = r.data || [];
    const btn = $('#session-trash');
    if (btn) {
      const was = btn.hidden;
      btn.hidden = S.trash.length === 0;
      if (was && !btn.hidden) { btn.classList.remove('pop'); void btn.offsetWidth; btn.classList.add('pop'); }
      if (S.trash.length > before) {                // a session has just been thrown in: the lid opens and shuts
        setTimeout(() => { btn.classList.remove('catch'); void btn.offsetWidth; btn.classList.add('catch'); }, 420);
      }
    }
    const menu = $('#trash-menu');
    if (menu && !menu.hidden) { if (S.trash.length) openTrash(); else closeTrash(); }
  }
  async function restoreSession(id) {
    const r = await call('restore_session', id);
    if (!r.ok) return showToastError(r.error);
    S.sessions = r.data;
    renderSessions();
    await refreshTagsSoon();          // the restored chat comes back with its tags, then the list is drawn once more
    toast('Сессия восстановлена');
    refreshTrash();
  }

  /* -------------------------------------------------------------- thread */
  function ringSvg() {
    return `<svg class="ring" viewBox="0 0 74 74" fill="none" stroke="currentColor" stroke-width="1.4" aria-hidden="true">
      <circle cx="37" cy="37" r="12"/><circle cx="37" cy="37" r="22"/><circle cx="37" cy="37" r="33"/></svg>`;
  }
  function updateGreeting(box) {
    const p = $('p', box);
    const actions = $('.flow-actions', box) || el('div', 'flow-actions');
    actions.replaceChildren();
    box.append(actions);
    function action(label, run, primary = false) {
      const button = el('button', primary ? 'btn btn-primary' : 'btn btn-soft sm', label);
      button.type = 'button';
      button.onclick = run;
      actions.append(button);
    }
    const folder = S.folders.find(f => f.documents.length);
    const chat = S.mode === 'chat';
    let hint;
    if (!chat && !hasVisibleFiles()) {
      if (folder) {
        hint = 'Для поиска по файлам включите папку «' + folder.name + '».';
        action('Включить папку', () => toggleEye(folder.id), true);
      } else {
        const target = S.folders.find(f => f.visible) || S.folders[0];
        hint = target ? 'Добавьте файл в папку «' + target.name + '».' : 'Сначала создайте папку для файлов.';
        if (target) action('Добавить файл', () => pickFiles(target.id), true);
        else action('Создать папку', startNewFolder, true);
      }
    } else hint = chat ? 'Задайте вопрос без поиска по файлам.' : 'Задайте вопрос или напишите свою догадку — ответ будет строго по файлам в открытых папках.';
    if (!S.settings?.has_key || !S.settings.model_id) {
      if (!actions.childElementCount) hint = 'Для ответа укажите ключ API и модель в настройках.';
      action('Подключить модель', openSettings, !actions.childElementCount);
      action('Где взять ключ?', () => {
        openSettings();
        $('#key-help').open = true; $('#key-help').scrollIntoView({block:'nearest'});
      });
    }
    if (!chat) action('Спросить без файлов', () => { setMode('chat'); $('#q').focus(); });
    if (p.textContent !== hint) p.textContent = hint;
  }
  /* The greeting: a different headline, icon and way of appearing each time. */
  const GI = (inner, cls) => `<svg class="gi ${cls}" viewBox="0 0 74 74" fill="none" stroke="currentColor" stroke-width="1.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${inner}</svg>`;
  const RINGS3 = '<circle cx="37" cy="37" r="12"/><circle class="r2" cx="37" cy="37" r="22"/><circle class="r3" cx="37" cy="37" r="33"/>';
  const GREET_ICONS = {
    rings: () => ringSvg(),
    radar: () => GI(RINGS3 + '<path class="wedge" d="M37 37V4A33 33 0 0 1 65.6 20.5Z" fill="currentColor" stroke="none"/>', 'gi-radar'),
    orbit: () => GI(RINGS3 + '<g class="orbit"><circle cx="37" cy="4" r="4.4"/><path d="M40.2 7.2l3.6 3.6"/></g>', 'gi-orbit'),
    sheets: () => GI('<rect class="s1" x="22" y="14" width="30" height="40" rx="4"/><rect class="s2" x="18" y="19" width="30" height="40" rx="4"/><rect class="s3" x="14" y="24" width="30" height="40" rx="4"/><path class="tick" d="M23 44l5 5 10-11" pathLength="1"/>', 'gi-sheets'),
    scan: () => GI('<path d="M24 12h20l8 8v42H24z"/><path d="M44 12v8h8M31 32h14M31 40h14M31 48h9"/><path class="beam" d="M16 37h42" stroke-width="2.4"/>', 'gi-scan'),
    eye: () => GI('<path class="lid" d="M6 37C6 37 18 17 37 17s31 20 31 20-12 20-31 20S6 37 6 37Z"/><g class="iris"><circle cx="37" cy="37" r="9"/><circle cx="37" cy="37" r="3" fill="currentColor" stroke="none"/></g>', 'gi-eye'),
  };
  const GREET_TITLES = [
    'Что проверим сегодня?', 'С чего начнём проверку?', 'Какую догадку проверим?', 'Что ищем в ваших файлах?',
    'Готов сверять с документами', 'Что хотите уточнить по файлам?', 'Задайте вопрос, ответ найдётся в документах',
  ];
  const GREET_FX = ['rise', 'blur', 'letters', 'zoom'];   // how the text appears; sliding from the side is gone
  const timedTitle = () => {
    const h = new Date().getHours();
    return h < 5 ? 'Не спится? Проверим что-нибудь' : h < 12 ? 'Доброе утро! Что проверим?' : h < 18 ? 'Добрый день! Что проверим?' : h < 23 ? 'Добрый вечер! Что проверим?' : 'Поздний час, а мысли бодры. Что проверим?';
  };
  function rollGreeting(force) {                         // one icon and headline per day; «another» rolls again
    const day = dayKey();
    let saved = null;
    try { saved = JSON.parse(store.get('nc-greet', 'null')); } catch (e) { saved = null; }
    if (!force && saved && saved.day === day && GREET_ICONS[saved.icon]) return saved;
    const icons = Object.keys(GREET_ICONS).filter((k) => !saved || k !== saved.icon);
    const slots = GREET_TITLES.map((_, i) => i).concat([-1, -1]).filter((i) => !saved || i !== saved.t);   // -1 is the greeting by the time of day
    const g = { day, icon: icons[Math.floor(Math.random() * icons.length)], t: slots[Math.floor(Math.random() * slots.length)] };
    store.set('nc-greet', JSON.stringify(g));
    return g;
  }
  function pickGreeting(force) {
    const g = rollGreeting(force);
    return { icon: GREET_ICONS[g.icon](), title: g.t === -1 ? timedTitle() : GREET_TITLES[g.t],
      fx: GREET_FX[Math.floor(Math.random() * GREET_FX.length)] };
  }
  function emptyState(force) {
    const g = pickGreeting(force);
    const box = el('div', 'empty-state');
    box.innerHTML = `${g.icon}<h3></h3><p></p>`;
    $('h3', box).textContent = g.title;
    updateGreeting(box);
    revealWords($('h3', box), { effect: g.fx, delay: 260, keep: true });
    revealWords($('p', box), { effect: 'blur', delay: 900, step: 16, keep: true });
    const more = el('button', 'greet-shuffle', ICONS.swap);
    more.type = 'button';
    more.title = 'Другое приветствие';
    more.setAttribute('aria-label', 'Другое приветствие');
    more.addEventListener('click', () => {
      box.classList.add('shuffling');
      setTimeout(() => box.replaceWith(emptyState(true)), reduced ? 0 : 300);
    });
    box.append(more);
    return box;
  }
  function questionEl(text) {
    const n = el('div', 'msg q');
    n.textContent = text;
    return n;
  }
  function checkIcon() {
    return '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" aria-hidden="true"><path d="M5 12.5l4.5 4.5L19 7.5"/></svg>';
  }
  function crossIcon() {
    return '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg>';
  }
  /* ------------------------------------------- formatted answers (v1.3) */
  /* The model may use: **bold** *italic* {green:..} {red:..} {orange:..} {blue:..} {gray:..}, "- " and "1. " lists,
     "## " headings and | tables |. Everything is built from elements, never from raw HTML. */
  const RT_COLORS = 'green|red|orange|blue|gray';
  const RT_SRC = '\\{(' + RT_COLORS + '):([^{}]*)\\}|\\*\\*(.+?)\\*\\*|\\*([^*\\s][^*\\n]*?)\\*|`([^`\\n]+)`';
  /* The prompt asks for {red:text}, but the model sometimes answers in the BBCode-like {red}text{/red}.
     Convert that form and drop any stray colour token, so text is coloured and never shows raw braces. */
  const RT_PAIR = new RegExp('\\{(' + RT_COLORS + ')\\}([\\s\\S]*?)\\{\\/\\1\\}', 'g');
  const RT_STRAY = new RegExp('\\{\\/?(?:' + RT_COLORS + ')\\}', 'g');
  function normalizeColorTags(text) {
    return String(text == null ? '' : text)
      .replace(RT_PAIR, (all, color, inner) => '{' + color + ':' + inner.replace(RT_STRAY, '') + '}')
      .replace(RT_STRAY, '');
  }
  function richInline(parent, text) {
    text = normalizeColorTags(text);
    const re = new RegExp(RT_SRC, 'g');         // a fresh one: the function calls itself for nested marks
    let pos = 0;
    let m;
    while ((m = re.exec(text))) {
      if (m.index > pos) parent.append(document.createTextNode(text.slice(pos, m.index)));
      if (m[1]) {
        const span = el('span', 'rt-c rt-' + m[1]);
        richInline(span, m[2]);
        parent.append(span);
      } else if (m[3] !== undefined) {
        const b = document.createElement('strong');
        richInline(b, m[3]);
        parent.append(b);
      } else if (m[4] !== undefined) {
        const i = document.createElement('em');
        i.textContent = m[4];
        parent.append(i);
      } else {
        const c = document.createElement('code');
        c.textContent = m[5];
        parent.append(c);
      }
      pos = re.lastIndex;
    }
    if (pos < text.length) parent.append(document.createTextNode(text.slice(pos)));
  }
  const RT_SEP = /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/;
  const RT_ROW = /^\s*\|.*\|\s*$/;
  function richTable(rows) {
    const cells = (r) => r.trim().replace(/^\||\|$/g, '').split('|').map((c) => c.trim());
    const wrap = el('div', 'rt-table');
    const table = document.createElement('table');
    const header = rows.length > 1 && RT_SEP.test(rows[1]);
    rows.forEach((r, idx) => {
      if (RT_SEP.test(r) && r.includes('-')) return;
      const tr = document.createElement('tr');
      cells(r).forEach((c) => {
        const cell = document.createElement(header && idx === 0 ? 'th' : 'td');
        richInline(cell, c);
        tr.append(cell);
      });
      table.append(tr);
    });
    wrap.append(table);
    return wrap;
  }
  function richBlocks(host, text) {
    const lines = String(text || '').replace(/\r\n/g, '\n').split('\n');
    const bullet = /^\s*[-•]\s+/;
    const number = /^\s*\d+[.)]\s+/;
    let para = null;
    let i = 0;
    while (i < lines.length) {
      const line = lines[i];
      if (!line.trim()) { para = null; i++; continue; }
      const h = line.match(/^\s*#{1,3}\s+(.*)$/);
      if (h) { para = null; const e = el('h4', 'rt-h'); richInline(e, h[1]); host.append(e); i++; continue; }
      if (RT_ROW.test(line)) {
        para = null;
        const rows = [];
        while (i < lines.length && RT_ROW.test(lines[i])) { rows.push(lines[i]); i++; }
        host.append(richTable(rows));
        continue;
      }
      if (bullet.test(line) || number.test(line)) {
        para = null;
        const re = bullet.test(line) ? bullet : number;
        const list = el(re === bullet ? 'ul' : 'ol', 'rt-list');
        while (i < lines.length && re.test(lines[i])) {
          const li = el('li');
          richInline(li, lines[i].replace(re, ''));
          list.append(li);
          i++;
        }
        host.append(list);
        continue;
      }
      if (!para) { para = el('p'); host.append(para); } else para.append(document.createElement('br'));
      richInline(para, line.trim());
      i++;
    }
  }
  /* the same words without the marks: for copying, bookmarks and the like */
  function stripMarkup(text) {
    let t = normalizeColorTags(text).replace(/\r\n/g, '\n').split('\n').map((line) => {
      if (RT_SEP.test(line) && line.includes('-')) return null;
      const st = line.trim();
      if (st.length > 1 && st.startsWith('|') && st.endsWith('|')) return st.slice(1, -1).split('|').map((c) => c.trim()).join(' | ');
      return line.replace(/^\s*#{1,3}\s+/, '').replace(/^\s*[-•]\s+/, '• ');
    }).filter((l) => l !== null).join('\n');
    for (let k = 0; k < 3; k++) {
      const n = t.replace(/\{(?:green|red|orange|blue|gray):([^{}]*)\}/g, '$1').replace(/\*\*(.+?)\*\*/g, '$1');
      if (n === t) break;
      t = n;
    }
    return t.replace(/\*([^*\s][^*\n]*?)\*/g, '$1').replace(RT_STRAY, '').trim();
  }

  /* ------------------------------------------------ reading aloud (v1.5)
     «Слушать» under an answer. With a voice model chosen in Settings the service reads it (neural voice, piece by
     piece: the next piece is made while the current one plays); without one the system voice reads it, for free.
     A paid reading is confirmed first: the window shows the characters and the price (pieces already on disk are
     free) and the daily limit. One reading at a time. The speed is applied here, in the player, so a recording is
     reused at any speed. What was really paid is shown after the reading and counted in the statistics. */
  const TTS_RATES = [1, 1.25, 1.5, 1.75, 2, 0.85];
  const tts = { ctl: null, pop: null };
  const ttsRate = () => { const r = parseFloat(store.get('nc-tts-rate', '1')); return TTS_RATES.includes(r) ? r : 1; };
  const ttsRateText = (r) => (r === 1 ? '1' : String(r).replace('.', ',')) + '×';
  const ttsReady = () => !!(S.settings && S.settings.tts_ready && S.settings.tts_model);
  const fmtSigns = (n) => fmtNum(n) + '\u00A0' + plural(n, ['знак', 'знака', 'знаков']);
  const fmtMins = (m) => (m < 0.1 ? 'меньше 0,1 мин' : String(m).replace('.', ',') + ' мин');
  function syncTtsFlag() { document.documentElement.dataset.tts = ttsReady() ? '1' : '0'; }
  function speechClean(t) {
    return String(t || '').replace(/Стр\./g, 'Страница').replace(/•|`/g, '').replace(/\s\|\s/g, ', ')
      .replace(/[ \t]+/g, ' ').replace(/\n{2,}/g, '\n').trim();
  }
  /* What is read: the verdict, the short explanation and (if switched on) the quote with its place. */
  function speechText(m) {
    if (!m || m.kind === 'batch') return '';
    const quotes = !S.settings || S.settings.tts_read_quote !== false;
    const out = [];
    if (m.kind === 'explain' || m.kind === 'chat') {
      out.push(stripMarkup(m.text || ''));
      if (quotes) (m.citations || []).forEach((c) => out.push('Цитата. ' + c.quote + (c.source_location ? '. ' + c.source_location + '.' : '')));
    } else {
      out.push(m.verdict === 'yes' ? 'Да. Подтверждается документом.' : m.verdict === 'no' ? 'Нет. В загруженном документе этого нет.' : '');
      if (m.explanation) out.push(stripMarkup(m.explanation));
      if (quotes && m.quote) out.push('Цитата. ' + m.quote + (m.source_location ? '. ' + m.source_location + '.' : ''));
    }
    return speechClean(out.filter(Boolean).join('\n'));
  }
  function ttsBlobUrl(d) {
    const bin = atob(d.audio), bytes = new Uint8Array(bin.length);
    for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
    return URL.createObjectURL(new Blob([bytes], { type: d.mime || 'audio/mpeg' }));
  }
  function ttsStop(silent) {
    const c = tts.ctl;
    if (!c) return;
    tts.ctl = null;
    c.dead = true;
    voiceClose(c);
    c.set('idle');
    if (c.paid > 0 && c.spent) { c.spent(c.paid, c.chars); c.paid = 0; }
    if (!silent && c.started) announce('Озвучка остановлена');
  }
  function ttsFail(c, text) {
    if (tts.ctl === c) ttsStop(true);
    toast(text || 'Не удалось озвучить.');
  }
  function ttsPauseToggle(c) {
    if (c.state === 'playing') {
      c.paused = true;
      if (c.audio) c.audio.pause(); else if ('speechSynthesis' in window) window.speechSynthesis.pause();
      c.set('paused');
    } else if (c.state === 'paused') {
      c.paused = false;
      if (c.pending != null) {
        const pos = c.pending; c.pending = null;
        voicePlay(c, pos); return;
      }
      if (c.audio) c.audio.play().catch(() => {}); else if ('speechSynthesis' in window) window.speechSynthesis.resume();
      c.set('playing');
    }
  }

  function ttsFetch(c, i) {                                       // a promise of the sound of piece i (asked once)
    if (!c.pre[i]) {
      c.pre[i] = call('tts_chunk', c.chunks[i]).then((r) => {
        if (!r.ok) throw new Error(r.error);
        c.paid += r.data.cost || 0;                               // paid when made, even if the person stops before it is heard
        c.chars += r.data.cached ? 0 : (r.data.chars || 0);
        if (c.dead) {
          if (c.paid && c.spent) { c.spent(c.paid, c.chars); c.paid = 0; c.chars = 0; }
          return null;
        }
        const url = ttsBlobUrl(r.data);
        c.urls.add(url);
        return url;
      });
      c.pre[i].catch(() => {});                                   // an unused failure must not reach the console
    }
    return c.pre[i];
  }
  function ttsSmallPieces(chunks) {                               // the system voice stops on long phrases: sentences only
    const out = [];
    chunks.forEach((t) => (t.match(/[^.!?…\n]+[.!?…]*/g) || [t]).forEach((s) => { s = s.trim(); if (s) out.push(s); }));
    return out;
  }
  function ttsRuVoice() {                                         // the list of voices may fill in a moment after start
    const pick = () => window.speechSynthesis.getVoices().find((v) => /^ru/i.test(v.lang));
    return new Promise((resolve) => {
      const v = pick();
      if (v || !('speechSynthesis' in window)) return resolve(v || null);
      const done = () => { window.speechSynthesis.onvoiceschanged = null; resolve(pick() || null); };
      window.speechSynthesis.onvoiceschanged = done;
      setTimeout(done, 1200);
    });
  }
  /* est: the answer of tts_estimate (its pieces and whether the voice is the service's). */
  function ttsStart(est, set, owner, spent) {
    ttsStop(true);
    const c = { dead: false, started: false, state: 'loading', paused: false, chunks: est.chunks.slice(), i: 0, pre: {}, audio: null, url: null,
      owner, paid: 0, chars: 0, spent, set(state, frac) { this.state = state; set(state, frac); voicePaint(this); } };
    tts.ctl = c;
    c.set('loading');
    voiceOpen(c, !!est.cloud);
  }

  /* ---- the confirmation window: what will be paid, before it is paid ---- */
  function ttsPopClose(result) {
    const p = tts.pop;
    if (!p) return;
    tts.pop = null;
    p.node.classList.add('closing');
    document.removeEventListener('keydown', p.onKey, true);
    document.removeEventListener('pointerdown', p.onDown, true);
    window.removeEventListener('resize', p.onAway);
    document.removeEventListener('scroll', p.onScroll, true);
    setTimeout(() => p.node.remove(), reduced ? 0 : 260);
    p.resolve(result);
  }
  function ttsPopPlace(node, anchor) {
    const r = anchor.getBoundingClientRect(), w = node.offsetWidth, h = node.offsetHeight;
    const left = Math.max(12, Math.min(r.left, window.innerWidth - w - 12));
    const below = window.innerHeight - r.bottom - 14, up = below < h + 6 && r.top > below;
    node.style.left = left + 'px';
    node.style.top = Math.max(12, up ? r.top - h - 10 : r.bottom + 10) + 'px';
    node.classList.toggle('up', up);
    node.style.setProperty('--ox', Math.max(18, Math.min(w - 18, r.left + r.width / 2 - left)) + 'px');
  }
  /* Resolves to {action: 'play' | 'download', est} or null (cancelled). */
  function ttsPop(est, anchor, primary) {
    ttsPopClose(null);
    return new Promise((resolve) => {
      const node = el('div', 'tts-pop');
      node.setAttribute('role', 'dialog');
      node.setAttribute('aria-label', 'Подтверждение озвучки');
      node.innerHTML = `
        <div class="tp-head"><span class="tp-coin">${ICONS.coin}</span><b>Озвучить ответ?</b></div>
        <div class="tp-meta"><span class="tp-chars"></span><i></i><span class="tp-mins"></span></div>
        <div class="tp-cost"><small>Примерная стоимость</small><b class="tp-rub">—</b></div>
        <div class="tp-notes"></div>
        <div class="tp-limit" hidden><div class="tp-bar"><i></i></div><span></span></div>
        <div class="tp-actions"></div>`;
      $('.tp-chars', node).textContent = fmtSigns(est.chars);
      $('.tp-mins', node).textContent = '≈ ' + fmtMins(est.minutes);
      const notes = $('.tp-notes', node);
      const note = (text, cls) => { const p = el('p', 'tp-note' + (cls ? ' ' + cls : '')); p.textContent = text; notes.append(p); };
      if (est.has_price) countUp($('.tp-rub', node), est.cost, (x) => fmtRub(x, true));
      else note('Цена озвучки не указана, поэтому стоимость не посчитать. Укажите её в настройках, раздел «Озвучка».', 'warn');
      if (est.cached_chars > 0) note(`Уже на диске: ${fmtSigns(est.cached_chars)}. За них платить второй раз не нужно.`, 'ok');
      if (est.model) note(est.model + (est.voice ? ' · голос ' + est.voice : ''), 'dim');
      if (est.limit > 0) {
        const lim = $('.tp-limit', node);
        lim.hidden = false;
        const use = est.today + est.cost;
        lim.style.setProperty('--w', Math.min(100, (use / est.limit) * 100) + '%');
        lim.classList.toggle('over', est.over_limit);
        $('span', lim).textContent = est.over_limit
          ? `Не хватает дневного лимита: ${fmtRub(est.today)} из ${fmtRub(est.limit)} уже потрачено. Лимит меняется в настройках.`
          : `Сегодня ${fmtRub(est.today)} из ${fmtRub(est.limit)}, после этого будет ${fmtRub(use)}.`;
      }
      const actions = $('.tp-actions', node);
      const mk = (act, label, icon, cls) => {
        const b = el('button', 'btn sm ' + cls, `${ICONS[icon]}<span></span>`);
        b.type = 'button';
        $('span', b).textContent = label;
        b.disabled = est.over_limit;
        b.addEventListener('click', () => ttsPopClose({ action: act, est }));
        return b;
      };
      const play = mk('play', 'Озвучить', 'play', primary === 'download' ? 'btn-soft' : 'btn-primary');
      const buttons = [play];
      if (ttsReady()) buttons.push(mk('download', 'Скачать MP3', 'download', primary === 'download' ? 'btn-primary' : 'btn-soft'));
      const cancel = el('button', 'kb-link tp-cancel', 'Отмена');
      cancel.type = 'button';
      cancel.addEventListener('click', () => ttsPopClose(null));
      actions.append(...(primary === 'download' ? buttons.reverse() : buttons), cancel);
      const onKey = (e) => {
        if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); ttsPopClose(null); }
        else if (e.key === 'Tab') {                                 // the focus stays inside the window
          const f = [...node.querySelectorAll('button:not(:disabled)')];
          if (!f.length) return;
          const first = f[0], last = f[f.length - 1];
          if (e.shiftKey && document.activeElement === first) { e.preventDefault(); last.focus(); }
          else if (!e.shiftKey && document.activeElement === last) { e.preventDefault(); first.focus(); }
        }
      };
      const onDown = (e) => { if (!node.contains(e.target) && !anchor.contains(e.target)) ttsPopClose(null); };
      const onAway = () => ttsPopClose(null);
      const onScroll = (e) => { if (!node.contains(e.target)) ttsPopClose(null); };
      tts.pop = { node, anchor, resolve, onKey, onDown, onAway, onScroll };
      document.body.append(node);
      ttsPopPlace(node, anchor);
      document.addEventListener('keydown', onKey, true);
      document.addEventListener('pointerdown', onDown, true);
      window.addEventListener('resize', onAway);
      document.addEventListener('scroll', onScroll, true);
      requestAnimationFrame(() => { const first = node.querySelector('.tp-actions .btn:not(:disabled)') || node.querySelector('.tp-cancel'); if (first) first.focus({ preventScroll: true }); });
    });
  }
  /* The gate before a reading: asks the price; opens the window only when money is really at stake.
     Resolves to {action, est} or null. */
  async function ttsGate(text, anchor, primary) {
    const r = await call('tts_estimate', text);
    if (!r.ok) { toast(r.error); return null; }
    const est = r.data;
    if (!est.chars) { toast('В этом ответе нечего озвучивать.'); return null; }
    if (!est.cloud) {
      if (primary === 'download') { toast('Чтобы скачать звук, выберите модель озвучки в настройках.'); return null; }
      return { action: 'play', est };                              // the system voice is free
    }
    if (!est.over_limit && (est.billable_chars === 0 || !est.confirm)) return { action: primary, est };
    return ttsPop(est, anchor, primary);
  }

  /* ---- the buttons: «Слушать» (becomes «Пауза» / «Продолжить»), «Скачать», the speed and «Стоп» ---- */
  function listenEl(getText, node, fileName) {
    const wrap = el('span', 'a-listen');
    wrap.dataset.state = 'idle';
    const main = el('button', 'a-tool a-listen-main', `<span class="ico">${ICONS.speaker}${ICONS.pause}${ICONS.play}</span><span class="al">Слушать</span>`);
    main.type = 'button';
    const dl = el('button', 'a-tool a-dl', `${ICONS.download}<span>Скачать</span>`);
    dl.type = 'button';
    dl.title = 'Сохранить озвучку в файл MP3';
    const rate = el('button', 'a-tool a-rate', ttsRateText(ttsRate()));
    rate.type = 'button';
    rate.title = 'Скорость чтения';
    const stop = el('button', 'a-tool a-stop', ICONS.stop);
    stop.type = 'button';
    stop.title = 'Остановить';
    stop.setAttribute('aria-label', 'Остановить чтение');
    const labels = { idle: ['Слушать', 'Прочитать ответ вслух'], loading: ['Готовлю…', 'Отменить'],
      playing: ['Пауза', 'Поставить на паузу'], paused: ['Продолжить', 'Продолжить чтение'] };
    const set = (state, frac) => {
      wrap.dataset.state = state;
      const [label, title] = labels[state] || labels.idle;
      $('.al', main).textContent = label;
      main.title = title;
      main.setAttribute('aria-label', title);
      node.classList.toggle('speaking', state !== 'idle');
      if (state === 'idle') node.style.removeProperty('--listen');
      else if (typeof frac === 'number') node.style.setProperty('--listen', Math.round(Math.min(1, Math.max(0, frac)) * 100) + '%');
      rate.textContent = ttsRateText(ttsRate());
    };
    const spent = (rub, chars) => {                                  // what was really paid, floating up next to the buttons
      const chip = el('span', 'a-spent', `${ICONS.coin}<b></b>`);
      $('b', chip).textContent = '−' + fmtRub(rub);
      chip.title = 'Списано за озвучку: ' + fmtSigns(chars || 0);
      wrap.append(chip);
      setTimeout(() => { chip.classList.add('out'); setTimeout(() => chip.remove(), 600); }, 7000);
    };
    const toggle = async () => {
      const c = tts.ctl;
      if (c && c.owner === wrap) { if (c.state === 'loading') ttsStop(); else ttsPauseToggle(c); return; }
      const text = getText();
      if (!text) return toast('В этом ответе нечего озвучивать.');
      main.disabled = true;
      const go = await ttsGate(text, main, 'play');
      main.disabled = false;
      if (!go) { main.focus({ preventScroll: true }); return; }
      if (go.action === 'download') return download(go.est);
      ttsStart(go.est, set, wrap, spent);
    };
    async function download(known) {
      const text = getText();
      if (!text) return toast('В этом ответе нечего озвучивать.');
      let est = known;
      if (!est) {
        dl.disabled = true;
        const go = await ttsGate(text, dl, 'download');
        dl.disabled = false;
        if (!go) { dl.focus({ preventScroll: true }); return; }
        if (go.action === 'play') return ttsStart(go.est, set, wrap, spent);
        est = go.est;
      }
      dl.disabled = true;
      dl.classList.add('busy');
      const r = await call('tts_download', text, fileName || '');
      dl.disabled = false;
      dl.classList.remove('busy');
      if (!r.ok) return toast(r.error);
      if (r.data.cancelled) return;
      if (r.data.cost > 0) spent(r.data.cost, r.data.chars);
      toast('Сохранено: ' + r.data.path + (r.data.cost > 0 ? ' · ' + fmtRub(r.data.cost) : ''));
    }
    main.addEventListener('click', toggle);
    dl.addEventListener('click', () => download(null));
    stop.addEventListener('click', () => ttsStop());
    rate.addEventListener('click', () => {
      const next = TTS_RATES[(TTS_RATES.indexOf(ttsRate()) + 1) % TTS_RATES.length];
      store.set('nc-tts-rate', String(next));
      rate.textContent = ttsRateText(next);
      const c = tts.ctl;
      if (c && c.audio) c.audio.playbackRate = next;
      if (c && !c.cloud && c.state !== 'loading') voiceSeek(c, c.position / Math.max(1,c.text.length));
      if (c) voicePaint(c);
    });
    wrap.append(main, dl, rate, stop);
    node._listen = toggle;
    return wrap;
  }
  function listenLastAnswer() {
    if (tts.ctl) return ttsStop();
    const nodes = [...document.querySelectorAll('#thread .msg.a')].filter((n) => typeof n._listen === 'function');
    const last = nodes[nodes.length - 1];
    if (!last) return toast('Пока нечего озвучивать.');
    last._listen();
  }
  window.addEventListener('pagehide', () => ttsStop(true));

  /* ----------------------------------------------- answer tools (v1.1) */
  const VERDICT_WORD = { yes: 'Да', no: 'Нет', unclear: 'Нужно уточнить', error: 'Ошибка', skipped: 'Не проверено', pending: '' };
  function answerText(m, qText) {
    const out = [];
    if (m.kind === 'batch') {
      out.push('Проверка списка' + (m.document ? ` (${m.document})` : ''));
      (m.items || []).forEach((it) => {
        let line = `${it.n}. ${it.claim} — ${VERDICT_WORD[it.verdict] || ''}`;
        if (it.quote) line += `\n   «${it.quote}»` + (it.source_location ? ` (${it.source_location})` : '');
        out.push(line);
      });
      return out.join('\n');
    }
    if (qText) out.push('Вопрос: ' + qText);
    if (m.kind === 'explain') {
      out.push(stripMarkup(m.text));
      (m.citations || []).forEach((c) => out.push(`«${c.quote}»` + (c.source_location ? ` (${c.source_location})` : '')));
    } else {
      out.push('Ответ: ' + (VERDICT_WORD[m.verdict] || ''));
      if (m.explanation) out.push(stripMarkup(m.explanation));
      if (m.quote) out.push(`Цитата: «${m.quote}»` + (m.source_location ? ` (${m.source_location})` : ''));
    }
    if (m.note) out.push('Заметка: ' + m.note);
    return out.join('\n');
  }

  function firstQuote(m) {
    if (m.kind === 'batch') { const it = (m.items || []).find((i) => i.verdict === 'yes' && i.quote); return it ? it.quote : null; }
    if (m.kind === 'explain') { const c = (m.citations || []).find((x) => x.quote); return c ? c.quote : null; }
    return m.verdict === 'yes' && m.quote ? m.quote : null;
  }
  function docIdFor(m) {
    if (m && m.document_id && S.documents.some((d) => d.id === m.document_id)) return m.document_id;
    if (m && m.document) { const d = S.documents.find((x) => x.name === m.document); if (d) return d.id; }
    return null;
  }
  function openInDocBtn(cls, m, quote, label = 'В документе') {
    const b = el('button', cls, label);
    b.type = 'button';
    b.title = 'Открыть документ на этом месте';
    sourcePreview(b, () => docIdFor(m), quote);
    b.addEventListener('click', (e) => { e.stopPropagation(); openViewer(docIdFor(m), quote); });
    return b;
  }
  function toolBtn(icon, label, title) {
    const b = el('button', 'a-tool', `${ICONS[icon] || ''}<span></span>`);
    b.type = 'button';
    $('span', b).textContent = label;
    if (title) b.title = title;
    return b;
  }
  /* Copy / bookmark / note / document / export row under an answer. */
  function toolsEl(m, qText, node) {
    if (!m || !m.id) return null;
    const wrap = el('div', 'a-extra');
    const row = el('div', 'a-tools');
    const text = () => answerText(m, qText);
    node._copy = text;
    if (m.kind !== 'batch') row.append(listenEl(() => speechText(m), node, String(qText || '').replace(/\s+/g, ' ').trim().slice(0, 50)));

    const copy = toolBtn('copy', 'Копировать', 'Скопировать ответ вместе с цитатой и местом');
    copy.classList.add('answer-copy');
    copy.setAttribute('aria-live', 'polite');
    let resetCopy, copying = false;
    function copyState(label, ok = false) {
      copy.classList.toggle('done', ok);
      copy.innerHTML = (ok ? ICONS.check : ICONS.copy) + '<span></span>';
      $('span', copy).textContent = label;
    }
    copy.addEventListener('click', async () => {
      if (copying) return;
      copying = true;
      clearTimeout(resetCopy);
      copyState('Копировать');
      const ok = await copyText(text());
      copying = false;
      copyState(ok ? 'Скопировано' : 'Не удалось', ok);
      resetCopy = setTimeout(() => copyState('Копировать'), 1800);
    });
    row.append(copy);

    const mark = toolBtn('star', 'В закладки', 'Добавить в закладки');
    mark.classList.add('answer-star');
    const showMark = () => {
      mark.setAttribute('aria-pressed', String(!!m.bookmarked));
      mark.title = m.bookmarked ? 'Убрать из закладок' : 'Добавить в закладки';
      mark.classList.toggle('on', !!m.bookmarked);
      $('span', mark).textContent = m.bookmarked ? 'В закладках' : 'В закладки';
    };
    showMark();
    mark.addEventListener('click', async () => {
      const r = await call('set_mark', m.id, !m.bookmarked, null);
      if (!r.ok) return toast(r.error);
      m.bookmarked = r.data.bookmarked;
      showMark();
      toast(m.bookmarked ? 'Добавлено в закладки' : 'Убрано из закладок');
    });
    row.append(mark);

    const noteBtn = toolBtn('note', 'Заметка', 'Своя заметка к ответу');
    const box = el('div', 'note-box', '<div><div class="field"><textarea rows="2" maxlength="2000" placeholder="Ваша заметка к этому ответу" aria-label="Заметка"></textarea></div><p class="hint">Сохраняется автоматически.</p></div>');
    const area = $('textarea', box);
    area.value = m.note || '';
    const showNote = () => { noteBtn.classList.toggle('on', !!(m.note && m.note.trim())); };
    showNote();
    if (m.note) box.classList.add('open');
    noteBtn.addEventListener('click', () => {
      box.classList.toggle('open');
      if (box.classList.contains('open')) setTimeout(() => area.focus(), 250);
    });
    let saveTimer = null;
    const saveNote = async () => {
      clearTimeout(saveTimer);
      PENDING_NOTES.delete(saveNote);
      const r = await call('set_mark', m.id, null, area.value);
      if (r.ok) { m.note = r.data.note; showNote(); } else toast(r.error);
    };
    area.addEventListener('input', () => { clearTimeout(saveTimer); PENDING_NOTES.add(saveNote); saveTimer = setTimeout(saveNote, 700); });
    area.addEventListener('blur', saveNote);
    row.append(noteBtn);
    const quote = firstQuote(m);

    (m.kind === 'batch' ? ['pdf'] : ['docx', 'pdf']).forEach((fmt) => {
      const b = toolBtn('download', fmt === 'docx' ? 'Word' : 'PDF', 'Сохранить этот ответ в ' + (fmt === 'docx' ? 'Word' : 'PDF'));
      b.addEventListener('click', async () => {
        const r = await call('export_session', S.activeId, fmt, m.id);
        if (!r.ok) return toast(r.error);
        if (!r.data.cancelled) toast('Сохранено: ' + r.data.path);
      });
      if (m.kind === 'batch') $('.b-saved', node).before(b);
      else row.append(b);
    });
    wrap.append(row, box);
    quickAnswers(wrap, m, qText, quote);
    return wrap;
  }

  const fmtNum = (n) => String(n).replace(/\B(?=(\d{3})+(?!\d))/g, '\u00A0');
  /* ---------------------------------------------------- spend: tokens and roubles */
  const priceNum = (k) => parseFloat(String(store.get(k, '')).replace(',', '.')) || 0;
  const price = () => ({ inn: priceNum('nc-price-in'), out: priceNum('nc-price-out') });
  function splitUsage(u) {
    if (!u) return null;
    const pick = (...k) => { for (const x of k) if (typeof u[x] === 'number') return u[x]; return null; };
    const total = pick('total', 'total_tokens') || 0;
    let inn = pick('prompt', 'input', 'prompt_tokens', 'input_tokens');
    let out = pick('completion', 'output', 'completion_tokens', 'output_tokens');
    if (inn === null && out !== null) inn = Math.max(0, total - out);
    if (out === null && inn !== null) out = Math.max(0, total - inn);
    return { total: total || (inn || 0) + (out || 0), inn, out };
  }
  const fmtRub = (v, approx) => (approx ? '≈\u00A0' : '') +
    (v > 0 && v < 0.01 ? '<\u00A00,01' : v.toLocaleString('ru-RU', { minimumFractionDigits: 2, maximumFractionDigits: 2 })) + '\u00A0₽';
  const rubOf = (inn, out, unsplit, p) => (inn * p.inn + out * p.out + unsplit * (p.inn + p.out) / 2) / 1e6;
  function costOf(u) {
    const s = splitUsage(u), p = price();
    if (!s || !s.total) return null;
    const cost = exactCost(u);
    if (cost != null) return { rub: cost, approx: false };     // the service's own price beats a guess
    if (!p.inn && !p.out) return null;
    return s.inn === null ? { rub: rubOf(0, 0, s.total, p), approx: true } : { rub: rubOf(s.inn, s.out, 0, p), approx: false };
  }
  /* Spend by day. It is kept on this computer apart from the sessions, so deleting a session loses nothing:
     answers are absorbed into the ledger as they arrive, at start-up for the old sessions, and before a session is deleted. */
  const LEDGER = 'nc-spend-ledger', IDS = 'nc-spend-ids', SEEN = 'nc-spend-seen';
  const dayKey = (d = new Date()) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
  const mergeDay = (a, b) => { a.inn += b.inn; a.out += b.out; a.unsplit += b.unsplit; a.total += b.total; a.rub = (a.rub || 0) + (b.rub || 0); };
  function ledger() { try { return JSON.parse(store.get(LEDGER, '{}')) || {}; } catch (e) { return {}; } }
  function ledgerPut(L, sp, key, cost) {
    const d = L[key] || (L[key] = { inn: 0, out: 0, unsplit: 0, total: 0, rub: 0 });
    const p = price();
    d.total += sp.total;
    if (sp.inn === null) { d.unsplit += sp.total; d.rub = (d.rub || 0) + (cost != null ? cost : rubOf(0, 0, sp.total, p)); }
    else { d.inn += sp.inn; d.out += sp.out; d.rub = (d.rub || 0) + (cost != null ? cost : rubOf(sp.inn, sp.out, 0, p)); }
  }
  function ledgerSave(L) {
    const cut = dayKey(new Date(Date.now() - 400 * 864e5));       // very old days are folded into «earlier»
    Object.keys(L).forEach((k) => {
      if (k !== 'earlier' && k < cut) { mergeDay(L.earlier || (L.earlier = { inn: 0, out: 0, unsplit: 0, total: 0 }), L[k]); delete L[k]; }
    });
    store.set(LEDGER, JSON.stringify(L));
  }
  function idsGet() { try { return new Set(JSON.parse(store.get(IDS, '[]'))); } catch (e) { return new Set(); } }
  function idsSave(set) { store.set(IDS, JSON.stringify([...set].slice(-8000))); }
  function absorbMessages(sid, messages) {                        // every answer is counted once, by its id
    const ids = idsGet(), L = ledger();
    let n = 0;
    (messages || []).forEach((m) => {
      if (!m || m.role === 'user' || !m.usage || m.id == null) return;
      const key = sid + ':' + m.id;
      if (ids.has(key)) return;
      ids.add(key); n++;
      const sp = splitUsage(m.usage);
      if (!sp || !sp.total) return;
      const raw = m.ts != null ? m.ts : m.created != null ? m.created : m.created_at != null ? m.created_at : m.time != null ? m.time : m.timestamp;
      let when = null;
      if (raw != null) { const t = new Date(typeof raw === 'number' ? (raw < 1e12 ? raw * 1000 : raw) : raw); if (!isNaN(t)) when = t; }
      ledgerPut(L, sp, when ? dayKey(when) : 'earlier', exactCost(m.usage));   // no date known: it goes to «earlier»
    });
    if (n) { ledgerSave(L); idsSave(ids); }
    return n;
  }
  async function absorbSession(sid) {
    try { const r = await call('get_messages', sid); if (r && r.ok) absorbMessages(sid, r.data); } catch (e) { /* the ledger stays as it was */ }
  }
  const absorbTimers = {};
  function scheduleAbsorb(sid) { clearTimeout(absorbTimers[sid]); absorbTimers[sid] = setTimeout(() => absorbSession(sid), 1500); }
  async function backfillSpend() {                                 // old sessions, once, in the background
    let seen = {};
    try { seen = JSON.parse(store.get(SEEN, '{}')) || {}; } catch (e) { seen = {}; }
    const todo = S.sessions.filter((x) => x.count > 0 && seen[x.id] !== x.count);
    if (!todo.length) return;
    document.documentElement.dataset.spendSync = '1';              // the chip shows «…» while this runs
    try {
      for (const sess of todo) {
        while (document.hidden) await sleep(1500);                 // not while the window is in the background
        await absorbSession(sess.id);
        seen[sess.id] = sess.count;
        store.set(SEEN, JSON.stringify(seen));
        await sleep(350);
      }
    } finally {
      delete document.documentElement.dataset.spendSync;
      renderSpend();
    }
  }
  function spendSummary() {
    const L = (S.usage && typeof S.usage === 'object' && Object.keys(S.usage).length) ? S.usage : ledger(), p = price(), now = new Date();
    const cost = (d) => (typeof d.rub === 'number' ? d.rub : rubOf(d.inn, d.out, d.unsplit, p));   // a day already priced keeps its money
    const sum = (days) => {
      const t = { total: 0, rub: 0 };
      for (let i = 0; i < days; i++) {
        const d = L[dayKey(new Date(now.getFullYear(), now.getMonth(), now.getDate() - i))];
        if (d) { t.total += d.total; t.rub += cost(d); }
      }
      return t;
    };
    const all = { total: 0, rub: 0 };
    Object.keys(L).forEach((k) => { all.total += L[k].total; all.rub += cost(L[k]); });
    const earlier = L.earlier ? { total: L.earlier.total, rub: cost(L.earlier) } : null;
    const days = [];
    for (let i = 13; i >= 0; i--) {
      const dt = new Date(now.getFullYear(), now.getMonth(), now.getDate() - i), d = L[dayKey(dt)];
      days.push({ date: dayKey(dt), total: d ? d.total : 0, rub: d ? cost(d) : 0 });
    }
    return { day: sum(1), week: sum(7), month: sum(30), all, earlier, days };
  }
  const spendBy = {};                                   // sessionId -> tally of the answers of that session
  const freshSpend = () => ({ ids: new Set(), total: 0, inn: 0, out: 0, unsplit: 0, rub: 0, anyExact: false });
  /* The service may report the real price of a call (polza.ai: usage.cost_rub), and that beats any guess
     from the token counts and the price list. Returns null when there is no such price. */
  const exactCost = (u) => (u && typeof u.cost === 'number' && u.cost > 0 ? u.cost : null);
  const tokensRub = (s, p) => (s.inn === null ? rubOf(0, 0, s.total, p) : rubOf(s.inn, s.out, 0, p));
  function noteUsage(sid, id, u, isLive) {
    const s = splitUsage(u);
    if (!s || !s.total) return;
    const cost = exactCost(u);
    const t = spendBy[sid] || (spendBy[sid] = freshSpend());
    if (id != null) { if (t.ids.has(id)) return; t.ids.add(id); }
    t.total += s.total;
    if (s.inn === null) t.unsplit += s.total; else { t.inn += s.inn; t.out += s.out; }
    t.rub += cost != null ? cost : tokensRub(s, price());
    if (cost != null) t.anyExact = true;
    if (isLive && id != null) {
      const key = sid + ':' + id, ids = idsGet();
      if (!ids.has(key)) { ids.add(key); idsSave(ids); const L = ledger(); ledgerPut(L, s, dayKey(), cost); ledgerSave(L); }
    }
    renderSpend();
    if (isLive) scheduleBalance();          // the balance moved: refresh it once the answer settles
  }
  function resetSpend(sid, messages) {
    spendBy[sid] = freshSpend();
    (messages || []).forEach((m) => { if (m && m.role !== 'user' && m.usage) noteUsage(sid, m.id, m.usage); });
    renderSpend();
  }
  let spendRaf = 0;
  let spendHold = 0, spendDirty = false;
  function renderSpend() {                              // many usage events in a row paint once per 250 ms
    if (spendHold) { spendDirty = true; return; }
    paintSpend();
    spendHold = setTimeout(() => { spendHold = 0; if (spendDirty) { spendDirty = false; renderSpend(); } }, 250);
  }
  function paintSpend() {
    let chip = $('#spend-chip');
    if (!chip) {
      chip = el('span', 'spend-chip empty', '<span class="sp-tok"></span><span class="sp-rub"></span>');
      chip.id = 'spend-chip';
      const ml = $('#model-label');
      if (!ml) return;
      ml.parentNode.insertBefore(chip, ml);
    }
    const t = spendBy[S.activeId], p = price();
    const hasPrice = !!(p.inn || p.out) || !!(t && t.anyExact);
    const tok = t ? t.total : 0;
    const rub = t ? (t.anyExact ? t.rub : rubOf(t.inn, t.out, t.unsplit, p)) : 0;
    chip.classList.toggle('empty', !tok);
    chip.title = t ? `В этой сессии: вход ${fmtNum(t.inn)}, выход ${fmtNum(t.out)}` + (t.unsplit ? `, без разбивки ${fmtNum(t.unsplit)}` : '') +
      (hasPrice ? '' : '. Цены можно задать в настройках.') : '';
    const from = chip._v || { tok: 0, rub: 0 }, t0 = performance.now();
    chip._v = { tok, rub };
    const tokEl = $('.sp-tok', chip), rubEl = $('.sp-rub', chip);
    cancelAnimationFrame(spendRaf);
    const paint = (a, b) => {
      tokEl.textContent = `${fmtNum(Math.round(a))} ток.`;
      rubEl.textContent = hasPrice ? ' · ' + fmtRub(b, !!(t && t.unsplit && !t.anyExact)) : '';
    };
    if (reduced) return paint(tok, rub);
    (function step(now) {
      const k = Math.min(1, (now - t0) / 700), e = 1 - Math.pow(1 - k, 3);
      paint(from.tok + (tok - from.tok) * e, from.rub + (rub - from.rub) * e);
      if (k < 1) spendRaf = requestAnimationFrame(step);
    })(t0);
  }

  /* ------------------------------------------- account balance (the model service) */
  function fmtMoney(v, cur) {
    if (typeof v !== 'number' || !isFinite(v)) return '';
    const n = v.toLocaleString(cur === 'USD' ? 'en-US' : 'ru-RU', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
    return cur === 'USD' ? '$' + n : n + '\u00A0₽';
  }
  let balTimer = 0, balBusy = false;
  async function refreshBalance() {
    const chip = $('#balance-chip');
    if (!chip) return;
    if (balBusy) return;
    balBusy = true; chip.classList.add('loading');
    const r = await call('balance');
    balBusy = false; chip.classList.remove('loading');
    const d = r && r.ok ? r.data : null;
    const row = $('#balance-row');
    if (!d || typeof d.available !== 'number') { chip.hidden = true; chip.textContent = ''; if (row) row.hidden = true; return; }
    const cur = d.currency || 'RUB';
    let text = fmtMoney(d.available, cur);
    let limit = '';
    if (typeof d.limit_remaining === 'number') {
      limit = 'лимит ' + fmtMoney(d.limit_remaining, cur) + (typeof d.limit === 'number' ? ' из ' + fmtMoney(d.limit, cur) : '');
    }
    chip.hidden = false;
    if (row) row.hidden = false;
    chip.textContent = text + (limit ? ' · ' + limit : '');
    const tip = ['Баланс: ' + text];
    if (typeof d.spent === 'number') tip.push('Израсходовано: ' + fmtMoney(d.spent, cur));
    if (limit) tip.push('Лимит ключа' + (d.limit_reset ? ' (' + d.limit_reset + ')' : '') + ': ' + limit.replace(/^лимит /, 'осталось '));
    tip.push('Нажмите, чтобы обновить');
    chip.title = tip.join('\n');
  }
  function scheduleBalance() { clearTimeout(balTimer); balTimer = setTimeout(refreshBalance, 1500); }

  function footEl(a, q, { rethink = false } = {}) {
    const parts = [];
    if (a.document) parts.push(a.document);
    if (a.reasoning) parts.push('с размышлением');
    const u = a.usage;
    if (u && u.total) {
      let t = `${fmtNum(u.total)} ${plural(u.total, ['токен', 'токена', 'токенов'])}`;
      if (a.reasoning && u.reasoning) t += `, из них на размышление ${fmtNum(u.reasoning)}`;
      const c = costOf(u);
      if (c) t += ' · ' + fmtRub(c.rub, c.approx);
      parts.push(t);
    }
    const foot = el('div', 'a-foot');
    const meta = el('span', 'a-meta');
    meta.textContent = parts.join(' · ');
    foot.append(meta);
    if (rethink && q && !a.reasoning) {
      const b = el('button', 'a-rethink', 'Подумать ещё раз');
      b.type = 'button';
      b.title = 'Повторить вопрос с размышлением: дольше, но обычно точнее';
      b.addEventListener('click', () => {
        if (activeRun()) return;
        b.disabled = true;
        rethinkQuestion(q.text, a.clarified_as);
      });
      foot.append(b);
    }
    if (!meta.textContent && foot.childElementCount === 1) return null;
    return foot;
  }
  function bindEvidence(cite,a) {
      function linkSource(on) {
        const id = Number(docIdFor(a));
        const file = kbList.querySelector('[data-doc="' + id + '"]');
        if (!file) return;
        file.classList.toggle('proof-source',on);
        file.closest('.kb-folder')?.classList.toggle('proof-parent',on);
      }
      for (const event of ['pointerenter','pointerleave','focusin','focusout'])
        cite.addEventListener(event, () => linkSource(cite.matches(':hover,:focus-within')));
  }
  const leafPath = 'M62 99C63 84 80 88 88 78C90 93 79 103 62 99Z';
  function leafIcon() {
    return el('span', 'result-leaf', '<svg aria-hidden="true" viewBox="60 76 32 26"><path fill="currentColor" d="' + leafPath + '"/></svg>');
  }
  function feedback(node, frames, duration = 360) {
    const mode = document.documentElement.dataset.motion;
    if (!node?.animate || motionPref.matches || mode === 'off') return;
    const calm = mode === 'calm';
    const animation = node.animate(calm ? [{opacity:.74},{opacity:1}] : frames,
      {duration:calm ? 120 : duration, easing:'ease-out'});
    animation.id = 'nc-feedback';
    return animation;
  }
  function revealQuote(cite, source, fresh) {
    cite.classList.add('open');
    // Backend assigns a location only after matching the quote against the document.
    if (!source?.quote?.trim() || !source.source_location || source.verified === false) return;
    const body = $('.cite-body', cite) || cite;
    const leaf = leafIcon();
    body.append(leaf);
    if (!fresh || !cite.isConnected || document.hidden) return;
    feedback(leaf, [{transform:'rotate(-35deg) scale(.1)'},{transform:'none'}], 500);
    const stripe = 'linear-gradient(105deg,transparent 35%,rgba(218,169,63,.24),transparent 65%)';
    feedback($('.cite-quote', body) || body, ['100%', '0%'].map(x => ({
      backgroundImage:stripe, backgroundSize:'320% 100%', backgroundPosition:x + ' 0'
    })), 500);
  }
  function explainEl(a, delay = 350, fresh = false) {
    const n = el('article', 'msg a explain');
    const head = el('div', 'a-head');
    head.innerHTML = '<span class="badge info"><span>Объяснение</span></span>';
    n.append(head);
    const txt = el('div', 'x-text rt');
    richBlocks(txt, a.text);
    n.append(txt);
    if (a.status === 'answer' && !a.cited) {
      const note = el('p', 'a-note');
      note.textContent = 'Это пересказ без дословной цитаты: проверьте по документу.';
      n.append(note);
    }
    (a.citations || []).forEach((c, i) => {
      const cite = el('div', 'cite');
      cite.innerHTML = '<div class="cite-clip"><div class="cite-body"><div class="cite-label"><span></span></div><div class="cite-quote"></div></div></div>';
      $('.cite-label span', cite).textContent = 'Цитата' + (c.source_location ? ' · ' + c.source_location : '');
      $('.cite-label', cite).append(openInDocBtn('cite-open', { ...a, document_id: c.document_id || a.document_id }, c.quote));
      $('.cite-quote', cite).textContent = c.quote;
      n.append(cite);
      bindEvidence(cite, {...a,document_id:c.document_id || a.document_id});
      setTimeout(() => revealQuote(cite, a.status === 'answer' && a.cited && a.verified !== false ? c : null, fresh), fresh && document.documentElement.dataset.motion === 'normal' ? delay + i * 120 : 0);
    });
    if (a.partial) {
      const note = el('p', 'a-note');
      note.textContent = 'Документ большой, поэтому ответ строился по наиболее подходящим фрагментам.';
      n.append(note);
    }
    const foot = footEl(a, null);
    if (foot) n.append(foot);
    if (a.id) n.dataset.mid = a.id;
    const tools = toolsEl(a, a.question_text || null, n);
    if (tools) n.append(tools);
    return n;
  }
  function chatEl(a, delay = 350) {
    const n = el('article', 'msg a explain');
    const head = el('div', 'a-head');
    head.innerHTML = '<span class="badge info"><span>Чат</span></span>';
    n.append(head);
    const txt = el('div', 'x-text rt');
    richBlocks(txt, a.text);
    n.append(txt);
    if (a.status === 'not_found' && !a.text) {
      n.append(el('p', 'a-note', 'Не получилось ответить. Попробуйте переформулировать.'));
    }
    const foot = footEl(a, null);
    if (foot) n.append(foot);
    if (a.id) n.dataset.mid = a.id;
    const tools = toolsEl(a, a.question_text || null, n);
    if (tools) n.append(tools);
    return n;
  }
  function answerEl(a, delay = 350, q = null, fresh = false) {
    const yes = a.verdict === 'yes';
    const n = el('article', 'msg a');
    const head = el('div', 'a-head');
    head.innerHTML = `<span class="badge ${yes ? 'yes' : 'no'} stamp" style="--sd:${delay}ms">${yes ? checkIcon() : crossIcon()}<span>${yes ? 'Да' : 'Нет'}</span></span>`;
    const txt = el('p', 'a-text');
    txt.textContent = yes ? 'Подтверждается документом.' : 'В загруженном документе этого нет.';
    head.append(txt);
    n.append(head);

    if (a.explanation) {
      const ex = el('p', 'a-expl');
      ex.textContent = a.explanation;
      n.append(ex);
    }

    if (a.clarified_as) {
      const note = el('p', 'a-note');
      note.textContent = 'Уточнение: ' + a.clarified_as;
      n.append(note);
    }
    if (yes && a.quote) {
      const cite = el('div', 'cite');
      cite.innerHTML = '<div class="cite-clip"><div class="cite-body"><div class="cite-label"><span></span></div><div class="cite-quote"></div></div></div>';
      $('.cite-label span', cite).textContent = 'Цитата' + (a.source_location ? ' · ' + a.source_location : '');
      $('.cite-label', cite).append(openInDocBtn('cite-open', a, a.quote));
      $('.cite-quote', cite).textContent = a.quote;
      bindEvidence(cite,a);
      n.append(cite);
      setTimeout(() => revealQuote(cite, a.error || (a.status && a.status !== 'answer') ? null : a, fresh), fresh && document.documentElement.dataset.motion === 'normal' ? delay : 0);
    }
    if (!yes && a.partial) {
      const note = el('p', 'a-note');
      note.textContent = 'Документ большой, поэтому проверка шла по наиболее подходящим фрагментам.';
      n.append(note);
    }
    const foot = footEl(a, q, { rethink: true });
    if (foot) n.append(foot);
    if (a.id) n.dataset.mid = a.id;
    const tools = toolsEl(a, q ? q.text : null, n);
    if (tools) n.append(tools);
    return n;
  }
  function renderThread(messages) {
    ttsStop();
    const th = $('#thread');
    th.innerHTML = '';
    if (!messages.length) { th.append(emptyState()); return; }
    let lastQ = null;
    messages.forEach((m, i) => {
      if (m.role === 'user') lastQ = { text: m.text, kind: m.kind };
      else if (lastQ) m.question_text = lastQ.text;
      const node = m.role === 'user'
        ? questionEl(m.kind === 'batch' ? batchTitle(m.claims ? m.claims.length : 0) : m.text)
        : (m.kind === 'batch' ? batchCardEl(m.items, m).node
          : m.kind === 'explain' ? explainEl(m, 250 + i * 20)
          : m.kind === 'chat' ? chatEl(m, 250 + i * 20)
          : answerEl(m, 250 + i * 20, lastQ && !lastQ.kind ? lastQ : null));
      node.style.animationDelay = Math.min(i * 35, 350) + 'ms';
      if (m.id) node.dataset.mid = m.id;
      th.append(node);
    });
  }
  function clearEmptyState() {
    const e = $('#thread .empty-state');
    if (e) { e.style.animation = 'vanish .25s var(--ease) forwards'; setTimeout(() => e.remove(), 260); }
  }
  function followExpansion(delay) {
    const wrap = $('#thread-wrap'), token = S.switching;
    const stop = new AbortController();
    const cancel = () => stop.abort();
    for (const event of ['wheel','touchstart','pointerdown','keydown'])
      wrap.addEventListener(event, cancel, {signal: stop.signal, passive:true});
    document.addEventListener('keydown', cancel, {signal:stop.signal});
    setTimeout(() => {
      if (!stop.signal.aborted && token === S.switching) scrollDown();
      cancel();
    }, delay);
  }
  function scrollDown(smooth = true) {
    const w = $('#thread-wrap');
    w.scrollTo({ top: w.scrollHeight, behavior: smooth && !reduced && document.documentElement.dataset.motion === 'normal' ? 'smooth' : 'auto' });
  }
  /* Words (or letters) fade in one after another. Used for the text of the model and for the greeting. */
  function revealWords(host, opt = {}) {
    if (reduced || !host || host._rv) return;
    host._rv = 1;
    let effect = opt.effect || 'blur';
    if (effect === 'letters' && host.textContent.length > 90) effect = 'rise';   // a long text appears by words: less layout work
    const base = opt.delay || 0, letters = effect === 'letters';
    const nodes = [];
    const walker = document.createTreeWalker(host, NodeFilter.SHOW_TEXT);
    let n;
    while ((n = walker.nextNode())) {
      if (n.nodeValue.trim() && !(n.parentNode.closest && n.parentNode.closest('button, svg, .mk'))) nodes.push(n);
    }
    let total = 0;
    nodes.forEach((t) => { total += letters ? t.nodeValue.replace(/\s/g, '').length : (t.nodeValue.match(/\S+/g) || []).length; });
    if (!total) return;
    const cap = letters ? 140 : 260;
    const step = opt.step || Math.max(letters ? 14 : 8, Math.min(letters ? 38 : 38, 2600 / Math.min(total, cap)));
    let i = 0;
    const spans = [];
    const mk = (txt) => {
      const sp = document.createElement('span');
      sp.className = 'w-in fx-' + effect;
      sp.textContent = txt;
      sp.style.setProperty('--d', (base + Math.min(i, cap) * step) + 'ms');
      i++; spans.push(sp);
      return sp;
    };
    nodes.forEach((t) => {
      const frag = document.createDocumentFragment();
      t.nodeValue.split(/(\s+)/).forEach((part) => {
        if (!part) return;
        if (/^\s+$/.test(part)) { frag.append(document.createTextNode(part)); return; }
        if (letters) {
          const w = document.createElement('span');
          w.className = 'w-word';
          [...part].forEach((ch) => w.append(mk(ch)));
          frag.append(w);
        } else frag.append(mk(part));
      });
      t.parentNode.replaceChild(frag, t);
    });
    if (opt.keep) return;
    setTimeout(() => {                                   // the markup is put back to plain text when the show is over
      spans.forEach((sp) => { if (sp.parentNode) sp.replaceWith(document.createTextNode(sp.textContent)); });
      host.querySelectorAll('.w-word').forEach((w) => w.replaceWith(...w.childNodes));
      host.normalize();
    }, base + Math.min(i, cap) * step + 1100);
  }
  function appendLive(node, follow = true) {
    $('#thread').append(node);
    if (node.classList && node.classList.contains('msg') && !node.classList.contains('q')) {   // an answer arrives: its text appears softly
      node.classList.add('fresh-answer');
      window.ncMotion?.words(node);
    }
    if (follow) scrollDown();
    return node;
  }
  // One clock keeps the page, the pupil and both ends of the ray together.
  function readingScene(box) {
    const art = el('div','folio');
    art.setAttribute('aria-hidden','true');
    art.innerHTML = '<svg viewBox="0 0 128 90" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round">' +
      '<g stroke-width="1.5"><path d="M10 77H112" opacity=".22"/><path d="M15 73V39Q15 35 19 35H34L40 41H73V74Z" fill="var(--studio-wash)"/>' +
      '<svg width="128" height="65" overflow="hidden"><g class="back-page"><rect x="23" y="24" width="43" height="48" rx="3" fill="var(--studio-sheet)"/></g>' +
      '<g class="read-page"><rect x="26" y="17" width="43" height="53" rx="3" fill="var(--studio-sheet)"/>' +
      '<path d="M33 25h13M33 32h28M33 39h28M33 46h28" opacity=".42"/><path d="M33 25h13" stroke="var(--studio-foil)" stroke-width="2.5"/></g>' +
      '</svg><path d="M15 72L20 50Q21 47 24 47H76L71 72Q70 75 67 75H18Q15 75 15 72Z" fill="var(--studio-wash)"/><path d="M28 55h11" stroke="var(--studio-foil)" stroke-width="3"/>' +
      '<g class="beam" stroke="var(--studio-foil)"><path opacity=".13" stroke-width="6"/><path stroke-width="1.4"/><circle r="2.3" fill="var(--studio-foil)" stroke="var(--studio-sheet)"/></g>' +
      '<g class="reader" transform="translate(101 28)"><path d="M-19 0Q0-24 19 0Q0 24-19 0Z" fill="var(--studio-sheet)" stroke-width="2"/>' +
      '<g class="gaze"><circle r="7" fill="currentColor"/><circle cx="2" cy="-2" r="2.4" fill="var(--studio-sheet)" stroke="none"/></g>' +
      '<path d="M-3-18v-5M8-16l3-5M17-11l4-3" stroke="var(--studio-foil)"/></g></g></svg>';
    box.prepend(art);
    const page=$('.read-page',art), back=$('.back-page',art), eye=$('.reader',art), pupil=$('.gaze',art);
    const beam=$('.beam',art), rays=beam.querySelectorAll('path'), dot=$('circle',beam);
    const move=(node,x,y)=>node.setAttribute('transform','translate('+x.toFixed(2)+' '+y.toFixed(2)+')');
    const ease=x=>{x=Math.max(0,Math.min(1,x));return x*x*(3-2*x);};
    let previous=0,elapsed=0;
    function frame(now){
      if(!box.isConnected) return;
      if(reduced || document.documentElement.dataset.motion==='calm'){
        beam.style.opacity='0'; move(page,0,0); move(back,-2,7); return;
      }
      if(previous) elapsed+=Math.min(40,now-previous);
      previous=now;
      const t=elapsed/1000, p=t%3.8;
      // The page rises under the beam, then slides into the file during the pause.
      const rise=ease(p/.65), drop=ease((p-3.04)/.76);
      const dy=26*(1-rise+drop);
      move(page,0,dy);
      move(back,-4*Math.sin(Math.PI*drop),13-9*Math.sin(Math.PI*drop));
      const sweep=Math.max(0,Math.min(1,(p-.58)/2.46));
      const x=47-14*Math.cos(sweep*3*Math.PI);
      const y=25+dy+7*ease((sweep-.27)/.13)+7*ease((sweep-.60)/.13);
      const ex=101+2*Math.sin(t*1.65), ey=27+2.6*Math.cos(t*1.65);
      const dx=-3.6+(x-47)*.09, dY=(y-ey)*.105;
      move(eye,ex,ey);move(pupil,dx,dY);
      const path='M'+(ex+dx)+' '+(ey+dY)+'L'+x+' '+y;
      for(const ray of rays) ray.setAttribute('d',path);
      move(dot,x,y);
      beam.style.opacity=String(ease((p-.38)/.3)*(1-ease((p-2.94)/.29)));
      requestAnimationFrame(frame);
    }
    requestAnimationFrame(frame);
  }


  function waitingEl(run) {
    const box=el('div','waiting reading-now','<div class="proof-status" role="status"></div><div class="proof-files"></div>');
    if(run.mode!=='chat') readingScene(box);
    const stop = el('button','a-tool','Остановить');
    stop.type='button';
    stop.title='Не сохранять ответ. Провайдер может продолжить обработку.';
    stop.onclick=async () => {
      if (run !== activeRun() || run.stopping) return;
      run.stopping = true;
      stop.disabled = true;
      stop.textContent='Останавливаю…';
      const sid = S.activeId;
      const r = await call('cancel_question',sid,run.requestId);
      if (S.runs[sid] !== run) return;
      if (r.ok && r.data?.cancelled) {
        run.waitNode?.remove();
        retractQuestion(sid,run);
        if (S.activeId === sid) toast('Проверка остановлена. Текст восстановлен');
      } else {
        run.stopping = stop.disabled = false;
        stop.textContent='Остановить';
        if (!r.ok) toast('Остановить запрос не удалось');
      }
    };
    box.append(stop);
    return box;
  }
  function paintWait(run) {
    const box = run.waitNode;
    if (!box?.isConnected) return;
    const label = $('.proof-status',box);
    label.replaceChildren();
    if (run.scan) {
      const tally = el('small','proof-count');
      label.append(tally);
      const total = el('span','');
      tally.append('Просмотрено файлов: ',total,' · С совпадениями: ' + run.scan.hit.length);
      countUp(total, run.scan.seen.length, Math.round);
    }
    const step = el('span','proof-step');
    step.textContent = run.scan || run.mode === 'chat' ? 'Готовлю ответ' : 'Ищу в материалах';
    label.prepend(step);
    const files=$('.proof-files',box);
    files.replaceChildren();
    if (run.scan) {
      const hits=new Set(run.scan.hit);
      const docs=S.documents.filter(d=>hits.has(d.id)).slice(0,3);
      for(const doc of docs){
        const b=el('button','source-leaf');
        b.type='button';
        b.title='Открыть '+doc.name;
        b.textContent=doc.name;
        b.onclick=()=>openViewer(doc.id,null);
        files.append(b);
      }
    }
  }
  function clearErrors() {
    document.querySelectorAll('#thread .msg.err').forEach((n) => softRemove(n, 'removing', 300));
  }
  /* What is just a nudge (orange) and what really broke (red). */
  const WARN_CODES = new Set([
    'no_document', 'empty_document', 'empty_file', 'parse_failed', 'unsupported', 'scanned_pdf',
    'no_open_folder', 'no_folder', 'folder_name', 'session_gone', 'batch_empty', 'batch_too_many',
    'batch_busy', 'claims_file_unsupported', 'claims_file_empty', 'import_busy', 'describe_busy',
    'empty_question', 'context_too_large', 'rate_limit', 'truncated', 'export_failed', 'no_pdf_font',
  ]);
  const severityOf = (code) => (WARN_CODES.has(code) ? 'warn' : 'error');
  function showError(res) {
    clearErrors();
    const n = el('div', 'msg err' + (severityOf(res.code) === 'warn' ? ' warn' : ''),
                 `<span data-icon="warning"></span><div><p></p></div>`);
    $('p', n).textContent = res.error || 'Что-то пошло не так. Попробуйте ещё раз.';
    if (res.failedQuestion) {
      const question = el('p', 'failed-question');
      question.textContent = res.failedQuestion;
      $('div', n).prepend(question);
    }
    if (res.failedItems) {
      const retry = retryButton(res.failedItems);
      if (retry) $('div', n).append(retry);
    }
    fillIcons(n);
    if (res.code === 'no_key' || res.code === 'invalid_key' || res.code === 'bad_settings') {
      const b = el('button', 'btn btn-soft sm', 'Открыть настройки');
      b.type = 'button';
      b.addEventListener('click', openSettings);
      $('div', n).append(b);
    } else if (res.code === 'no_document') {
      attractDocument();
    }
    const close = el('button', 'icon-btn sm err-close', ICONS.x);
    close.type = 'button';
    close.title = 'Закрыть';
    close.setAttribute('aria-label', 'Закрыть');
    close.addEventListener('click', () => softRemove(n, 'removing', 320));
    n.append(close);
    appendLive(n);
  }
  function showToastError(text) { showError({ error: text }); }
  function attractDocument() {
    const dz = $('#dropzone');
    if (sideOpen()) toast('Перетащите файл в левую панель');          // the dropzone is on the left
    dz.scrollIntoView({ block: 'nearest', behavior: reduced ? 'auto' : 'smooth' });
    dz.style.transition = 'box-shadow .5s, transform .5s';
    dz.style.boxShadow = '0 0 34px 4px var(--glow)';
    dz.style.transform = 'scale(1.03)';
    setTimeout(() => { dz.style.boxShadow = ''; dz.style.transform = ''; }, 1600);
  }

  /* ------------------------------------------------------------ composer */
  const qInput = $('#q');
  function autosize() {
    const old = qInput.offsetHeight;
    autosize.animation?.cancel();
    qInput.style.height = 'auto';
    const next = Math.min(qInput.scrollHeight,160);
    qInput.style.height = next + 'px';
    if (old && next && Math.abs(next-old)>4 && document.documentElement.dataset.motion==='normal' && qInput.animate)
      autosize.animation = qInput.animate([{height:old+'px'},{height:next+'px'}],{duration:145,easing:'ease-out'});
  }
  function updateHasText() {
    const info = $('#compose-info');
    if (info) {
      const count = qInput.value.length;
      const batch = S.mode === 'check' && inspectClaims(qInput.value).claims.length > 1;
      info.hidden = count < 300 && !batch;
      info.firstElementChild.hidden = !batch;
      info.lastElementChild.textContent = count >= 300 ? count + ' / ' + qInput.maxLength : '';
    }
    $('#composer').classList.toggle('has-text', qInput.value.trim().length > 0);
  }
  function collapseComposer(flag) {
    $('#composer-collapse').classList.toggle('collapsed', flag);
  }
  function setGear(on) { $('#gear').classList.toggle('busy', on); }

  const PLACEHOLDERS = {
    check: 'Задайте вопрос или напишите утверждение для проверки',
    explain: 'Спросите о чём угодно по документу',
    chat: 'Задайте любой вопрос — можно без файлов',
  };
  /* One place decides what the bottom panel shows, from the state of the active session. */
  function syncDock() {
    const run = activeRun();
    const asking = !!run && run.kind === 'ask';
    const batching = !!run && run.kind === 'batch';
    if (asking && run.phase === 'picker' && !S.picker) openPicker(S.activeId, run.clarify);
    $('#composer-collapse').classList.toggle('collapsed', asking || batching || S.batchOpen);
    $('#picker-collapse').classList.toggle('collapsed', !S.picker);
    $('#batch-collapse').classList.toggle('collapsed', !(batching || S.batchOpen));
    $('#batch').dataset.mode = batching ? 'run' : 'edit';
    if (batching) updateBatchProgress(run);
    $('#modes').dataset.mode = S.mode;
    document.querySelectorAll('#modes .mode').forEach((b) => {
      const on = b.dataset.mode === S.mode;
      b.classList.toggle('on', on);
      b.setAttribute('aria-selected', on ? 'true' : 'false');
    });
    qInput.placeholder = PLACEHOLDERS[S.mode];
    updateHasText();
    $('#batch-toggle').disabled = S.mode !== 'check';
    const ct = $('#chat-toggle');
    if (ct) { ct.classList.toggle('on', S.mode === 'chat'); ct.setAttribute('aria-pressed', S.mode === 'chat' ? 'true' : 'false'); }
    const tt = $('#think-toggle');
    tt.classList.toggle('on', S.think);
    tt.setAttribute('aria-pressed', S.think ? 'true' : 'false');
    $('#batch-think-note').classList.toggle('show', S.think);
    setGear(Object.keys(S.runs).length > 0);
    syncClaimChips();
  }
  function setMode(mode) {
    syncClaimChips();
    if (S.mode === mode) return;
    if (S.mode !== 'chat') S.lastMode = S.mode;
    S.mode = mode;
    store.set('nc-mode', mode);
    setTimeout(syncClaimChips, 0);
    if (mode !== 'check' && S.batchOpen) S.batchOpen = false;
    syncDock();
    refreshEmptyText();
  }
  function toggleChat() { setMode(S.mode === 'chat' ? (S.lastMode || 'check') : 'chat'); }
  function toggleThink() {
    S.think = !S.think;
    store.set('nc-think', S.think ? '1' : '0');
    syncDock();
  }

  /* The live part of a running question (the question itself and the waiting dots) in the thread. */
  function attachRunView(sid) {
    const run = S.runs[sid];
    if (!run || sid !== S.activeId) return;
    clearEmptyState();
    if (!run.qNode || !run.qNode.isConnected) {
      run.qNode = appendLive(questionEl(run.kind === 'batch' ? batchTitle(run.total) : run.text));
    }
    if (run.kind === 'batch') {
      if (!run.card || !run.card.node.isConnected) {
        run.card = batchCardEl(run.items);
        appendLive(run.card.node);
      }
    } else if (run.phase === 'wait' && (!run.waitNode || !run.waitNode.isConnected)) {
      run.waitNode = appendLive(waitingEl(run));
      paintWait(run);
    }
  }
  function restoreRunView(sid) {
    if (!S.runs[sid]) return;
    attachRunView(sid);
  }

  /* ------------------------------------------------- renaming the session
     Works in every mode, without sending the command to the document: «переименуй сессию в …».
     Without a name the model picks one from the last question of the session. */
  /* A command, not a question: the session noun must follow the verb at once, so «назови темы чата»
     or «смени тему чата» stay ordinary questions and are answered from the documents. */
  const RENAME_CMD = /^\s*(?:(?:переименуй(?:те)?|переименовать|назови(?:те)?|назвать)\s+(?:(?:эту|этот|данную|данный|текущую|текущий|мою|мой)\s+)?(?:сессию|сессия|чат|беседа|беседу|диалог|разговор)(?![а-яёa-z0-9-])|(?:смени(?:те)?|сменить|измени(?:те)?|изменить)\s+(?:название|имя)\s+(?:(?:этой|этого|данной|данного|текущей|текущего|моей|моего)\s+)?(?:сессии|сессию|чата|чату|беседы|диалога|разговора)(?![а-яёa-z0-9-])|(?:rename|name)\s+(?:(?:this|the|my|current)\s+)?(?:session|chat|conversation|dialog|thread)(?![a-z0-9-]))\s*(?:(?:[:—–-])\s*|(?:(?:в|на|to|as)\s+))?(.*)$/i;
  const RENAME_EXTRA = /(?:^|[\s,;:—–-])(?:расскажи|расскажите|объясни|объясните|покажи|покажите|найди|найдите|проверь|проверьте|ответь|ответьте|сделай|сделайте|перечисли|перечислите|сравни|сравните|посчитай|посчитайте|скажи|скажите|напиши|напишите|составь|составьте|подготовь|подготовьте|дай|дайте)(?:[\s,;:.!?—–-]|$)/i;
  function renameCommand(text) {
    const m = String(text || '').match(RENAME_CMD);
    if (!m) return null;
    const rest = (m[1] || '').trim();
    if (rest.includes('?') || RENAME_EXTRA.test(rest)) return null;  // a rename plus a request: let the model do both
    const name = rest
      .replace(/^[«"“”']+|[»"“”']+$/g, '')
      .replace(/[.!?;:,]+$/, '')
      .trim().slice(0, 80);
    return { name };
  }
  function clearComposer(sid) {
    qInput.value = '';
    S.drafts[sid] = '';
    autosize();
    updateHasText();
  }
  async function applyRenameCommand(sid, cmd) {
    clearComposer(sid);
    clearErrors();
    if (cmd.name) {
      const r = await call('rename_session', sid, cmd.name);
      if (r && r.ok && r.data) { patchSession(r.data); toast('Сессия переименована: ' + r.data.title); }
      else showError(r && r.ok ? { code: 'internal', error: 'Не удалось переименовать сессию.' } : r);
      return;
    }
    const r = await call('name_session', sid);
    if (r && r.ok && r.data) { patchSession(r.data); toast('Новое имя сессии: ' + r.data.title); }
    else if (r && r.ok) toast('Напишите название: «переименуй сессию в …»');
    else showError(r);
  }

  async function submit() {
    const sid = S.activeId;
    if (!sid || S.runs[sid]) return;
    const text = qInput.value.trim();
    if (!text) {
      qInput.focus();
      if (!reduced && document.documentElement.dataset.motion!=='calm')
        $('#composer').animate?.([{translate:'0'},{translate:'-3px'},{translate:'3px'},{translate:'0'}],{duration:190});
      return;
    }
    const rename = renameCommand(text);
    if (rename) { await applyRenameCommand(sid, rename); return; }
    if (S.mode === 'chat') {
      const url = downloadCommand(text);
      if (url !== null) { return runDownloadCommand(text, url); }
    }
    if (S.mode !== 'chat' && !needFiles()) return;
    clearErrors();
    launchAsk(sid, { kind: 'ask', text, mode: S.mode, reasoning: S.think, phase: 'wait' });
  }
  function rethinkQuestion(text, clarified) {
    const sid = S.activeId;
    if (!sid || S.runs[sid]) return;
    clearErrors();
    launchAsk(sid, { kind: 'ask', text, mode: 'check', reasoning: true, phase: 'wait', preset: clarified || null }, true);
  }
  async function launchAsk(sid, run, keepInput = false) {
    const start = qInput.getBoundingClientRect();
    S.runs[sid] = run;
    if (!keepInput) {
      qInput.value = '';
      S.drafts[sid] = '';
      autosize();
      updateHasText();
    }
    attachRunView(sid);
    renderSessions();
    syncDock();
    if (!keepInput && run.qNode?.animate && !reduced && document.documentElement.dataset.motion !== 'calm') {
      const end = run.qNode.getBoundingClientRect();
      run.qNode.animate([{opacity:.25,translate:'0 '+Math.min(90,Math.max(0,start.top-end.top))+'px'},{opacity:1,translate:'0 0'}],{duration:280,easing:'ease-out'});
    }
    await execAsk(sid, run, run.preset || null);
  }
  async function execAsk(sid, run, clarification) {
    run.requestId = Date.now().toString(36) + '-' + Math.random().toString(36).slice(2);
    const opts = { reasoning: run.reasoning, request_id:run.requestId };
    const send = () => {
      if (run.mode === 'chat') return call('chat_question', sid, run.text, opts);
      if (run.mode === 'explain') return call('explain_question', sid, run.text, opts);
      if (clarification) return call('ask_clarified', sid, run.text, clarification, opts);
      return call('ask', sid, run.text, opts);
    };
    announce('Проверка идёт');
    const [res] = await Promise.all([send(), sleep(reduced ? 0 : 450)]);
    if (S.runs[sid] !== run) return;         // the session was deleted meanwhile
    if (res.ok && res.data?.status === 'cancelled') {
      run.waitNode?.remove(); retractQuestion(sid,run); return;
    }
    finishAsk(sid, run, res);
  }
  async function finishAsk(sid, run, res) {
    announce(res && res.ok ? 'Ответ готов' : 'Не удалось получить ответ');
    const active = sid === S.activeId;
    const wrap = $('#thread-wrap');
    const follow = active && wrap.scrollHeight - wrap.scrollTop - wrap.clientHeight < 105;
    const wait = run.waitNode;
    run.waitNode = null;
    if (wait && wait.isConnected) {
      wait.classList.add('leaving');
      await sleep(reduced ? 0 : 250);
      wait.remove();
    }
    if (S.runs[sid] !== run) return;
    if (!res.ok) {
      res.failedQuestion = run.text;
      if (sid === S.activeId) { showError(res); retractQuestion(sid, run); }
      else { S.notices[sid] = res; S.unread.add(sid); retractQuestion(sid, run); }
      return;
    }
    const d = res.data;
    if (d.status === 'clarify') {
      run.phase = 'picker';
      run.clarify = d;
      if (!active) S.unread.add(sid);
      renderSessions();
      syncDock();
      return;
    }
    delete S.runs[sid];
    patchSession(d.session);
    if (d.session && (d.session.count || 0) <= 1 && run.mode !== 'chat' && !d.title_applied) {
      call('name_session', sid, run.text).then((r) => { if (r && r.ok && r.data) patchSession(r.data); });
    }
    scheduleAbsorb(sid);
    if (sid === S.activeId) {
      afterAnswer(d);
      if (d.kind === 'explain' || d.kind === 'chat') d.question_text = run.text;
      appendLive(d.kind === 'explain' ? explainEl(d, 350, true)
        : d.kind === 'chat' ? chatEl(d)
        : answerEl(d, 350, { text: run.text }, true), follow);
      if (follow) followExpansion(900);   // after the citation has expanded
      qInput.focus();
    } else {
      S.unread.add(sid);
    }
    renderSessions();
    syncDock();
  }

  function retractQuestion(sid, run) {
    if (run && S.runs[sid] === run) delete S.runs[sid];
    if (run) {
      if (run.qNode) softRemove(run.qNode, 'removing', 300);
      if (sid === S.activeId) {
        qInput.value = run.text;
        autosize();
        updateHasText();
        setTimeout(() => qInput.focus(), 200);
      } else {
        S.drafts[sid] = run.text;
      }
    }
    renderSessions();
    syncDock();
  }

  /* ------------------------------------------------------------- picker */
  function openPicker(sid, data) {
    const options = data.clarification_options.slice(0, 5);
    const P = (S.picker = { sid, data, options, i: 0, mode: 'list', closing: false });
    const root = el('div', 'picker');
    root.tabIndex = -1;
    root.setAttribute('role', 'listbox');
    const q = el('p', 'picker-q');
    q.textContent = data.clarification_question;
    const ul = el('ul', 'opts');
    options.forEach((text, i) => {
      const li = el('li', 'opt');
      li.setAttribute('role', 'option');
      li.dataset.i = i;
      li.textContent = text;
      ul.append(li);
    });
    const other = el('li', 'opt other');
    other.dataset.i = options.length;
    other.setAttribute('role', 'option');
    other.textContent = 'Другое…';
    ul.append(other);
    const otherField = el('div', 'other-field', '<div><div class="field"><input type="text" maxlength="300" placeholder="Напишите своими словами" aria-label="Свой вариант"></div></div>');
    const hint = el('p', 'picker-hint', 'Стрелки вверх и вниз — выбор, Enter — подтвердить, Esc — отмена');
    root.append(q, ul, otherField, hint);
    $('#picker-mount').replaceChildren(root);
    P.root = root; P.ul = ul; P.otherField = otherField; P.input = $('input', otherField);

    ul.addEventListener('mousemove', (e) => {
      const li = e.target.closest('.opt');
      if (li && P.mode === 'list' && !P.closing) setPickerActive(+li.dataset.i);
    });
    ul.addEventListener('click', (e) => {
      const li = e.target.closest('.opt');
      if (!li || P.closing) return;
      setPickerActive(+li.dataset.i);
      confirmPicker();
    });
    P.input.addEventListener('keydown', (e) => {
      if (e.key === 'Enter') { e.preventDefault(); e.stopPropagation(); submitOther(); }
    });

    setPickerActive(0);
    $('#picker-collapse').classList.remove('collapsed');
    $('#composer-collapse').classList.add('collapsed');
    setTimeout(() => root.focus({ preventScroll: true }), 60);
  }
  function setPickerActive(i) {
    const P = S.picker;
    if (!P) return;
    P.i = i;
    [...P.ul.children].forEach((li, k) => li.classList.toggle('active', k === i));
  }
  function movePicker(delta) {
    const P = S.picker;
    const n = P.options.length + 1;
    setPickerActive((P.i + delta + n) % n);
  }
  function confirmPicker() {
    const P = S.picker;
    if (!P || P.closing) return;
    if (P.i === P.options.length) {       // "Другое"
      P.mode = 'other';
      P.otherField.classList.add('open');
      setTimeout(() => P.input.focus(), 220);
      return;
    }
    chooseClarification(P.options[P.i], P.ul.children[P.i]);
  }
  function submitOther() {
    const P = S.picker;
    const text = P.input.value.trim();
    if (!text) { P.input.focus(); return; }
    chooseClarification(text, P.ul.lastElementChild);
  }
  async function chooseClarification(text, node) {
    const P = S.picker;
    P.closing = true;
    node.classList.add('chosen');                    // chosen option breathes brighter
    [...P.ul.children].forEach((li) => { if (li !== node) li.classList.add('dismissed'); });   // others dissipate
    await sleep(reduced ? 0 : 450);
    const sid = P.sid;
    const run = S.runs[sid];
    if (run) { run.phase = 'wait'; run.clarify = null; }   // before closing, so the dock does not reopen the picker
    await closePicker();
    if (!run || S.runs[sid] !== run) return;
    attachRunView(sid);
    syncDock();
    await execAsk(sid, run, text);
  }
  async function closePicker() {
    const P = S.picker;
    S.picker = null;
    if (!P) return;
    P.root.classList.add('leaving');
    await sleep(reduced ? 0 : 260);
    $('#picker-collapse').classList.add('collapsed');
    await sleep(reduced ? 0 : 460);
    $('#picker-mount').replaceChildren();
  }
  async function cancelPicker() {
    if (!S.picker || S.picker.closing) return;
    const sid = S.picker.sid;
    S.picker.closing = true;
    if (S.runs[sid]) S.runs[sid].phase = 'closing';
    await closePicker();
    retractQuestion(sid, S.runs[sid]);
  }

  /* -------------------------------------------------------- batch check */
  const MAX_CLAIMS = 500;
  const VERDICT_TEXT = { pending: 'Ждёт', yes: 'Да', no: 'Нет', unclear: 'Уточнить', error: 'Ошибка', skipped: 'Не проверено' };

  function inspectClaims(text) {
    const claims = [];
    let problem = '';
    text.split(/\r\n|[\n\r\v\f\x1c-\x1e\u0085\u2028\u2029]/).forEach((raw, i) => {
      const line = raw.replace(/^\s*(?:[-•*–]|\d+[.)])\s+/, '').replace(/\s+/g, ' ').trim();
      if (!line) return;
      const length = Array.from(line).length;
      if (!problem && length > 500) problem = 'Строка ' + (i + 1) + ': ' + length +
        ' символов. Сократите до 500 или разбейте на несколько строк.';
      claims.push(line);
    });
    if (!problem && claims.length > MAX_CLAIMS) problem = 'Разделите список на части до ' + MAX_CLAIMS + ' утверждений.';
    return { claims, problem };
  }
  function retryText(items) {
    return items.filter(i => ['error', 'skipped', 'pending'].includes(i.verdict))
      .map(i => i.claim).join('\n');
  }
  function retryButton(items) {
    const text = retryText(items);
    if (!text) return null;
    const btn = el('button', 'btn btn-soft sm b-retry', 'Вернуть неудачные строки');
    btn.type = 'button';
    btn.onclick = () => {
      if (activeRun()) return toast('Дождитесь завершения проверки.');
      const area = $('#batch-text');
      const original = items.map(i => i.claim).join('\n');
      if (area.value.trim() && inspectClaims(area.value).claims.join('\n') !== original && area.value !== text) {
        area.value += '\n' + text;
      } else area.value = text;
      setMode('check');
      openBatch();
    };
    return btn;
  }
  function batchTitle(n) {
    return `Проверка списка: ${n} ${plural(n, ['утверждение', 'утверждения', 'утверждений'])}`;
  }

  function fillBatchRow(row, it, fresh = false) {
    const status = it.verdict || 'pending';
    row.className = row.className.replace(/\bs-\w+\b/g, '').trim() + ' s-' + status;
    $('.b-label', row).textContent = VERDICT_TEXT[status] || '';
    const body = $('.b-detail-body', row);
    body.replaceChildren();
    if (status === 'yes' && it.quote) {
      const q = el('div', 'b-quote');
      const s = el('span');
      s.textContent = it.quote;
      q.append(s);
      body.append(q);
      revealQuote(q, it, fresh);
      const loc = el('div', 'b-loc');
      const where = el('span');
      where.textContent = it.source_location || '';
      loc.append(where);
      const open = el('button', 'b-open', 'В документе');
      open.type = 'button';
      open.addEventListener('click', (e) => {
        e.stopPropagation();
        const card = row.closest('.msg.batch');
        const id = it.document_id || (card && card.dataset.docid ? +card.dataset.docid : null);
        openViewer(id, it.quote);
      });
      sourcePreview(open, () => it.document_id || Number(row.closest('.msg.batch')?.dataset.docid), it.quote);
      loc.append(open);
      body.append(loc);
    }
    const extra = it.explanation || it.error;
    if (extra) {
      const ex = el('p', 'b-expl');
      ex.textContent = extra;
      body.append(ex);
    }
    if (status === 'no' && it.partial) {
      const n = el('div', 'b-loc');
      n.textContent = 'Проверка шла по наиболее подходящим фрагментам большого документа.';
      body.append(n);
    }
    row.classList.toggle('has-detail', body.childElementCount > 0);
  }
  function batchRowEl(it, delay) {
    const row = el('div', 'b-row s-pending');
    row.style.animationDelay = Math.min(delay, 400) + 'ms';
    row.innerHTML = '<span class="b-n"></span><span class="b-claim"></span>' +
      '<span class="b-chip"><i class="b-dot"></i><span class="b-label"></span></span>' +
      '<div class="b-detail"><div class="b-detail-clip"><div class="b-detail-body"></div></div></div>';
    $('.b-n', row).textContent = it.n;
    $('.b-claim', row).textContent = it.claim;
    fillBatchRow(row, it);
    return row;
  }
  function summaryText(items) {
    const c = { yes: 0, no: 0, unclear: 0, error: 0, skipped: 0, pending: 0 };
    items.forEach((i) => { c[i.verdict || 'pending'] = (c[i.verdict || 'pending'] || 0) + 1; });
    const parts = [`Обработано ${items.length - c.pending - c.skipped} из ${items.length}`, `Успешно ${c.yes + c.no + c.unclear}`];
    if (c.yes) parts.push(`Да ${c.yes}`);
    if (c.no) parts.push(`Нет ${c.no}`);
    if (c.unclear) parts.push(`Уточнить ${c.unclear}`);
    if (c.error) parts.push(`Ошибок ${c.error}`);
    if (c.skipped) parts.push(`Не проверено ${c.skipped}`);
    return parts.join(' · ');
  }
  /* Builds the result card. Used live (rows fill in as results arrive) and for history. */
  function batchCardEl(items, meta = {}) {
    const node = el('article', 'msg a batch');
    if (meta.document_id) node.dataset.docid = meta.document_id;
    if (meta.id) node.dataset.mid = meta.id;
    node.innerHTML = '<div class="b-head"><p class="b-title">Проверка списка</p><p class="b-summary"></p></div>' +
      '<div class="b-rows"></div><p class="b-note" hidden></p>' +
      '<div class="b-foot"><button class="btn btn-soft sm b-export" type="button" data-fmt="docx" disabled>Сохранить в Word</button>' +
      '<button class="btn btn-soft sm b-export" type="button" data-fmt="csv" disabled>Сохранить таблицу (CSV)</button><span class="b-saved"></span></div>' +
      '<div class="b-usage-slot"></div>';
    const rows = $('.b-rows', node);
    const rowEls = items.map((it, i) => {
      const r = batchRowEl(it, i * 30);
      rows.append(r);
      return r;
    });
    const api = {
      node,
      items: items.slice(),
      update(list) {
        list.forEach((it, i) => {
          const prev = api.items[i];
          if (!prev || prev.verdict !== it.verdict) fillBatchRow(rowEls[i], it, true);
          api.items[i] = it;
        });
        $('.b-summary', node).textContent = summaryText(api.items);
      },
      finish(note, m = {}) {
        const saved = $('.b-saved', node);
        const retry = retryButton(api.items);
        if (retry) $('.b-foot', node).prepend(retry);
        node.querySelectorAll('.b-export').forEach((btn) => {
          btn.disabled = false;
          btn.classList.add('show');
          btn.onclick = async () => {
            const docx = btn.dataset.fmt === 'docx';
            const r = docx ? await call('export_docx', api.items, m.document || null) : await call('export_csv', api.items);
            if (r.ok && r.data && !r.data.cancelled) saved.textContent = 'Сохранено: ' + r.data.path;
            else if (!r.ok) saved.textContent = r.error;
            else return;
            saved.classList.add('show');
          };
        });
        if (note) {
          const n = $('.b-note', node);
          n.textContent = note;
          n.hidden = false;
        }
        if (m.document_id) node.dataset.docid = m.document_id;
        if (m.id) node.dataset.mid = m.id;
        const foot = footEl(m, null);
        const slot = $('.b-usage-slot', node);
        slot.replaceChildren();
        if (foot) slot.append(foot);
        const tools = toolsEl({ ...m, kind: 'batch', items: api.items }, null, node);
        if (tools) { tools.style.padding = '0 16px'; slot.append(tools); }
      },
    };
    api.update(items);
    if (meta.kind === 'batch' || meta.items) api.finish(meta.cancelled ? 'Проверка была остановлена.' : meta.note, meta);
    return api;
  }

  function updateBatchCount() {
    const area = $('#batch-text');
    const { claims, problem } = inspectClaims(area.value);
    const n = claims.length;
    area.setAttribute('aria-invalid', String(!!problem));
    const cnt = $('#batch-count');
    cnt.textContent = n
      ? `${n} ${plural(n, ['утверждение', 'утверждения', 'утверждений'])}` + (n > 30 ? ' · проверка займёт несколько минут' : '')
      : 'Впишите утверждения или загрузите файл';
    if (problem) cnt.textContent = problem;
    cnt.classList.toggle('bad', !!problem);
    $('#batch-run').disabled = !n || !!problem;
  }
  function updateBatchProgress(run) {
    const done = run.done || 0;
    $('#batch-progress-text').textContent = `Обработано ${done} из ${run.total}`;
    $('#batch-bar').style.transform = `scaleX(${run.total ? done / run.total : 0})`;
    const stop = $('#batch-stop');
    stop.disabled = !!run.stopping;
    stop.textContent = run.stopping ? 'Останавливаю…' : 'Остановить';
  }
  function openBatch() {
    if (activeRun() || S.mode === 'explain') return;
    clearErrors();
    updateBatchCount();
    S.batchOpen = true;
    syncDock();
    setTimeout(() => $('#batch-text').focus(), 300);
  }
  function closeBatch() {
    if (!S.batchOpen) return;
    S.batchOpen = false;
    syncDock();
  }

  function trackBatch(sid, jobId, claims, items) {
    const run = (S.runs[sid] = { kind: 'batch', jobId, total: claims.length, claims, items, done: 0, timer: null, card: null });
    attachRunView(sid);
    renderSessions();
    syncDock();
    pollBatch(sid, run);
    return run;
  }
  /* A question needs at least one file in an open folder. */
  function needFiles() {
    if (hasVisibleFiles()) return true;
    showBanner(S.folders.some((f) => f.documents.length)
      ? 'Все папки закрыты. Откройте глаз у нужной папки, чтобы можно было искать в её файлах.'
      : S.folders.length ? 'В папках пока нет файлов. Добавьте файлы кнопкой «+» у папки.'
        : 'Сначала создайте папку и добавьте в неё файлы.');
    kbList.querySelectorAll('.kb-eye').forEach((b) => { b.classList.remove('nudge'); void b.offsetWidth; b.classList.add('nudge'); });
    return false;
  }
  async function runBatch() {
    const sid = S.activeId;
    if (!sid || activeRun()) return;
    const text = $('#batch-text').value;
    const { claims, problem } = inspectClaims(text);
    if (!claims.length || problem) return;
    if (!needFiles()) return;
    const r = await call('start_batch', sid, text, askOptions());
    if (!r.ok) {                                  // e.g. no document or no key: show it like any other error
      if (sid === S.activeId) showError(r);
      return;
    }
    S.batchOpen = false;
    if (sid === S.activeId) clearEmptyState();
    const items = claims.map((c, i) => ({ n: i + 1, claim: c, verdict: 'pending' }));
    trackBatch(sid, r.data.job_id, claims, items);
  }
  /* After a restart of the view: pick up a batch that is still running for this session. */
  async function resumeBatch(sid) {
    if (S.runs[sid]) return;
    const r = await call('running_batch', sid);
    if (!r.ok || !r.data || S.runs[sid]) return;
    const st = await call('batch_status', r.data.job_id);
    if (!st.ok || st.data.state !== 'running' || S.runs[sid]) return;
    trackBatch(sid, r.data.job_id, r.data.claims, st.data.items);
  }
  async function pollBatch(sid, run) {
    if (S.runs[sid] !== run) return;
    const r = await call('batch_status', run.jobId);
    if (S.runs[sid] !== run) return;
    if (!r.ok) { await endBatch(sid, run, { state: 'failed', items: run.items, error: r.error }); return; }
    const d = r.data;
    run.items = d.items;
    run.done = d.done;
    const live = sid === S.activeId && run.card && run.card.node.isConnected;
    if (live) {
      run.card.update(d.items);
      updateBatchProgress(run);
      scrollDown();
    }
    if (d.state === 'running') run.timer = setTimeout(() => pollBatch(sid, run), 700);
    else await endBatch(sid, run, d);
  }
  async function endBatch(sid, run, d) {
    clearTimeout(run.timer);
    if (S.runs[sid] === run) delete S.runs[sid];
    const live = sid === S.activeId && run.card && run.card.node.isConnected;
    const worked = d.items.some((i) => i.verdict !== 'pending' && i.verdict !== 'skipped');
    const failedText = d.error || 'Что-то пошло не так. Попробуйте ещё раз.';
    const meta = { document: d.document, document_id: d.document_id, id: d.message_id, reasoning: d.reasoning, usage: d.usage };
    scheduleAbsorb(sid);
    if (sid === S.activeId && d.usage) noteUsage(sid, d.message_id, d.usage, true);
    if (live) {
      if (d.state === 'cancelled') run.card.finish('Проверка была остановлена. Готовые результаты сохранены.', meta);
      else if (d.state === 'failed' && worked) run.card.finish(d.error, meta);
      else if (d.state === 'failed') {                // nothing was checked: remove the empty card, show the reason
        softRemove(run.card.node, 'removing', 300);
        if (run.qNode) softRemove(run.qNode, 'removing', 300);
        showError({ error: failedText, failedItems: d.items, code: /Ключ API/.test(failedText) ? 'invalid_key' : '' });
      } else run.card.finish(null, meta);
    } else if (d.state === 'failed' && !worked) {
      S.notices[sid] = { error: failedText, failedItems: d.items };
    }
    if (!live) S.unread.add(sid);
    if (d.session) patchSession(d.session);
    if (live && d.state === 'done') $('#batch-text').value = '';
    renderSessions();
    syncDock();
    if (live) followExpansion(700);
  }
  async function stopBatch() {
    const run = activeRun();
    if (!run || run.kind !== 'batch') return;
    run.stopping = true;
    updateBatchProgress(run);
    await call('cancel_batch', run.jobId);
  }

  /* ------------------------------------------- knowledge base: folders */
  const kbEl = $('#kb');
  const kbList = $('#kb-list');
  const fmtChars = (n) => (n >= 1e6 ? (n / 1e6).toFixed(1).replace('.', ',') + ' млн' : n >= 1e3 ? Math.round(n / 1e3) + ' тыс.' : String(n));
  const MARK_TITLE = {
    hit: 'Из этого файла взяты отрывки для ответа',
    weak: 'Слабое совпадение: слова есть, но отрывки не вошли в ответ',
    none: 'По этому вопросу в файле ничего нет',
  };
  const MARK_ICON = { hit: 'mkHit', weak: 'mkWeak', none: 'mkNone' };
  const kbOpenMap = (() => { try { return JSON.parse(store.get('nc-kb-open', '{}')) || {}; } catch (e) { return {}; } })();
  const folderExpanded = (f) => (String(f.id) in kbOpenMap ? !!kbOpenMap[f.id] : f.documents.length <= 12);
  function setExpanded(fid, on) { kbOpenMap[fid] = on; store.set('nc-kb-open', JSON.stringify(kbOpenMap)); }
  const hasVisibleFiles = () => S.folders.some((f) => f.visible && f.documents.length);
  const findFolder = (id) => S.folders.find((f) => f.id === id) || null;

  function showBanner(text, severity = 'warn') {
    const b = $('#doc-banner');
    b.classList.remove('show');
    b.classList.toggle('error', severity === 'error');
    void b.offsetWidth;
    $('#doc-banner-text').textContent = text;
    const body = $('.doc-banner-body', b);
    let x = $('.doc-banner-close', b);
    if (!x) {
      x = el('button', 'icon-btn sm doc-banner-close', ICONS.x);
      x.type = 'button';
      x.title = 'Закрыть';
      x.setAttribute('aria-label', 'Закрыть');
      x.addEventListener('click', hideBanner);
      body.append(x);
    }
    b.classList.add('show');
  }
  function hideBanner() { $('#doc-banner').classList.remove('show'); }

  function setLibraryData(d) {
    if (!d) return;
    if (d.folders) S.folders = d.folders;
    if (d.documents) S.documents = d.documents;
  }
  function setLibrary(d) {
    setLibraryData(d);
    renderKb();
  }
  async function loadLibrary() {
    const sid=S.activeId, token=S.switching;
    const r = await call('get_library', sid);
    if (sid!==S.activeId || token!==S.switching) return;
    if (r.ok) { setLibrary(r.data); return; }
    // A failed read used to look like «папок нет»: say what happened and keep the list as it was.
    showToastError(r.error || 'Не удалось загрузить базу знаний.');
    if (!S.folders.length && !$('#kb-list .kb-error')) {
      kbList.insertBefore(el('p', 'kb-hint kb-error', 'Не удалось загрузить базу знаний. Попробуйте ещё раз.'),
        null);
    }
  }
  function markEl(kind) {
    const m = el('span', 'mk mk-' + kind, ICONS[MARK_ICON[kind]]);
    m.title = MARK_TITLE[kind];
    m.setAttribute('role', 'img');
    m.setAttribute('aria-label', MARK_TITLE[kind]);
    return m;
  }

  function fileEl(d) {
    const row = el('div', 'kb-file');
    row.dataset.doc = d.id;
    row.setAttribute('role', 'listitem');
    row.tabIndex = 0;
    row.innerHTML = '<div class="kb-fmain"><div class="kb-fn"></div><div class="kb-fd"></div></div><span class="kb-mk"></span>' +
      `<div class="kb-facts"><button class="icon-btn sm" type="button" data-act="file-edit" aria-label="Описание файла" title="Описание и ключевые слова">${ICONS.edit}</button>` +
      `<button class="icon-btn sm" type="button" data-act="file-del" aria-label="Удалить файл" title="Удалить файл">${ICONS.trash}</button></div>` +
      '<div class="lib-confirm"><span>Удалить?</span><button class="btn btn-del" type="button" data-act="file-del-yes">Да</button><button class="btn btn-soft" type="button" data-act="file-del-no">Нет</button></div>';
    $('.kb-fn', row).textContent = shortName(d.name);
    $('.kb-fn', row).title = d.name + (d.orig_name && d.orig_name !== d.name ? '\nФайл: ' + d.orig_name : '') + (d.warnings && d.warnings.length ? '\n' + d.warnings.join(' ') : '');
    const desc = d.description || d.lead || '';
    const fd = $('.kb-fd', row);
    fd.textContent = desc;
    fd.classList.toggle('ai', d.described === 1);
    const tips = [];
    if (desc) tips.push(desc);              // the visible line is cut at two rows: hover shows all of it
    if (d.keywords) tips.push('Ключевые слова: ' + d.keywords);
    if (tips.length) row.title = tips.join('\n');
    return row;
  }

  const LARGE_FOLDER_THRESHOLD = 24;
  function folderEl(f) {
    const open = folderExpanded(f);
    const box = el('div', 'kb-folder' + (open ? ' open' : '') + (f.visible ? '' : ' closed'));
    box.dataset.fid = f.id;
    box.classList.toggle('kb-large', f.documents.length >= LARGE_FOLDER_THRESHOLD);
    box.setAttribute('role', 'listitem');
    const head = el('div', 'kb-fhead');
    head.tabIndex = 0;
    head.innerHTML = `<span class="kb-fold">${ICONS.chevron}</span><span class="kb-ficon">${folderSvg(dominantExt(f))}</span><span class="kb-fname"></span><span class="kb-fcount"></span><span class="kb-fmk"></span>` +
      `<button class="kb-eye" type="button" data-act="eye" aria-pressed="${f.visible}" aria-label="${f.visible ? 'Модель видит эту папку' : 'Модель не видит эту папку'}" title="${f.visible ? 'Открыт: модель видит эту папку. Нажмите, чтобы скрыть.' : 'Закрыт: модель не видит эту папку. Нажмите, чтобы открыть.'}">${EYE}</button>` +
      `<button class="icon-btn sm" type="button" data-act="add" aria-label="Добавить файлы" title="Добавить файлы в папку">${ICONS.plus}</button>` +
      `<button class="icon-btn sm" type="button" data-act="more" aria-label="Ещё" title="Ещё">${ICONS.dots}</button>` +
      '<div class="lib-confirm"><span>Удалить папку и файлы?</span><button class="btn btn-del" type="button" data-act="folder-del-yes">Да</button><button class="btn btn-soft" type="button" data-act="folder-del-no">Нет</button></div>';
    $('.kb-fname', head).textContent = shortName(f.name);
    $('.kb-fname', head).title = f.name;
    $('.kb-fcount', head).textContent = f.documents.length ? String(f.documents.length) : '';
    box.append(head);
    const files = el('div', 'kb-files');
    if (!f.documents.length) {
      files.append(el('p', 'kb-hint', 'Пусто. Перетащите сюда файлы или нажмите «+».'));
    } else {
      f.documents.forEach((d,i) => {
        const row=fileEl(d);
        if (!box.classList.contains('kb-large')) row.style.setProperty('--file-delay', Math.min(i,8)*24+'ms');
        files.append(row);
      });
    }
    box.append(files);
    return box;
  }

  function refreshEmptyText() {
    const empty = $('#thread .empty-state');
    if (empty) updateGreeting(empty);
  }
  function renderKb() {
    const reposition = window.ncMotion?.beforeList(kbList,'fid');
    kbEl.dataset.state = S.folders.length ? 'list' : 'empty';
    kbList.replaceChildren();
    S.folders.forEach((f) => kbList.append(folderEl(f)));
    reposition?.();
    paintMarks();
    refreshEmptyText();
  }

  /* marks ✓ ~ ✗ next to the files that the last answer looked at */
  const RANK = { hit: 3, weak: 2, none: 1 };
  function folderMark(f) {
    let best = null;
    f.documents.forEach((d) => { const k = S.marks[d.id]; if (k && (!best || RANK[k] > RANK[best])) best = k; });
    return best;
  }
  function paintRowMark(row) {
    if (row.classList.contains('kb-file')) {
      const slot = $('.kb-mk', row);
      const k = S.marks[+row.dataset.doc] || null;
      row.dataset.mark = k || '';
      row.classList.toggle('cited', S.cited === +row.dataset.doc);
      slot.replaceChildren();
      if (k) slot.append(markEl(k));
    } else {                                   // a folder header: summary of its files, shown while it is folded
      const f = findFolder(+row.closest('.kb-folder').dataset.fid);
      const slot = $('.kb-fmk', row);
      const k = f ? folderMark(f) : null;
      row.dataset.mark = k || '';
      slot.replaceChildren();
      if (k) {
        slot.append(markEl(k));
        const n = f.documents.filter((d) => S.marks[d.id] === k).length;
        if (n > 1) slot.append(el('i', null, String(n)));
      }
    }
  }
  function paintFolderSummary(head) {
    if (!head.parentElement.classList.contains('open')) paintRowMark(head);
    else { $('.kb-fmk', head).replaceChildren(); head.dataset.mark = ''; }
  }
  function paintMarks() {
    kbList.querySelectorAll('.kb-file').forEach(paintRowMark);
    kbList.querySelectorAll('.kb-fhead').forEach(paintFolderSummary);
  }
  function marksFromScan(scan) {
    const out = {};
    if (!scan) return out;
    (scan.seen || []).forEach((id) => { out[id] = 'none'; });
    (scan.weak || []).forEach((id) => { out[id] = 'weak'; });
    (scan.hit || []).forEach((id) => { out[id] = 'hit'; });
    return out;
  }
  function citedOf(m) {
    if (!m || !m.document_id) return null;
    if (m.kind === 'explain') return m.cited ? m.document_id : null;
    if (m.kind === 'batch') return null;
    return m.verdict === 'yes' ? m.document_id : null;
  }
  function setMarksFromMessages(messages) {
    clearSourceGlow();
    resetSpend(S.activeId, messages);
    const last = [...messages].reverse().find((m) => m.role === 'assistant' && m.scan);
    S.marks = last ? marksFromScan(last.scan) : {};
    S.cited = last ? citedOf(last) : null;
    paintMarks();
  }

  let glowTimer;
  function clearSourceGlow(){
    clearTimeout(glowTimer);
    kbList.querySelectorAll('.scan-found').forEach(n=>n.classList.remove('scan-found'));
  }
  function showSourceGlow(){
    clearSourceGlow();
    if (reduced || document.documentElement.dataset.motion==='calm') return;
    kbList.querySelectorAll('.kb-file[data-mark="hit"]').forEach(row=>{
      row.closest('.kb-folder')?.classList.add('scan-found');
    });
    glowTimer=setTimeout(clearSourceGlow,1100);
  }
  function onScan(e) {
    const run = S.runs[e.session_id];
    if (run?.kind === 'ask' && run.phase === 'wait') {
      run.scan = {seen:e.seen || [], hit:e.hit || []};
      paintWait(run);
    }
    if (e.session_id !== S.activeId) return;
    S.marks = marksFromScan(e);
    S.cited = null;
    paintMarks();
    showSourceGlow();
  }
  function afterAnswer(d) {
    if (d && d.usage) noteUsage(S.activeId, d.message_id, d.usage, true);
    if (!d || !d.scan) return;
    S.marks = marksFromScan(d.scan);
    S.cited = citedOf(d);
    paintMarks();
  }

  /* ---------------------------------------------------- folder actions */
  let kbMenu = null;
  function closeKbMenu() {
    if (kbMenu) { kbMenu.remove(); kbMenu = null; }
  }
  function openKbMenu(btn, fid) {
    closeKbMenu();
    const f = findFolder(fid);
    if (!f) return;
    const menu = el('div', 'kb-menu');
    menu.setAttribute('role', 'menu');
    const items = [
      ['add', 'Добавить файлы…'],
      ['disk', 'Папка с компьютера…'],
      ['describe', 'Описать файлы (ИИ)'],
      ['rename', 'Переименовать'],
      ['delete', 'Удалить папку'],
    ];
    items.forEach(([act, label]) => {
      const b = el('button', 'kb-menu-item' + (act === 'delete' ? ' danger' : ''), label);
      b.type = 'button';
      b.setAttribute('role', 'menuitem');
      b.addEventListener('click', () => { closeKbMenu(); folderAction(act, fid); });
      menu.append(b);
    });
    const r = btn.getBoundingClientRect();
    const scale = S.scale || 1;
    $('#stage').append(menu);
    // Place the menu next to the button, but keep it fully inside the window: if there is not enough
    // room below, open it upward instead of letting it run off the bottom edge.
    const vw = window.innerWidth / scale;
    const vh = window.innerHeight / scale;
    const rTop = r.top / scale, rBottom = r.bottom / scale, rRight = r.right / scale;
    const h = menu.offsetHeight, w = menu.offsetWidth;
    let top = rBottom + 4;
    if (top + h > vh - 8 && rTop - 4 - h >= 8) top = rTop - 4 - h;
    top = Math.max(8, Math.min(top, vh - 8 - h));
    const left = Math.max(8, Math.min(rRight - w, vw - 8 - w));
    menu.style.top = top + 'px';
    menu.style.left = left + 'px';
    kbMenu = menu;
    const first = menu.querySelector('button');
    if (first) first.focus();
  }
  function folderAction(act, fid) {
    const box = kbList.querySelector(`.kb-folder[data-fid="${fid}"]`);
    if (act === 'add') pickFiles(fid);
    else if (act === 'disk') pickDisk(fid);
    else if (act === 'describe') describeFolder(fid);
    else if (act === 'rename') startFolderRename(box, fid);
    else if (act === 'delete' && box) $('.kb-fhead', box).classList.add('confirming');
  }
  function startFolderRename(box, fid) {
    const f = findFolder(fid);
    if (!box || !f) return;
    const name = $('.kb-fname', box);
    const input = el('input', 'kb-name-input');
    input.type = 'text';
    input.value = f.name;
    input.maxLength = 60;
    input.setAttribute('aria-label', 'Название папки');
    name.replaceWith(input);
    input.focus();
    input.select();
    let done = false;
    const finish = async (save) => {
      if (done) return;
      done = true;
      const v = input.value.trim();
      if (save && v && v !== f.name) {
        const r = await call('rename_folder', fid, v, S.activeId);
        if (!r.ok) showBanner(r.error); else setLibrary(r.data);
      } else renderKb();
    };
    input.addEventListener('keydown', (e) => {
      if (e.key === 'Enter') { e.preventDefault(); finish(true); }
      else if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); finish(false); }
    });
    input.addEventListener('blur', () => finish(true));
  }
  function startNewFolder() {
    if (kbList.querySelector('.kb-new-folder')) return;
    kbEl.dataset.state = 'list';
    const row = el('div', 'kb-folder kb-new-folder open');
    row.innerHTML = `<div class="kb-fhead"><span class="kb-fold">${ICONS.folder}</span></div>`;
    const input = el('input', 'kb-name-input');
    input.type = 'text';
    input.placeholder = 'Название папки';
    input.maxLength = 60;
    input.setAttribute('aria-label', 'Название новой папки');
    $('.kb-fhead', row).append(input);
    kbList.prepend(row);
    input.focus();
    let done = false;
    const finish = async (save) => {
      if (done) return;
      done = true;
      const v = input.value.trim();
      row.remove();
      if (!save || !v) { renderKb(); return; }
      const r = await call('create_folder', v, S.activeId);
      if (!r.ok) { showBanner(r.error); renderKb(); return; }
      setExpanded(r.data.folder.id, true);
      setLibrary(r.data);
      hideBanner();
    };
    input.addEventListener('keydown', (e) => {
      if (e.key === 'Enter') { e.preventDefault(); finish(true); }
      else if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); finish(false); }
    });
    input.addEventListener('blur', () => finish(true));
  }
  const eyeWant = new Map();                          // fid -> the visibility the user last asked for
  const eyeBusy = new Set();                          // folders with a request in flight
  function applyEye(fid, visible) {                   // in-place: no list rebuild, so nothing re-animates
    eyeWant.set(fid, visible);
    const box = kbList.querySelector(`.kb-folder[data-fid="${fid}"]`);
    const eyeBtn = box && $('.kb-eye', box);
    if (eyeBtn) {
      eyeBtn.setAttribute('aria-pressed', String(visible));
      eyeBtn.setAttribute('aria-label', visible ? 'Модель видит эту папку' : 'Модель не видит эту папку');
      eyeBtn.title = visible ? 'Открыт: модель видит эту папку. Нажмите, чтобы скрыть.'
                             : 'Закрыт: модель не видит эту папку. Нажмите, чтобы открыть.';
    }
    if (box) box.classList.toggle('closed', !visible);
    const f = findFolder(fid);
    if (f) f.visible = visible;
  }
  async function toggleEye(fid) {
    const f = findFolder(fid);
    if (!f) return;
    applyEye(fid, !f.visible);                        // the lid moves at once, the list is left as it is
    if (eyeBusy.has(fid)) return;                     // a request is already running and will send the latest wish
    eyeBusy.add(fid);
    try {
      while (true) {
        const want = eyeWant.get(fid);
        const r = await call('set_folder_visible', S.activeId, fid, want);
        if (!r.ok) { applyEye(fid, !want); showBanner(r.error); break; }
        setLibraryData(r.data);
        if (eyeWant.get(fid) === want) {
          applyEye(fid, want);
          toast(want ? 'Модель видит папку' : 'Папка скрыта от модели');
          break;
        }
      }
    } finally {
      eyeBusy.delete(fid);
    }
    S.marks = {}; S.cited = null;
    paintMarks();
    refreshEmptyText();                               // only the wording that depends on visibility changes
    hideBanner();
  }
  async function deleteFolder(fid) {
    const r = await call('delete_folder', fid, S.activeId);
    if (!r.ok) return showBanner(r.error);
    setLibrary(r.data);
  }
  async function deleteFile(id) {
    const r = await call('remove_document', id);
    if (!r.ok) return showBanner(r.error);
    S.sessions = r.data.sessions;
    S.documents = r.data.documents;
    renderSessions();
    await loadLibrary();
  }
  function openFileEditor(row) {
    const id = +row.dataset.doc;
    const d = S.documents.find((x) => x.id === id);
    if (!d) return;
    const old = row.nextElementSibling;
    if (old && old.classList.contains('kb-editor')) { old.remove(); return; }
    const ed = el('div', 'kb-editor', '<label>Описание<input class="kb-ed-desc" type="text" maxlength="400" aria-label="Описание файла"></label>' +
      '<label>Ключевые слова<input class="kb-ed-kw" type="text" maxlength="300" aria-label="Ключевые слова"></label>' +
      '<div class="kb-ed-actions"><button class="btn btn-primary sm" type="button" data-act="ed-save">Сохранить</button><button class="btn btn-soft sm" type="button" data-act="ed-cancel">Отмена</button></div>');
    $('.kb-ed-desc', ed).value = d.description || '';
    $('.kb-ed-kw', ed).value = d.keywords || '';
    row.after(ed);
    $('.kb-ed-desc', ed).focus();
    ed.addEventListener('click', async (e) => {
      const act = e.target.closest('[data-act]');
      if (!act) return;
      if (act.dataset.act === 'ed-cancel') { ed.remove(); return; }
      const r = await call('set_document_meta', id, $('.kb-ed-desc', ed).value, $('.kb-ed-kw', ed).value, S.activeId);
      if (!r.ok) return showBanner(r.error);
      setLibrary(r.data);
    });
    ed.addEventListener('keydown', (e) => { if (e.key === 'Escape') { e.stopPropagation(); ed.remove(); } });
  }

  /* ------------------------------------------------ importing files */
  const progress = $('#kb-progress');
  let busy = false;
  function showProgress(text, value, cancel) {
    progress.hidden = false;
    $('#kb-progress-text').textContent = text + (value < 1 ? ' · ' + Math.floor(value * 100) + '%' : '');
    progress.classList.toggle('import-complete',value>=1);
    const bar = $('#progress-bar');
    bar.dataset.v = String(value);
    bar.style.transform = `scaleX(${Math.max(0.02, Math.min(1, value))})`;
    const c = $('#kb-progress-cancel');
    c.hidden = !cancel;
    c.onclick = cancel || null;
    if (cancel) c.textContent = 'Остановить';
  }
  let dropProgress = null;
  function hideProgress() { progress.hidden = true; dropProgress=null; }
  function importFeedback({failed = [], duplicates = [], warnings = []}) {
    const n = failed.length;
    const duplicate = duplicates.length === 1 ? 'Файл уже есть' : 'Уже есть файлов: ' + duplicates.length;
    if (!n && !duplicates.length && !warnings.length) return hideBanner();
    showBanner(n ? 'Не удалось добавить ' + n + ' ' + plural(n, ['файл', 'файла', 'файлов'])
      : duplicates.length ? duplicate : 'Есть предупреждения PDF');
    const details = $('#import-info');
    $('pre', details).textContent = [
      ...failed.map(f => f.name + ': ' + f.error),
      ...duplicates.map(name => 'Файл уже есть: ' + name),
      ...warnings.map(f => f.name + ': ' + f.warning)
    ].join('\n');
    const link = el('button', 'flow-link', 'Подробности');
    link.type = 'button';
    link.onclick = () => details.showModal();
    $('#doc-banner-text').append(link);
  }

  function recordImport(res, name, report) {
    if (!res.ok) return report.failed.push({ name, error: res.error });
    setLibrary(res.data);
    if (res.data.duplicate) report.duplicates.push(name);
    else report.added++;
    for (const warning of res.data.document?.warnings || []) report.warnings.push({name, warning});
  }
  function folderReceived(id) {
    const box=kbList.querySelector('[data-fid="'+Number(id)+'"]');
    const icon = box && $('.kb-ficon', box);
    if (!icon) return;
    const leaf = leafIcon();
    icon.append(leaf);
    feedback(leaf, [{transform:'translate(8px,-12px)'},{transform:'translateY(3px) scale(.5)'}], 420);
    setTimeout(() => leaf.remove(), 650);
  }
  async function pollImport(jobId) {
    for (;;) {
      const r = await call('import_status', jobId, S.activeId);
      if (!r.ok) { showBanner(r.error); break; }
      const d = r.data;
      if (d.state === 'running') {
        showProgress(`Добавляю ${Math.min(d.done + 1, d.total)} из ${d.total}${d.current ? ': ' + d.current : ''}`, d.total ? (d.done + (d.partial || 0)) / d.total : 0);
        await sleep(350);
        continue;
      }
      showProgress(`Добавлено файлов: ${d.added} из ${d.total}`, 1);
      setLibrary(d);
      if (d.folder_id) setExpanded(d.folder_id, d.added <= 12);
      renderKb();
      if (d.added) folderReceived(d.folder_id);
      importFeedback(d);
      await sleep(900);
      break;
    }
    hideProgress();
  }
  async function guardBusy(fn) {
    if (busy) return showBanner('Файлы ещё добавляются. Дождитесь окончания.');
    busy = true;
    hideBanner();
    try { await fn(); } finally { busy = false; }
  }
  function pickFiles(fid) {
    return guardBusy(async () => {
      const r = await call('pick_files', fid, S.activeId);
      if (!r.ok) return showBanner(r.error);
      if (r.data.cancelled) return;
      await pollImport(r.data.job_id);
    });
  }
  function pickDisk(fid) {
    return guardBusy(async () => {
      const r = await call('pick_disk_folder', fid || null, S.activeId);
      if (!r.ok) return showBanner(r.error);
      if (r.data.cancelled) return;
      await pollImport(r.data.job_id);
    });
  }
  function toBase64(buf) {
    let bin = '';
    const bytes = new Uint8Array(buf);
    for (let i = 0; i < bytes.length; i += 0x8000) bin += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
    return btoa(bin);
  }
  function dropFiles(files, fid) {
    return guardBusy(async () => {
      const list = [...files];
      const ok = list.filter((f) => /\.(txt|docx|pdf)$/i.test(f.name));
      const failed = list.filter((f) => !ok.includes(f)).map((f) => ({ name: f.name, error: 'Поддерживаются только .txt, .docx и .pdf.' }));
      const report = {added: 0, failed, duplicates: [], warnings: []};
      for (let i = 0; i < ok.length; i++) {
        const file = ok[i];
        dropProgress = {i,total:ok.length,sid:S.activeId,name:file.name,label:`Добавляю ${i + 1} из ${ok.length}: ${file.name}`};
        showProgress(dropProgress.label,i/ok.length);
        let res;
        try {
          res = file.pywebviewFullPath
            ? await call('load_document_path', file.pywebviewFullPath, fid, S.activeId)
            : await call('load_document_bytes', file.name, toBase64(await file.arrayBuffer()), fid, S.activeId);
        } catch (e) {
          res = { ok: false, error: 'Не удалось прочитать файл.' };
        }
        recordImport(res, file.name, report);
      }
      dropProgress=null;
      const {added} = report;
      showProgress(`Добавлено файлов: ${added} из ${list.length}`, 1);
      setExpanded(fid, added <= 12);
      renderKb();
      if (added) folderReceived(fid);
      importFeedback(report);
      await sleep(700);
      hideProgress();
    });
  }

  function readEntry(entry, prefix) {
    return new Promise((resolve) => {
      if (entry.isFile) {
        entry.file((f) => resolve([{ file: f, relPath: prefix + f.name }]), () => resolve([]));
      } else if (entry.isDirectory) {
        const reader = entry.createReader();
        const acc = [];
        const more = () => reader.readEntries((batch) => {
          if (!batch.length) {
            Promise.all(acc.map((en) => readEntry(en, prefix + entry.name + "/"))).then((r) => resolve(r.flat()));
            return;
          }
          acc.push(...batch);
          more();
        }, () => resolve([]));
        more();
      } else {
        resolve([]);
      }
    });
  }
  function dropEntries(entries, fid) {
    return guardBusy(async () => {
      const ok = entries.filter((e) => /\.(txt|docx|pdf)$/i.test(e.file.name));
      const failed = entries.filter((e) => !ok.includes(e)).map((e) => ({ name: e.relPath, error: 'Поддерживаются только .txt, .docx и .pdf.' }));
      let folderId = fid;
      if (folderId === null) {
        const top = (entries[0] && entries[0].relPath ? entries[0].relPath.split('/')[0] : '') || 'Импорт';
        const r = await call('ensure_folder', top, S.activeId);
        if (!r.ok) return showBanner(r.error);
        folderId = r.data.folder_id;
        setLibrary(r.data);
      }
      const report = {added: 0, failed, duplicates: [], warnings: []};
      for (let i = 0; i < ok.length; i++) {
        const e = ok[i];
        dropProgress = {i,total:ok.length,sid:S.activeId,name:e.file.name,label:`Добавляю ${i + 1} из ${ok.length}: ${e.relPath}`};
        showProgress(dropProgress.label,i/ok.length);
        let res;
        try {
          res = await call('load_document_bytes', e.file.name, toBase64(await e.file.arrayBuffer()), folderId, S.activeId);
        } catch (err) {
          res = { ok: false, error: 'Не удалось прочитать файл.' };
        }
        recordImport(res, e.relPath, report);
      }
      dropProgress=null;
      const {added} = report;
      showProgress(`Добавлено файлов: ${added} из ${entries.length}`, 1);
      setExpanded(folderId, added <= 12);
      renderKb();
      if (added) folderReceived(folderId);
      importFeedback(report);
      await sleep(700);
      hideProgress();
    });
  }
  async function describeFolder(fid) {
    const f = findFolder(fid);
    if (!f) return;
    const pending = f.documents.filter((d) => d.described === 0).length;
    if (!f.documents.length) return showBanner('В папке нет файлов.');
    if (!pending) return showBanner('У всех файлов в этой папке уже есть описание.');
    await guardBusy(async () => {
      const r = await call('describe_folder', fid, S.activeId, askOptions(false));
      if (!r.ok) return showBanner(r.error);
      const job = r.data.job_id;
      const stop = () => call('cancel_describe', job);
      for (;;) {
        const s = await call('describe_status', job, S.activeId);
        if (!s.ok) { showBanner(s.error); break; }
        const d = s.data;
        if (d.state === 'running') {
          showProgress(`Описываю файлы: ${d.done} из ${d.total}`, d.total ? d.done / d.total : 0, stop);
          await sleep(500);
          continue;
        }
        setLibrary(d);
        showProgress(`Описано файлов: ${d.added} из ${d.total}`, 1);
        if (d.stopped) showBanner(d.stopped);
        else if (d.failed) showBanner(`Не удалось описать ${d.failed} ${plural(d.failed, ['файл', 'файла', 'файлов'])}. Их можно описать вручную.`);
        await sleep(900);
        break;
      }
      hideProgress();
    });
  }

  function bindKb() {
    $('#kb-new').addEventListener('click', startNewFolder);
    $('#kb-disk').addEventListener('click', () => pickDisk(null));
    $('#kb-empty').addEventListener('click', startNewFolder);
    kbList.addEventListener('click', (e) => {
      const act = e.target.closest('[data-act]');
      const box = e.target.closest('.kb-folder');
      if (!box || box.classList.contains('kb-new-folder')) return;
      const fid = +box.dataset.fid;
      const row = e.target.closest('.kb-file');
      if (act) {
        e.stopPropagation();
        switch (act.dataset.act) {
          case 'eye': toggleEye(fid); break;
          case 'add': pickFiles(fid); break;
          case 'more': openKbMenu(act, fid); break;
          case 'folder-del-yes': deleteFolder(fid); break;
          case 'folder-del-no': $('.kb-fhead', box).classList.remove('confirming'); break;
          case 'file-edit': openFileEditor(row); break;
          case 'file-del': row.classList.add('confirming'); break;
          case 'file-del-no': row.classList.remove('confirming'); break;
          case 'file-del-yes': deleteFile(+row.dataset.doc); break;
          default: break;
        }
        return;
      }
      if (e.target.closest('.kb-editor')) return;
      if (row) { openViewer(+row.dataset.doc, null); return; }
      if (e.target.closest('.kb-fhead')) {
        const on = !box.classList.contains('open');
        const files = $('.kb-files', box);
        const motion = document.documentElement.dataset.motion === 'normal' && !motionPref.matches && files.animate;
        const height = motion ? files.getBoundingClientRect().height / zoomK(box) : 0;
        const opacity = height ? getComputedStyle(files).opacity : 0;
        files._foldMotion?.cancel();
        files._foldMotion = null;
        box.classList.remove('animate');
        box.classList.toggle('open', on);
        box.classList.toggle('kb-closing', !on && !!motion);
        files.inert = !on;
        if (motion) {
          const end = on ? files.offsetHeight : 0;
          const fold = files.animate([
            {height:height+'px',opacity,overflow:'hidden'},
            {height:end+'px',opacity:on?1:0,overflow:'hidden'}
          ],{duration:280,easing:'cubic-bezier(.22,.7,.25,1)',id:'nc-feedback'});
          files._foldMotion = fold;
          const done = () => {
            if (files._foldMotion !== fold) return;
            files._foldMotion = null;
            box.classList.remove('kb-closing');
          };
          fold.finished.then(done,done);
        }
        setExpanded(fid, on);
        // File marks haven't changed; update just this folder's folded summary.
        paintFolderSummary($('.kb-fhead', box));
      }
    });
    kbList.addEventListener('keydown', (e) => {
      if (e.key !== 'Enter' && e.key !== ' ') return;
      if (e.target.closest('button, input')) return;
      const row = e.target.closest('.kb-file');
      const head = e.target.closest('.kb-fhead');
      if (row && e.target === row) { e.preventDefault(); openViewer(+row.dataset.doc, null); }
      else if (head && e.target === head) { e.preventDefault(); head.click(); }
    });
    document.addEventListener('click', (e) => { if (kbMenu && !kbMenu.contains(e.target) && !e.target.closest('[data-act="more"]')) closeKbMenu(); });
    let depth = 0;
    let over = null;
    const clearOver = () => { if (over) over.classList.remove('drop-over'); over = null; };
    window.addEventListener('dragenter', (e) => { e.preventDefault(); depth++; document.body.classList.add('dragging'); });
    window.addEventListener('dragleave', () => { depth = Math.max(0, depth - 1); if (!depth) { document.body.classList.remove('dragging'); clearOver(); } });
    window.addEventListener('dragover', (e) => {
      e.preventDefault();
      const box = e.target.closest && e.target.closest('.kb-folder:not(.kb-new-folder)');
      if (box !== over) { clearOver(); over = box; if (over) over.classList.add('drop-over'); }
    });
    window.addEventListener('drop', (e) => {
      e.preventDefault();
      depth = 0;
      document.body.classList.remove('dragging');
      const box = e.target.closest && e.target.closest('.kb-folder:not(.kb-new-folder)');
      clearOver();
      let fid = box ? +box.dataset.fid : null;
      const dt = e.dataTransfer;
      const roots = dt && dt.items
        ? [...dt.items].filter((it) => it.kind === 'file')
            .map((it) => it.webkitGetAsEntry && it.webkitGetAsEntry()).filter(Boolean)
        : [];
      if (roots.some((en) => en.isDirectory)) {      // a dropped folder: all its files into one folder
        Promise.all(roots.map((en) => readEntry(en, ''))).then((groups) => {
          const items = groups.flat();
          if (items.length) dropEntries(items, fid);
        });
        return;
      }
      const files = dt && dt.files;
      if (!files || !files.length) return;
      if (fid === null && S.folders.length === 1) fid = S.folders[0].id;
      if (fid === null) {
        showBanner(S.folders.length ? 'Перетащите файлы прямо на нужную папку в списке слева.' : 'Сначала создайте папку, потом перетащите файлы на неё.');
        return;
      }
      dropFiles(files, fid);
    });
  }

  /* ------------------------------------------------- document viewer */
  const V = { docId: null, start: 0, end: 0, total: 0, opener: null };
  function viewerOpen() { return $('#viewer').classList.contains('open'); }
  /* ------------------------------------------------ the document viewer reads like text (v1.7)
     Text taken from a PDF arrives hard-wrapped at the width of the page, with big empty gaps. Here it is put back
     together: the lines of one paragraph are joined, bullets become a list, a short line standing alone becomes a
     heading and the gaps disappear. The highlighted quote still lands on the right words, because every piece
     remembers where it was in the original text. Font size is adjustable and a thin line shows the reading progress. */
  const V_BULLET = /^\s*(?:[●•▪◦■□◆◇▸▹►·*]|[-–—]|\d{1,2}[.)])\s+/;
  const V_SIZES = [14, 15, 16, 17.5, 19, 21];
  const vSize = () => { const n = parseFloat(store.get('nc-v-size', '')); return V_SIZES.includes(n) ? n : 16; };
  function reflowChunk(text) {
    text = String(text || '');
    const lines = [];
    let pos = 0;
    text.split('\n').forEach((raw) => {
      const t = raw.replace(/\r$/, '');
      lines.push({ s: pos, e: pos + t.length, t });
      pos += raw.length + 1;
    });
    const lens = lines.map((l) => l.t.trim().length).filter(Boolean).sort((a, b) => a - b);
    const typical = lens.length ? lens[Math.min(lens.length - 1, Math.floor(lens.length * 0.8))] : 0;
    const blocks = [];
    let cur = null, afterBlank = true;
    lines.forEach((ln) => {
      const t = ln.t.trim();
      if (!t) { if (cur) cur.blankAfter = true; cur = null; afterBlank = true; return; }
      const lead = ln.t.length - ln.t.trimStart().length, bullet = V_BULLET.exec(ln.t);
      const s = ln.s + (bullet ? bullet[0].length : lead), e = ln.e - (ln.t.length - ln.t.trimEnd().length);
      if (cur && !bullet) {
        const prev = cur.parts[cur.parts.length - 1], pt = text.slice(prev.s, prev.e);
        const full = pt.length >= typical * 0.72;                       // the previous line ran to the edge of the page
        const goesOn = /^[a-zа-яё0-9(«"]/.test(t) && !/[.!?…:;]$/.test(pt);
        if (full || goesOn) {
          const dash = /[A-Za-zА-Яа-яЁё]-$/.test(pt) && /^[a-zа-яё]/.test(t);   // a word broken by a hyphen: glued back
          if (dash) prev.e -= 1;
          cur.parts.push({ s, e, glue: dash });
          return;
        }
      }
      cur = { type: bullet ? 'li' : 'p', parts: [{ s, e }], lone: afterBlank };
      blocks.push(cur);
      afterBlank = false;
    });
    if (cur) cur.blankAfter = true;
    blocks.forEach((b) => {
      if (b.type !== 'p' || b.parts.length !== 1 || !b.lone || !b.blankAfter) return;
      const t = text.slice(b.parts[0].s, b.parts[0].e);
      if (t.length <= 70 && !/[.!?…,;:]$/.test(t) && t.split(/\s+/).length <= 9 && /^[A-ZА-ЯЁ0-9«"]/.test(t)) b.type = 'h';
    });
    return blocks;
  }
  function appendRanged(parent, text, from, to, ranges) {              // text[from:to] with the highlighted ranges as <mark>
    let pos = from;
    (ranges || []).forEach(([a, b]) => {
      const s = Math.max(a, from), e = Math.min(b, to);
      if (e <= s) return;
      if (s > pos) parent.append(document.createTextNode(text.slice(pos, s)));
      const mk = document.createElement('mark');
      mk.textContent = text.slice(s, e);
      parent.append(mk);
      pos = e;
    });
    if (pos < to) parent.append(document.createTextNode(text.slice(pos, to)));
  }
  function renderBlocks(host, text, ranges) {
    const blocks = reflowChunk(text);
    if (!blocks.length) { host.textContent = text; return; }
    let list = null;
    blocks.forEach((b) => {
      let node;
      if (b.type === 'li') {
        if (!list) { list = el('ul', 'v-list'); host.append(list); }
        node = el('li');
        list.append(node);
      } else {
        list = null;
        node = el(b.type === 'h' ? 'h4' : 'p', b.type === 'h' ? 'v-h' : 'v-p');
        host.append(node);
      }
      b.parts.forEach((p, i) => {
        if (i && !p.glue) {                                           // the line break turns into a space (inside a highlight too)
          const brk = b.parts[i - 1].e;
          if ((ranges || []).some(([a, z]) => a <= brk && brk < z)) { const mk = document.createElement('mark'); mk.textContent = ' '; node.append(mk); }
          else node.append(document.createTextNode(' '));
        }
        appendRanged(node, text, p.s, p.e, ranges);
      });
    });
  }
  function chunkEl(c, hl, n) {
    const box = el('article', 'v-chunk' + (hl ? ' target' : ''));
    box.dataset.i = c.i;
    box.style.setProperty('--i', String(Math.min(8, n || 0)));
    const label = el('span', 'v-label', ICONS.page + '<b></b>');
    $('b', label).textContent = c.label;
    const num = el('span', 'v-num');
    num.textContent = '№ ' + (c.i + 1);
    const copy = el('button', 'v-copy', ICONS.copy);
    copy.type = 'button';
    copy.title = 'Скопировать фрагмент';
    copy.setAttribute('aria-label', 'Скопировать фрагмент');
    copy.addEventListener('click', async () => {
      if (!await copyText(c.text)) return toast('Не удалось скопировать. Попробуйте ещё раз.');
      copy.classList.add('done');
      copy.innerHTML = ICONS.check || ICONS.copy;
      setTimeout(() => { copy.classList.remove('done'); copy.innerHTML = ICONS.copy; }, 1400);
    });
    const meta = el('header', 'v-meta');
    meta.append(label, num, copy);
    const text = el('div', 'v-text');
    renderBlocks(text, c.text, hl && hl.ranges ? hl.ranges : []);
    box.append(meta, text);
    return box;
  }
  function vApplySize() { $('#viewer').style.setProperty('--v-size', vSize() + 'px'); }
  function vStep(dir) {
    const i = V_SIZES.indexOf(vSize()), n = V_SIZES[Math.max(0, Math.min(V_SIZES.length - 1, i + dir))];
    store.set('nc-v-size', String(n));
    vApplySize();
  }
  function ensureViewerTools() {
    const head = $('.viewer-head');
    if (!head || $('.v-tools', head)) return;
    const tools = el('div', 'v-tools');
    [['A−', 'Мельче шрифт', -1], ['A+', 'Крупнее шрифт', 1]].forEach(([txt, title, dir]) => {
      const b = el('button', 'v-tool', txt);
      b.type = 'button';
      b.title = title;
      b.setAttribute('aria-label', title);
      b.addEventListener('click', () => vStep(dir));
      tools.append(b);
    });
    $('#viewer-close').before(tools);
    const bar = el('div', 'v-progress', '<i></i>');
    head.after(bar);
    const body = $('#viewer-body');
    let queued = false;
    body.addEventListener('scroll', () => {
      if (queued) return;
      queued = true;
      requestAnimationFrame(() => {
        queued = false;
        const max = body.scrollHeight - body.clientHeight;
        bar.style.setProperty('--vp', (max > 0 ? Math.min(100, Math.max(0, (100 * body.scrollTop) / max)) : 0).toFixed(1) + '%');
      });
    });
  }
  function moreBtn(label, handler) {
    const b = el('button', 'btn btn-soft sm v-more', label);
    b.type = 'button';
    b.addEventListener('click', handler);
    return b;
  }
  function renderViewerEdges() {
    const body = $('#viewer-body');
    body.querySelectorAll('.v-more').forEach((n) => n.remove());
    if (V.start > 0) body.prepend(moreBtn('Показать предыдущие фрагменты', () => viewerMore(-1)));
    if (V.end < V.total) body.append(moreBtn('Показать следующие фрагменты', () => viewerMore(1)));
    $('#viewer-info').textContent = `Фрагменты ${V.start + 1}–${V.end} из ${V.total}`;
  }
  async function viewerMore(dir) {
    const body = $('#viewer-body');
    const step = 10;
    if (dir < 0) {
      const from = Math.max(0, V.start - step);
      const r = await call('document_view', V.docId, null, from, V.start - from);
      if (!r.ok) return toast(r.error);
      const prevH = body.scrollHeight;
      const first = $('.v-chunk', body);
      r.data.chunks.forEach((c, n) => body.insertBefore(chunkEl(c, null, n), first));
      V.start = r.data.start;
      renderViewerEdges();
      body.scrollTop += body.scrollHeight - prevH;
    } else {
      const r = await call('document_view', V.docId, null, V.end, step);
      if (!r.ok) return toast(r.error);
      r.data.chunks.forEach((c, n) => body.append(chunkEl(c, null, n)));
      V.end = r.data.end;
      renderViewerEdges();
    }
  }
  let viewRequest = 0;
  async function openViewer(docId, quote, resumeIndex=null) {
    const request = ++viewRequest;
    if (!docId) return toast('Документ не найден в библиотеке.');
    const r = resumeIndex == null ? await call('document_view',docId,quote || null)
      : await call('document_view',docId,null,Math.max(0,resumeIndex-4),12);
    if (request!==viewRequest) return;
    if (!r.ok) return toast(r.error);
    const d = r.data;
    V.docId = docId; V.start = d.start; V.end = d.end; V.total = d.total;
    V.opener = document.activeElement;
    $('#viewer-name').textContent = d.name;
    ensureViewerTools();
    vApplySize();
    const body = $('#viewer-body');
    body.replaceChildren();
    $('.v-progress')?.style.setProperty('--vp', '0%');
    d.chunks.forEach((c, n) => body.append(chunkEl(c, d.highlight && d.highlight.chunk === c.i ? d.highlight : null, n)));
    renderViewerEdges();
    const v = $('#viewer');
    v.classList.add('open');
    v.setAttribute('aria-hidden', 'false');
    setTimeout(() => {
      if (request!==viewRequest || !viewerOpen()) return;
      const target = resumeIndex == null ? $('.v-chunk.target', body) : body.querySelector('[data-i="'+Number(resumeIndex)+'"]');
      if (target) {
        const mk = $('mark', target);
        (mk || target).scrollIntoView({ block: 'center', behavior: 'auto' });
      } else if (quote) {
        toast('Точное место не найдено: показано начало документа.');
      }
    }, 120);
  }
  function expandViewer(on) {
    $('#viewer').classList.toggle('expanded', on);
    $('#viewer-expand').textContent = on ? 'Свернуть' : 'На весь экран';
  }
  function closeViewer() {
    expandViewer(false);
    ++viewRequest;
    const v = $('#viewer');
    v.classList.remove('open');
    v.setAttribute('aria-hidden', 'true');
    if (V.opener && V.opener.focus) { try { V.opener.focus(); } catch (e) { /* element is gone */ } }
  }

  /* ----------------------------------- side panel: search, bookmarks, stats */
  const sidePanel = $('#side');
  function sideOpen() { return sidePanel.classList.contains('open'); }
  function closeSide() {
    const wasOpen = sidePanel.classList.contains('open');
    S.side = null;
    sidePanel.classList.remove('open');
    sidePanel.setAttribute('aria-hidden', 'true');
    $('#btn-tags').classList.remove('on');
    if (!settingsPanel.classList.contains('open')) $('#scrim').classList.remove('on');
    if (wasOpen) focusBack(S.sideOpener);
  }
  function openSide(mode) {
    if (S.picker) return;
    if (settingsPanel.classList.contains('open')) closeSettings();
    if (sideOpen() && S.side === mode) return;
    S.sideOpener = document.activeElement;
    sidePanel.classList.remove("chart-wide");
    S.side = mode;
    const body = $('#side-body');
    body.replaceChildren();
    body.scrollTop=0;
    $('#side-title').textContent = { search: 'Поиск по истории', marks: 'Закладки', stats: 'Статистика', export: 'Сохранить сессию', tags: 'Теги и подборки' }[mode];
    $('#scrim').classList.add('on');
    sidePanel.classList.add('open');
    sidePanel.setAttribute('aria-hidden', 'false');
    $('#btn-tags').classList.toggle('on', mode === 'tags');
    ({ search: buildSearch, marks: buildMarks, stats: buildStats, export: buildExport, tags: buildTags }[mode])(body);
  }
  function emptyNote(text) { return el('p', 'empty-note', text); }
  function highlightIn(node, text, words) {
    // marks every query word inside the snippet, without innerHTML
    const low = text.toLowerCase();
    const spots = [];
    words.forEach((w) => { let at = low.indexOf(w); while (at >= 0 && w) { spots.push([at, at + w.length]); at = low.indexOf(w, at + w.length); } });
    spots.sort((a, b) => a[0] - b[0]);
    let pos = 0;
    spots.forEach(([a, b]) => {
      if (a < pos) return;
      node.append(document.createTextNode(text.slice(pos, a)));
      const mk = document.createElement('mark');
      mk.textContent = text.slice(a, b);
      node.append(mk);
      pos = b;
    });
    node.append(document.createTextNode(text.slice(pos)));
  }
  async function goToMessage(sid, mid) {
    closeSide();
    if (sid !== S.activeId) await selectSession(sid, { force: true });
    setTimeout(() => {
      const node = document.querySelector(`#thread [data-mid="${mid}"]`);
      if (!node) return;
      node.scrollIntoView({ block: 'center', behavior: reduced ? 'auto' : 'smooth' });
      node.classList.remove('flash'); void node.offsetWidth; node.classList.add('flash');
    }, sid === S.activeId ? 80 : 450);
  }
  function buildSearch(body) {
    const field = el('div', 'field search-field', '<input type="text" placeholder="Слово или фраза из вопросов, ответов, цитат, заметок" aria-label="Поиск" autocomplete="off" spellcheck="false">');
    const results = el('div', 'results');
    body.append(field, results);
    const input = $('input', field);
    results.append(emptyNote('Введите слово. Ищем во всех сессиях сразу.'));
    const status = extraSearch(field, input);
    let timer = null, seq = 0;
    input.addEventListener('input', () => {
      clearTimeout(timer);
      const my = ++seq, q = input.value.trim();
      status.textContent = q ? 'Ищу…' : '';
      results.replaceChildren();
      if (!q) { results.append(emptyNote('Введите слово. Ищем во всех сессиях сразу.')); return; }
      timer = setTimeout(async () => {
        const r = await call('search_history', q);
        if (my !== seq || !field.isConnected) return;
        status.textContent = r.ok && r.data.length ? 'Найдено: ' + r.data.length : '';
        results.replaceChildren();
        if (!r.ok) { results.append(emptyNote(r.error)); return; }
        if (!r.data.length) { results.append(emptyNote('Ничего не найдено.')); return; }
        const words = q.toLowerCase().split(/\s+/).filter(Boolean);
        r.data.forEach((h) => {
          const b = el('button', 'hit', '<div class="hit-title"></div><div class="hit-snip"></div>');
          b.type = 'button';
          $('.hit-title', b).textContent = h.session_title + (h.role === 'user' ? ' · вопрос' : ' · ответ');
          highlightIn($('.hit-snip', b), h.snippet, words);
          b.addEventListener('click', () => goToMessage(h.session_id, h.message_id));
          results.append(b);
        });
      }, 220);
    });
    setTimeout(() => input.focus(), 350);
  }
  async function buildMarks(body) {
    body.append(emptyNote('Загружаю…'));
    const r = await call('list_bookmarks');
    if (S.side !== 'marks') return;
    body.replaceChildren();
    if (!r.ok) { body.append(emptyNote(r.error)); return; }
    if (!r.data.length) { body.append(emptyNote('Закладок пока нет. Под любым ответом есть кнопка «В закладки».')); return; }
    r.data.forEach((m) => {
      const b = el('button', 'mark-item', '<div class="hit-title"></div><div class="mark-q"></div><div class="mark-a"></div>');
      b.type = 'button';
      $('.hit-title', b).textContent = m.session_title;
      $('.mark-q', b).textContent = m.question || 'Ответ';
      const a = m.answer || {};
      $('.mark-a', b).textContent = a.kind === 'batch' ? 'Проверка списка' : a.kind === 'explain' ? stripMarkup(a.text).slice(0, 160)
        : a.kind === 'chat' ? stripMarkup(a.text).slice(0, 160)
        : (VERDICT_WORD[a.verdict] || '') + (a.quote ? ' · «' + a.quote.slice(0, 120) + (a.quote.length > 120 ? '…' : '') + '»' : '');
      if (m.note) { const n = el('div', 'mark-note'); n.textContent = m.note; b.append(n); }
      b.addEventListener('click', () => goToMessage(m.session_id, m.message_id));
      body.append(b);
    });
    filterMarks(body, r.data);
  }
  function statsChart(body, history) {
    const ledgerDays = Object.keys(S.usage || {}).length ? S.usage : ledger();
    const p = price();
    const rows = history.map(({date,count})=>{
      const d = ledgerDays[date] || {};
      return {date, checks:count, tokens:d.total || 0,
        cost:d.rub ?? rubOf(d.inn||0,d.out||0,d.unsplit||0,p)};
    });
    let metric = rows.slice(-30).some(r=>r.checks) ? 'checks' : 'tokens';
    let span = 30, cumulative = false;
    const toggle=el('button','market-toggle','<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M3 4v16h18M6 15l5-6 4 3 6-8"/></svg>График');
    toggle.type='button';
    toggle.setAttribute('aria-expanded','false');
    toggle.setAttribute('aria-controls','market');
    const chart=el('section','market');
    chart.id='market';
    chart.hidden=true;
    chart.innerHTML='<div class="market-row"><div class="market-options metrics"></div><div class="market-options periods"></div></div>'+
      '<div class="market-total"><small></small><strong></strong><span></span></div>'+
      '<div class="market-row"><div class="market-options mode-chart"></div><div class="market-readout"></div></div>'+
      '<div class="market-plot" role="slider" tabindex="0" aria-label="Значение по дням"><div class="market-grid"></div><svg class="market-svg" viewBox="0 0 1000 300" preserveAspectRatio="none" aria-hidden="true"></svg><div class="market-v"></div><div class="market-h"></div><div class="market-dot"></div><div class="market-tip"></div></div>'+
      '<div class="market-axis"></div><div class="market-facts"></div><p class="market-note"></p>';
    body.append(toggle,chart);
    const plot=$('.market-plot',chart), tip=$('.market-tip',chart);
    const label=(d,full=false)=>new Date(d+'T12:00:00').toLocaleDateString('ru-RU',{day:'numeric',month:'short',...(full?{year:'numeric'}:{})});
    const number=(v)=>metric==='cost'?fmtRub(v):v.toLocaleString('ru-RU',{maximumFractionDigits:1});
    const names={checks:'Проверки',tokens:'Токены',cost:'Расходы, ₽'};
    function switches(cls,values,set){
      const host=$(cls,chart);
      for(const [key,title] of values){
        const b=el('button'); b.type='button'; b.textContent=title; b.dataset.value=String(key);
        b.onclick=()=>{set(key);draw();}; host.append(b);
      }
    }
    switches('.metrics',Object.entries(names),key=>metric=key);
    switches('.periods',[7,14,30,90].map(n=>[n,n+' дн.']),n=>span=n);
    switches('.mode-chart',[[false,'По дням'],[true,'Накопительно']],v=>cumulative=v);
    let select, index=0, pinned=false;
    function draw(){
      pinned=false;
      for(const [cls,key] of [['.metrics',metric],['.periods',span],['.mode-chart',cumulative]]){
        $(cls,chart).querySelectorAll('button').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset.value===String(key))));
      }
      const days=rows.slice(-span), daily=days.map(r=>r[metric]);
      const total=daily.reduce((a,b)=>a+b,0);
      const prev=rows.slice(-span*2,-span).reduce((a,r)=>a+r[metric],0);
      const info=$('.market-total',chart);
      $('small',info).textContent=names[metric]+'  ·  '+label(days[0].date)+' — '+label(days.at(-1).date);
      $('strong',info).textContent=number(total);
      const delta=$('span',info);
      delta.textContent=prev ? ((total>prev?'+':'')+((total-prev)*100/prev).toLocaleString('ru-RU',{maximumFractionDigits:1})+'% к предыдущему периоду') : 'Предыдущие '+span+' дн. — '+number(prev);
      delta.dataset.dir=total<prev?'down':'up';
      let sum=0;
      const series=daily.map(v=>cumulative?(sum+=v):v);
      const peak=Math.max(...series), rough=(peak||1)/4;
      const pow=10**Math.floor(Math.log10(rough));
      const scaleStep=Math.ceil(rough/pow*2)*pow/2;
      const step=metric==='cost'?Math.max(.0001,scaleStep):Math.ceil(scaleStep);
      const top=step*4;
      const px=i=>i/(days.length-1), py=v=>.97-.94*v/top;
      const grid=$('.market-grid',chart);grid.replaceChildren();
      for(let j=0;j<=4;j++){
        const line=el('span');line.style.top=100*py(j*step)+'%';
        line.textContent=(j*step).toLocaleString('ru-RU',{notation:'compact',maximumFractionDigits:4});
        grid.append(line);
      }
      const path=series.map((v,i)=>(i?'L':'M')+(px(i)*1000).toFixed(2)+' '+(py(v)*300).toFixed(2)).join(' ');
      $('.market-svg',chart).innerHTML='<defs><linearGradient id="chart-wash" x2="0" y2="1"><stop stop-color="currentColor" stop-opacity=".26"/><stop offset="1" stop-color="currentColor" stop-opacity=".01"/></linearGradient></defs>'+
        '<path fill="url(#chart-wash)" d="'+path+' L1000 291H0Z"/><path class="market-line" pathLength="1" vector-effect="non-scaling-stroke" d="'+path+'" stroke="currentColor" fill="none" stroke-width="2.4" stroke-linejoin="round"/>';
      const axis=$('.market-axis',chart);axis.replaceChildren();
      for(const i of [0,Math.round((span-1)/3),Math.round(2*(span-1)/3),span-1]){
        const tick=el('span');tick.textContent=label(days[i].date);tick.style.left=(px(i)*100)+'%';axis.append(tick);
      }
      const facts=$('.market-facts',chart);facts.replaceChildren();
      for(const [k,v] of [['В среднем за день',number(total/span)],['Максимум за день',number(Math.max(...daily))],['Дней с активностью',daily.filter(v=>v>0).length+' из '+span]]){
        const item=el('div','','<small></small><b></b>'); $('small',item).textContent=k; $('b',item).textContent=v;facts.append(item);
      }
      $('.market-note',chart).textContent= (total?'':'За этот период данных нет. ')+(metric==='cost'?'Расходы модели без озвучки. Без данных о цене часть затрат может быть не учтена.':metric==='tokens'?'Все обращения к модели, включая служебные запросы.':'Проверки утверждений из истории, включая проверки списком.')+' Сегодняшний день ещё не завершён.';
      plot.setAttribute('aria-valuemin','1'); plot.setAttribute('aria-valuemax',String(days.length));
      select=(i,inspect=true)=>{
        index=Math.max(0,Math.min(days.length-1,i));
        const x=px(index), y=py(series[index]);
        const text=label(days[index].date,true)+' · '+number(series[index]);
        plot.style.setProperty('--cx',100*x+'%');plot.style.setProperty('--cy',100*y+'%');
        plot.classList.toggle('inspect',inspect);
        plot.setAttribute('aria-valuenow',String(index+1));plot.setAttribute('aria-valuetext',text);
        $('.market-readout',chart).textContent=text;
        tip.textContent=text;
        tip.style.left='clamp(0px, calc(var(--cx) - 87px), 100% - 174px)';
        tip.style.top='calc(var(--cy) + '+(y<.32?15:-48)+'px)';
      };
      select(days.length-1,false);
    }
    const at=e=>{const r=plot.getBoundingClientRect();return Math.max(0,Math.min(span-1,Math.round((e.clientX-r.left)/Math.max(1,r.width)*(span-1))));};
    plot.onpointermove=e=>{if((!pinned || e.buttons) && (at(e)!==index || !plot.classList.contains('inspect'))) select(at(e));};
    plot.onpointerdown=e=>{const i=at(e);pinned=!(pinned && i===index);select(i);};
    plot.onpointerleave=()=>{if(!pinned) select(span-1,false);};
    plot.onkeydown=e=>{
      const target={ArrowLeft:index-1,ArrowRight:index+1,Home:0,End:span-1,Escape:span-1}[e.key];
      if(target==null)return;
      e.preventDefault();e.stopPropagation();pinned=e.key!=='Escape';select(target,pinned);
    };
    toggle.onclick=()=>{
      chart.hidden=!chart.hidden;
      toggle.setAttribute('aria-expanded',String(!chart.hidden));
      sidePanel.classList.toggle('chart-wide',!chart.hidden);
      if(!chart.hidden) draw();
    };
  }


  async function buildStats(body) {
    body.append(emptyNote('Считаю…'));
    const loading=body.firstElementChild;
    const r = await call('get_stats',180);
    if (!loading.isConnected || S.side!=='stats') return;
    if (!r.ok) { body.replaceChildren(emptyNote(r.error)); return; }
    const ur = await call('usage_stats');
    if(S.side!=='stats' || !loading.isConnected) return;
    loading.remove();
    if (ur && ur.ok && ur.data) S.usage = ur.data;
    const d = r.data;
    statsChart(body,d.timeline);
    const fortnight=d.timeline.slice(-14);
    if (!d.checks && !d.errors && !d.skipped && !d.explain && !(S.usage && Object.keys(S.usage).length)) { body.append(emptyNote('Пока нет данных. Задайте несколько вопросов, и здесь появится статистика.')); return; }
    const grid = el('div', 'stat-grid');
    [[plural(d.checks, ['проверка', 'проверки', 'проверок']), d.checks], ['Подтверждено', d.yes_share == null ? '—' : d.yes_share + '%'], [plural(d.sessions, ['сессия', 'сессии', 'сессий']), d.sessions]].forEach(([label, val]) => {
      const c = el('div', 'stat-card', '<b></b><span></span>');
      $('b', c).textContent = val;
      $('span', c).textContent = label;
      grid.append(c);
    });
    body.append(grid);
    const errors = d.errors || 0;
    const detail = el('p', 'hint batch-stats');
    detail.textContent = `Подтверждено ${d.yes} из ${d.yes + d.no} ответов «Да» или «Нет». ` +
      `В процент не входят ${errors} ${plural(errors, ['ошибка', 'ошибки', 'ошибок'])}, ` +
      `ответы «Нужно уточнить» (${d.unclear}) и пропущенные строки (${d.skipped || 0}).`;
    body.append(detail);
    const sp = spendSummary(), pr = price(), hasPrice = !!(pr.inn || pr.out);
    body.append(el('div', 'divider', '<b class="dot"></b><span>Потрачено</span>'));
    const money = el('div', 'stat-grid');
    [['Сегодня', sp.day], ['7 дней', sp.week], ['30 дней', sp.month]].forEach(([label, v], i) => {
      const c = el('div', 'stat-card sm', '<b></b><small></small><span></span>');
      c.style.setProperty('--i', i);
      countUp($('b', c), hasPrice ? v.rub : v.total, hasPrice ? (x) => fmtRub(x) : (x) => fmtNum(Math.round(x)));
      $('small', c).textContent = hasPrice ? fmtNum(v.total) + ' ток.' : 'токенов';
      $('span', c).textContent = label;
      money.append(c);
    });
    const tot = el('div', 'stat-card sm wide', '<b></b><small></small><span>Всего за всё время</span>');
    tot.style.setProperty('--i', 3);
    countUp($('b', tot), hasPrice ? sp.all.rub : sp.all.total, hasPrice ? (x) => fmtRub(x) : (x) => fmtNum(Math.round(x)) + ' ток.');
    $('small', tot).textContent = (hasPrice ? fmtNum(sp.all.total) + ' ток.' : '') +
      (sp.earlier && sp.earlier.total ? (hasPrice ? ' · ' : '') + 'без даты: ' + fmtNum(sp.earlier.total) + ' ток.' : '');
    money.append(tot);
    body.append(money);
    const maxd = Math.max(1, ...sp.days.map((x) => x.total));
    const sk = el('div', 'spark spend');
    sp.days.forEach((x, i) => {
      const col = el('div', x.total ? '' : 'zero');
      col.style.height = (x.total ? Math.max(8, (100 * x.total) / maxd) : 4) + '%';
      col.style.setProperty('--i', i);
      col.title = `${x.date}: ${fmtNum(x.total)} ток.` + (hasPrice ? ' · ' + fmtRub(x.rub) : '');
      sk.append(col);
    });
    body.append(sk, el('div', 'spark-axis', `<span>${sp.days[0].date.slice(5)}</span><span>${sp.days[13].date.slice(5)}</span>`));
    body.append(el('p', 'hint', hasPrice
      ? 'Учёт идёт по дням и не зависит от сессий: удалили сессию, а траты остались. Рубли считаются по ценам из настроек.'
      : 'Укажите цену входа и выхода в настройках, и здесь появятся рубли. Пока считаются токены.'));
    await buildVoiceStats(body, sp, hasPrice);
    if (!grid.isConnected || S.side!=='stats') return;

    body.append(el('div', 'divider', '<b class="dot"></b><span>Последние 14 дней</span>'));
    const max = Math.max(1, ...fortnight.map((t) => t.count));
    const spark = el('div', 'spark');
    fortnight.forEach((t) => {
      const col = el('div', t.count ? '' : 'zero');
      col.style.height = (t.count ? Math.max(6, (100 * t.count) / max) : 4) + '%';
      col.title = `${t.date}: ${t.count}`;
      spark.append(col);
    });
    body.append(spark, el('div', 'spark-axis', `<span>${fortnight[0].date.slice(5)}</span><span>${fortnight.at(-1).date.slice(5)}</span>`));

    body.append(el('div', 'divider', '<b class="dot"></b><span>Стоит повторить</span>'));
    if (!d.review.length) body.append(emptyNote('Нет утверждений с ответом «Нет» или «Нужно уточнить» для повтора.'));
    else {
      const ul = el('ul', 'rank');
      d.review.forEach((i) => {
        const li = el('li', null, '<span><span class="rv-t"></span><small></small></span><span></span>');
        $('.rv-t', li).textContent = i.text;
        $('small', li).textContent = i.document || '';
        li.lastElementChild.textContent = i.times > 1 ? `×${i.times}` : '';
        li.append(quickDraft('Повторить', 'check', i.text));
        ul.append(li);
      });
      body.append(ul);
      body.append(el('p', 'hint', 'Утверждения, которые документ не подтвердил или которые пришлось уточнять. Как только вы получите по ним «Да», они исчезнут из списка.'));
    }
    if (d.places.length) {
      body.append(el('div', 'divider', '<b class="dot"></b><span>Где чаще находили подтверждение</span>'));
      const ul = el('ul', 'rank');
      d.places.forEach((p) => {
        const li = el('li', null, '<span></span><span></span>');
        li.firstElementChild.textContent = p.place;
        li.lastElementChild.textContent = p.count;
        ul.append(li);
      });
      body.append(ul);
    }
  }
  function buildExport(body) {
    const sess = activeSession();
    body.append(el('p', 'hint', 'Вся текущая сессия: вопросы, ответы, цитаты и ваши заметки.'));
    const name = el('p', 'lbl');
    name.textContent = sess ? sess.title : '';
    body.append(name);
    const saved = el('p', 'hint');
    [['docx', 'Сохранить в Word'], ['pdf', 'Сохранить в PDF']].forEach(([fmt, label]) => {
      const b = el('button', 'btn btn-soft', label);
      b.type = 'button';
      b.style.cssText = 'display:block;width:100%;margin-top:10px';
      b.addEventListener('click', async () => {
        b.disabled = true;
        const r = await call('export_session', S.activeId, fmt, null);
        b.disabled = false;
        if (!r.ok) saved.textContent = r.error;
        else if (!r.data.cancelled) saved.textContent = 'Сохранено: ' + r.data.path;
      });
      body.append(b);
    });
    body.append(saved);
  }

  /* ----------------------------------------------------- hotkeys, updates */
  const HOTKEYS = [
    ['Ctrl + N', 'Новая сессия'], ['Ctrl + F', 'Поиск по истории'], ['Ctrl + L', 'Поле вопроса'],
    ['Ctrl + K', 'Командная палитра'], ['Ctrl + Z', 'Вернуть удалённую сессию (5 секунд)'], ['Ctrl + B', 'Проверка списка'], ['Ctrl + 1 / 2', 'Режим «Проверка» / «Объяснение»'],
    ['Ctrl + Shift + C', 'Скопировать последний ответ'], ['Ctrl + Shift + L', 'Озвучить последний ответ / стоп'], ['Ctrl + E', 'Сохранить сессию'],
    ['Alt + ↑ / ↓', 'Предыдущая / следующая сессия'], ['Ctrl + Shift + D', 'Сменить тему'],
    ['Ctrl + + / − / 0', 'Размер интерфейса'], ['Ctrl + ,', 'Настройки'], ['Esc', 'Закрыть панель'],
  ];
  function fillHotkeys() {
    const dl = $('#hotkeys');
    if (!dl || dl.childElementCount) return;
    HOTKEYS.forEach(([k, label]) => {
      const dt = el('dt'); const kb = el('kbd'); kb.textContent = k; dt.append(kb);
      const dd = el('dd'); dd.textContent = label;
      dl.append(dt, dd);
    });
  }
  function stepSession(delta) {
    if (S.picker || !S.sessions.length) return;
    const i = S.sessions.findIndex((x) => x.id === S.activeId);
    const next = S.sessions[(i + delta + S.sessions.length) % S.sessions.length];
    if (next) selectSession(next.id);
  }
  function copyLastAnswer() {
    const nodes = [...document.querySelectorAll('#thread .msg.a')].filter((n) => typeof n._copy === 'function');
    const last = nodes[nodes.length - 1];
    if (!last) return toast('Пока нечего копировать.');
    copyText(last._copy()).then((ok) => toast(ok ? 'Последний ответ скопирован' : 'Не удалось скопировать'));
  }
  function onHotkey(e) {
    if (!(e.ctrlKey || e.metaKey) && !(e.altKey && (e.code === 'ArrowUp' || e.code === 'ArrowDown'))) return;
    if (S.picker) return;
    const mod = e.ctrlKey || e.metaKey;
    const typing = /^(INPUT|TEXTAREA)$/.test((document.activeElement || {}).tagName);
    const done = (fn) => { e.preventDefault(); e.stopPropagation(); fn(); };
    if (e.altKey && !mod) { return done(() => stepSession(e.code === 'ArrowUp' ? -1 : 1)); }
    /* While the person is typing, only find / palette / settings / undo / copy / theme work:
       the rest would swallow Ctrl+N, Ctrl+B and digits in the middle of a word. */
    if (typing && !(e.shiftKey && (e.code === 'KeyD' || e.code === 'KeyC')) &&
        e.code !== 'KeyF' && e.code !== 'KeyK' && e.code !== 'Comma' && e.code !== 'KeyZ') return;
    switch (e.code) {
      case 'KeyN': if (!e.shiftKey) return done(newSession); break;
      case 'KeyF': if (!e.shiftKey) return done(() => openSide('search')); break;
      case 'KeyE': if (!e.shiftKey) return done(() => openSide('export')); break;
      case 'KeyL':
        if (e.shiftKey) return done(listenLastAnswer);
        return done(() => { closeSide(); if (!activeRun()) qInput.focus(); });
      case 'KeyK': if (!e.shiftKey) return done(openPalette); break;
      case 'KeyZ': if (!e.shiftKey && undoId && !/^(INPUT|TEXTAREA)$/.test((document.activeElement || {}).tagName)) return done(undoDelete); break;
      case 'KeyB': if (!e.shiftKey) return done(() => (S.batchOpen ? closeBatch() : openBatch())); break;
      case 'KeyC': if (e.shiftKey) return done(copyLastAnswer); break;
      case 'KeyD': if (e.shiftKey) return done(toggleTheme); break;
      case 'Digit1': case 'Numpad1': return done(() => setMode('check'));
      case 'Digit2': case 'Numpad2': return done(() => setMode('explain'));
      case 'Digit3': case 'Numpad3': return done(() => toggleChat());
      case 'Comma': return done(openSettings);
      case 'Equal': case 'NumpadAdd': return done(() => nudgeScale(0.05));
      case 'Minus': case 'NumpadSubtract': return done(() => nudgeScale(-0.05));
      case 'Digit0': case 'Numpad0': return done(() => nudgeScale(0, true));
      default: break;
    }
  }
  /* ------------------------------------------- claim templates and the command palette */
  const CLAIM_TEMPLATES = [
    { label: 'Содержит ли …?', text: 'Содержит ли … ?', hint: 'Факт: есть ли вещество или показатель в продукте' },
    { label: 'Помогает ли … при …?', text: 'Помогает ли … при … ?', hint: 'Эффект: влияет ли X на Y' },
    { label: 'Безопасна ли доза …?', text: 'Безопасна ли доза … ?', hint: 'Риск: допустима ли доза' },
  ];
  function insertTemplate(text) {
    if (S.mode === 'chat') setMode('check');
    qInput.value = text;
    qInput.focus();
    const i = text.indexOf('…');
    if (i >= 0) qInput.setSelectionRange(i, i + 1);        // the first gap is selected: type over it
    qInput.dispatchEvent(new Event('input', { bubbles: true }));
  }
  function syncClaimChips() {
    const row = $('#claim-chips');
    if (row) row.classList.toggle('show', S.mode === 'check' && !qInput.value.trim() && !activeRun() && !S.batchOpen);
  }
  function setupClaimChips() {
    const composer = $('#composer');
    if (!composer || $('#claim-chips')) return;
    const row = el('div', 'claim-chips');
    row.id = 'claim-chips';
    CLAIM_TEMPLATES.forEach((t, i) => {
      const b = el('button', 'claim-chip');
      b.type = 'button';
      b.textContent = t.label;
      b.title = t.hint;
      b.style.setProperty('--i', i);
      b.addEventListener('click', () => insertTemplate(t.text));
      row.append(b);
    });
    composer.before(row);
    const info = el('div','compose-info','<button class="a-tool" type="button">Проверить списком ↗</button><span></span>');
    info.id='compose-info'; info.hidden=true;
    composer.before(info);
    info.firstElementChild.onclick=()=>{
      const area=$('#batch-text');
      if (area.value.trim() && area.value!==qInput.value) { toast('В списке уже есть черновик'); return; }
      area.value=qInput.value; openBatch();
    };
    const hints = [PLACEHOLDERS.check,'Как витамин D связан с кальцием?','Что сказано о магнии в моих материалах?'];
    let hint=0;
    function nextExample(){
      if (document.hidden || reduced || document.documentElement.dataset.motion==='calm' || qInput.value || activeRun() || S.mode!=='check' || S.batchOpen || document.activeElement===qInput) return;
      qInput.placeholder=hints[++hint%hints.length];
      qInput.animate?.([{opacity:.4},{opacity:1}],{duration:320});
    }
    const cycle = el('span','hint-cycle');
    cycle.setAttribute('aria-hidden','true');
    cycle.addEventListener('animationiteration',nextExample);
    composer.append(cycle);
    qInput.addEventListener('input', syncClaimChips);
    qInput.addEventListener('focus', syncClaimChips);
    syncClaimChips();
  }
  function paletteItems() {
    const items = [];
    const add = (group, label, hint, run, icon) => items.push({ group, label, hint, run, icon });
    add('Действие', 'Новая сессия', 'Ctrl+N', newSession, 'plus');
    add('Действие', 'Режим «Проверка»', 'Ctrl+1', () => setMode('check'), 'check');
    add('Действие', 'Режим «Объяснение»', 'Ctrl+2', () => setMode('explain'), 'book');
    add('Действие', 'Чат без файлов', 'Ctrl+3', toggleChat, 'chat');
    add('Действие', 'Проверка списка', 'Ctrl+B', () => (S.batchOpen ? closeBatch() : openBatch()), 'list');
    add('Действие', 'Поиск по истории', 'Ctrl+F', () => openSide('search'), 'search');
    add('Действие', 'Закладки', '', () => openSide('marks'), 'star');
    add('Действие', 'Статистика и траты', '', () => openSide('stats'), 'chart');
    add('Действие', 'Сохранить сессию в Word или PDF', 'Ctrl+E', () => openSide('export'), 'download');
    add('Действие', 'Сменить тему', 'Ctrl+Shift+D', toggleTheme, 'spark');
    add('Действие', 'Настройки', 'Ctrl+,', openSettings, 'gear');
    CLAIM_TEMPLATES.forEach((t) => add('Шаблон', t.label, '', () => insertTemplate(t.text), 'pencil'));
    sortedSessions().forEach((x) => add('Сессия', x.title, x.count ? String(x.count) : '', () => selectSession(x.id), 'file'));
    S.folders.forEach((f) => add('Папка', `«${f.name}»: ${f.visible ? 'скрыть от модели' : 'показать модели'}`, '', () => toggleEye(f.id), 'folder'));
    return items;
  }
  function openPalette() {
    const old = $('#palette');
    if (old) { old.querySelector('.pal-q').dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' })); return; }
    const scrim = el('div', 'palette-scrim',
      '<div class="palette" role="dialog" aria-modal="true" aria-label="Командная палитра"><div class="pal-in"><span class="pal-ic"></span>' +
      '<input class="pal-q" type="text" placeholder="Команда, сессия, папка, шаблон…" autocomplete="off" spellcheck="false" aria-label="Поиск команды"></div>' +
      '<div class="pal-list" role="listbox"></div><div class="pal-foot"><span>↑ ↓ выбрать</span><span>Enter выполнить</span><span>Esc закрыть</span></div></div>');
    scrim.id = 'palette';
    document.body.append(scrim);
    $('.pal-ic', scrim).innerHTML = ICONS.search;
    const input = $('.pal-q', scrim), list = $('.pal-list', scrim);
    const prevFocus = document.activeElement;
    const all = paletteItems();
    const norm = (t) => String(t).toLowerCase().replace(/ё/g, 'е');
    let shown = [], sel = 0;
    const mark = () => {
      list.querySelectorAll('.pal-row').forEach((r, i) => r.classList.toggle('sel', i === sel));
      const r = list.querySelectorAll('.pal-row')[sel];
      if (r) r.scrollIntoView({ block: 'nearest' });
    };
    const close = () => {
      if (scrim.classList.contains('closing')) return;
      scrim.classList.add('closing');
      setTimeout(() => scrim.remove(), reduced ? 0 : 220);
      if (prevFocus && prevFocus.focus) prevFocus.focus();
    };
    const run = (it) => { close(); setTimeout(() => it.run(), 80); };
    const render = () => {
      const words = norm(input.value.trim()).split(/\s+/).filter(Boolean);
      shown = all.filter((it) => { const h = norm(it.group + ' ' + it.label); return words.every((w) => h.includes(w)); }).slice(0, 40);
      sel = Math.min(sel, Math.max(0, shown.length - 1));
      list.replaceChildren();
      if (!shown.length) { list.append(el('p', 'pal-empty', 'Ничего не найдено')); return; }
      let group = '';
      shown.forEach((it, i) => {
        if (it.group !== group) { group = it.group; const g = el('div', 'pal-group'); g.textContent = group; list.append(g); }
        const row = el('button', 'pal-row');
        row.type = 'button';
        row.setAttribute('role', 'option');
        row.style.setProperty('--i', Math.min(i, 14));
        row.append(el('span', 'pal-rowic', ICONS[it.icon] || ''));
        const lb = el('span', 'pal-label'); lb.textContent = it.label; row.append(lb);
        if (it.hint) { const k = el('kbd', 'pal-hint'); k.textContent = it.hint; row.append(k); }
        row.addEventListener('click', () => run(it));
        row.addEventListener('pointermove', () => { if (sel !== i) { sel = i; mark(); } });
        list.append(row);
      });
      mark();
    };
    input.addEventListener('input', () => { sel = 0; render(); });
    input.addEventListener('keydown', (e) => {
      if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); close(); }
      else if (e.key === 'ArrowDown') { e.preventDefault(); sel = Math.min(shown.length - 1, sel + 1); mark(); }
      else if (e.key === 'ArrowUp') { e.preventDefault(); sel = Math.max(0, sel - 1); mark(); }
      else if (e.key === 'Enter') { e.preventDefault(); if (shown[sel]) run(shown[sel]); }
    });
    scrim.addEventListener('pointerdown', (e) => { if (e.target === scrim) close(); });
    render();
    input.focus();
  }
  let updateInfo = null;
  async function checkUpdate() {
    const btn = $('#update-check');
    const box = $('#update-box');
    const text = $('#update-text');
    const install = $('#update-install');
    btn.disabled = true;
    install.hidden = true;
    box.hidden = false;
    text.textContent = 'Проверяю…';
    const r = await call('check_update');
    btn.disabled = false;
    if (!r.ok) { text.textContent = r.error; return; }
    updateInfo = r.data;
    if (r.data.available) {
      text.textContent = `Доступна версия ${r.data.latest} (у вас ${r.data.current}).` + (r.data.notes ? '\n' + r.data.notes : '');
      text.style.whiteSpace = 'pre-wrap';
      install.hidden = false;
      install.textContent = r.data.install_url ? 'Обновить приложение' : 'Открыть страницу загрузки';
    } else {
      text.textContent = `У вас последняя версия (${r.data.current}).`;
    }
  }
  /* Full-screen blue veil shown while the app updates. */
  function showUpdateScreen() {
    let scr = $('#update-screen');
    if (!scr) {
      scr = el('div', 'update-screen');
      scr.id = 'update-screen';
      scr.innerHTML = '<div class="update-inner"><div class="orb ind" id="update-orb"><i class="orb-wave w1"></i><i class="orb-wave w2"></i><i class="orb-bub b1"></i><i class="orb-bub b2"></i><i class="orb-bub b3"></i>' +
        '<b class="orb-pct" id="update-pct"></b></div>' +
        '<div class="update-title">Загрузка<span class="ud"><i></i><i></i><i></i></span></div>' +
        '<div class="update-sub">Скачиваю новую версию. Окно закроется само.</div></div>';
      document.body.append(scr);
    }
    scr.hidden = false;
  }
  function setUpdateScreenPct(v) {
    const p = $('#update-pct'), orb = $('#update-orb');
    if (p) p.textContent = v == null ? '' : Math.round(v * 100) + '%';
    if (orb) {
      orb.classList.toggle('ind', v == null);
      if (v != null) orb.style.setProperty('--pct', String(Math.round(Math.max(0, Math.min(1, v)) * 100)));
    }
  }
  /* The changelog saved when the app was updated, shown once after the restart. */
  function hasReleaseNotes(data) {
    const notes = String(data?.notes || '').trim();
    return notes && !/^Нет заметок об изменениях[.!]?$/i.test(notes);
  }
  async function checkWhatsNew() {
    const cur = String(S.version || '');
    const seen = store.get('nc-seen-version', '');
    const r = await call('whats_new');
    store.set('nc-seen-version', cur);
    if (r.ok && hasReleaseNotes(r.data)) {      // notes saved by an in-app update
      showWhatsNew(r.data);
      return;
    }
    if (seen !== cur) {                         // the app was updated another way (installer, manual, first run)
      const c = await call('changelog');
      if (c.ok && hasReleaseNotes(c.data)) showWhatsNew(c.data);
    }
  }
  function stagger(host) { [...host.children].forEach((c, i) => c.style.setProperty('--i', Math.min(i, 14))); }
  function showWhatsNew(d, loading) {
    if ($('#whats-new')) return;
    const scrim = el('div', 'wn-scrim');
    scrim.id = 'wn-scrim';
    const box = el('div', 'whats-new');
    box.id = 'whats-new';
    box.innerHTML = '<header class="wn-head"><h2>Что нового в <span class="wn-ver"></span></h2>' +
      '<button class="icon-btn" id="wn-close" type="button" aria-label="Закрыть">✕</button></header><div class="wn-body rt"></div>';
    $('.wn-ver', box).textContent = d.version || '';
    richBlocks($('.wn-body', box), d.notes || (loading ? 'Загрузка…' : 'Нет заметок об изменениях.'));
    stagger($('.wn-body', box));
    scrim.append(box);
    document.body.append(scrim);
    const onKey = (e) => { if (e.key === 'Escape') close(); };
    function close() {
      document.removeEventListener('keydown', onKey);
      scrim.classList.remove('open');
      setTimeout(() => scrim.remove(), 320);
    }
    $('#wn-close', box).addEventListener('click', close);
    scrim.addEventListener('click', (e) => { if (e.target === scrim) close(); });
    document.addEventListener('keydown', onKey);
    requestAnimationFrame(() => scrim.classList.add('open'));
    if (!loading) setTimeout(() => {            // opened by an update (not by a click on the badge): a small celebration
      const q = $('.wn-ver', box).getBoundingClientRect();
      sparkBurst(q.left + q.width / 2, q.top + q.height / 2, { n: 14, min: 30, spread: 60 });
    }, 480);
  }
  /* The «Что нового» dialog: the changelog of the running version, opened from the version badge. */
  async function openWhatsNew() {
    if ($('#whats-new')) return;
    showWhatsNew({ version: S.version, notes: '' }, true);
    const r = await call('changelog');
    const box = $('#whats-new');
    if (!box) return;
    const body = $('.wn-body', box);
    body.replaceChildren();                      // drop «Загрузка…» before the real text
    if (r && r.ok && r.data) {
      $('.wn-ver', box).textContent = r.data.version || S.version;
      richBlocks(body, r.data.notes || 'Нет заметок об изменениях.');
    } else {
      richBlocks(body, 'Не удалось загрузить список изменений. Проверьте подключение к интернету.');
    }
    stagger(body);
  }

  async function installUpdate() {
    const install = $('#update-install');
    const text = $('#update-text');
    if (install) install.disabled = true;
    if (text) text.textContent = 'Устанавливаю обновление…';
    showUpdateScreen();
    setUpdateProgress(null);
    const r = await call('install_update');
    if (install) install.disabled = false;
    if (!r.ok || !r.data || !r.data.started) setUpdateProgress(undefined);
    if (!r.ok) { if (text) text.textContent = r.error; return; }
    if (text) text.textContent = r.data.started
      ? 'Обновляю. NutriChek закроется, заменит свои файлы и откроется уже новой версией. Ваши документы и история сохранятся.'
      : 'Страница загрузки открыта в браузере.';
  }

  /* Update progress: null = unknown (sliding bar), 0..1 = percent, undefined = reset. */
  function setUpdateProgress(v, e) {
    const b = updateCta;
    if (b) {
      let bar = b.querySelector('.update-bar');
      if (!bar) { bar = document.createElement('i'); bar.className = 'update-bar'; b.append(bar); }
      const label = b.querySelector('span:nth-of-type(2)');
      if (v === undefined) {
        b.classList.remove('ind'); b.disabled = false; bar.style.setProperty('--p', 0);
        if (label) label.textContent = 'Обновиться';
      } else if (v === null) {
        b.disabled = true; b.classList.add('ind');
        if (label) label.textContent = 'Обновляю…';
      } else {
        b.disabled = true; b.classList.remove('ind');
        bar.style.setProperty('--p', Math.max(0, Math.min(1, v)));
        let mb = '';
        if (e && e.total > 1048576) mb = ` (${(e.done / 1048576).toFixed(1)} из ${(e.total / 1048576).toFixed(1)} МБ)`;
        if (label) label.textContent = `Загружено ${Math.round(v * 100)}%`;
        b.title = `Загружено ${Math.round(v * 100)}%` + mb;
      }
    }
    const vl = $('#version-line');
    if (vl && typeof v === 'number') vl.textContent = `Загружаю обновление… ${Math.round(v * 100)}%`;
  }

  /* Like Telegram: one silent check when the app opens, and a top button if an update is ready. */
  let updateCta = null;
  function ensureUpdateCtaStyle() {
    if ($('#update-cta-style')) return;
    const st = document.createElement('style');
    st.id = 'update-cta-style';
    st.textContent = `
      .update-cta { display: inline-flex; align-items: center; gap: 7px; height: 34px; padding: 0 14px; margin-right: 4px;
        border-radius: 999px; border: 1px solid color-mix(in srgb, var(--accent) 45%, transparent);
        background: color-mix(in srgb, var(--accent) 12%, transparent); color: var(--accent);
        font: inherit; font-size: 13px; font-weight: 600; cursor: pointer; white-space: nowrap;
        transition: background-color .3s var(--ease), box-shadow .3s var(--ease), transform .3s var(--ease);
      }
      .update-cta:hover { background: color-mix(in srgb, var(--accent) 20%, transparent); box-shadow: 0 0 22px var(--glow); }
      .update-cta:active { transform: scale(.97); }
      .update-cta:disabled { opacity: .6; cursor: default; }
      .update-cta .update-dot { width: 7px; height: 7px; border-radius: 50%; background: var(--accent);
        box-shadow: 0 0 0 0 var(--glow); animation: updatePulse 2s ease-in-out infinite; }
      @keyframes updatePulse { 0%, 100% { box-shadow: 0 0 0 0 var(--glow); } 50% { box-shadow: 0 0 0 6px transparent; } }
      @media (prefers-reduced-motion: reduce) { .update-cta, .update-cta .update-dot { animation: none !important; } }
    `;
    document.head.appendChild(st);
  }
  function sparkBurst(cx, cy, opts) {
    const o = opts || {};
    if (reduced || !document.body.animate) return;
    const layer = o.layer || el('div', 'upd-fx');
    if (!o.layer) { document.body.append(layer); setTimeout(() => layer.remove(), 1500); }
    const n = o.n || 18, colors = ['var(--gold)', 'var(--accent)', '#fff7d6'];
    for (let i = 0; i < n; i++) {
      const sp = el('i', 'upd-spark'), size = 3 + Math.random() * 4;
      sp.style.cssText = `left:${cx}px;top:${cy}px;width:${size}px;height:${size}px;background:${colors[i % 3]}`;
      layer.append(sp);
      const a = (Math.PI * 2 * i) / n + Math.random() * 0.5, d = (o.min || 46) + Math.random() * (o.spread || 74), g = 14 + Math.random() * 18;
      sp.animate([{ transform: 'translate(-50%, -50%) scale(1)', opacity: 1 },
        { transform: `translate(calc(-50% + ${(Math.cos(a) * d).toFixed(1)}px), calc(-50% + ${(Math.sin(a) * d + g).toFixed(1)}px)) scale(.15)`, opacity: 0 }],
      { duration: 650 + Math.random() * 400, easing: 'cubic-bezier(.12,.7,.3,1)', fill: 'forwards' });
    }
  }
  function playUpdateArrival(button) {
    if (reduced || !button.animate) return;
    if (store.get('nc-upd-anim', '') === 'classic') return playUpdateArrivalClassic(button);
    const layer = el('div', 'update-vines');
    layer.setAttribute('aria-hidden', 'true');
    const stem = `<path class="vine-stem" pathLength="1" d="M37 -4 C32 15 8 25 22 46 S43 69 29 90 Q23 98 32 102"/>
      <path class="vine-leaf" d="M19 38 Q2 35 4 20 Q20 23 19 38Z"/>
      <path class="vine-leaf late" d="M35 69 Q34 52 51 50 Q51 67 35 69Z"/>
      <path class="vine-leaf tip" d="M28 94 Q12 91 12 77 Q28 78 28 94Z"/>`;
    layer.innerHTML = `<svg viewBox="0 0 124 104" preserveAspectRatio="none">
      <g>${stem}</g><g transform="translate(124 0) scale(-1 1)">${stem}</g></svg>`;
    const rect = button.getBoundingClientRect();
    const scale = rect.width / button.offsetWidth || 1;
    const distance = Math.max(48, (rect.bottom + 5) / scale);
    layer.style.cssText = 'left:' + rect.left + 'px;width:' + rect.width + 'px;height:' + (rect.top + 6 * scale) + 'px';
    document.body.append(layer);
    const slide = button.animate([
      {transform:'translateY(-' + distance + 'px)', opacity:0},
      {transform:'translateY(-' + distance * .7 + 'px)', opacity:1, offset:.32},
      {transform:'translateY(3px)', opacity:1, offset:.85},
      {transform:'translateY(0)', opacity:1}
    ], {duration:890, easing:'cubic-bezier(.36,.02,.2,1)', fill:'backwards'});
    slide.id = 'nc-feedback';
    function clear() {
      layer.remove();
      window.removeEventListener('resize', clear);
    }
    slide.oncancel = clear;
    window.addEventListener('resize', clear, {once:true});
    setTimeout(clear, 1780);
  }

  function playUpdateArrivalClassic(b) {
    if (reduced) return;
    const natural = b.offsetWidth;                      // its real width, measured before it is folded
    const r = b.getBoundingClientRect();
    const tx = r.left + r.width / 2, ty = r.top + r.height / 2;
    b.classList.add('pre');                              // takes no room and is invisible until the lights are done
    const rig = el('div', 'spots');
    document.body.append(rig);
    const beam = (cls, sx) => {                          // a soft cone from above the screen to the button
      const i = el('i', 'sp ' + cls);
      const dx = tx - sx, dy = ty + 40, len = Math.hypot(dx, dy);
      i.style.cssText = `left:${sx - 90}px;top:-40px;height:${len + 60}px;transform:rotate(${(Math.atan2(-dx, dy) * 180 / Math.PI).toFixed(2)}deg)`;
      rig.append(i);
    };
    beam('sp-a', Math.max(30, tx - 260));
    beam('sp-b', Math.min(innerWidth - 30, tx + 90));
    const pool = el('i', 'sp sp-pool');
    pool.style.cssText = `left:${tx - 110}px;top:${ty - 60}px`;
    rig.append(pool);
    setTimeout(() => {                                   // 3 blinks of 1 second are over: the button glides in
      rig.remove();
      b.style.maxWidth = '0px';
      b.classList.add('fly');
      void b.offsetWidth;
      b.classList.remove('pre');
      b.style.maxWidth = natural + 'px';
      setTimeout(() => { b.classList.remove('fly'); b.style.maxWidth = ''; }, 1700);
    }, 3050);
  }
  function showUpdateCta(info) {
    if (!info || !info.available || !info.install_url) return;
    if (updateCta) { updateCta.title = `Доступна версия ${info.latest}`; return; }
    ensureUpdateCtaStyle();
    const b = document.createElement('button');
    b.type = 'button';
    b.id = 'update-cta';
    b.className = 'update-cta';
    b.title = `Доступна версия ${info.latest} (у вас ${info.current})`;
    b.innerHTML = '<span class="update-dot"></span><span>Обновиться</span>';
    b.addEventListener('click', () => {
      installUpdate();
    });
    const right = $('.topbar-right');
    if (right) right.insertBefore(b, $('#gear'));
    updateCta = b;
    playUpdateArrival(b);
  }
  async function autoCheckUpdate() {
    const r = await call('check_update');
    if (!r || !r.ok || !r.data) return;
    updateInfo = r.data;
    if (r.data.available && r.data.install_url) showUpdateCta(r.data);
  }

  /* ------------------------------------------------- downloads (edpro) */
  let dlUI = null;
  function setupDownloads() {
    if ($('#dl-panel')) return;
    const btn = document.createElement('button');
    btn.id = 'dl-btn';
    btn.className = 'icon-btn';
    btn.type = 'button';
    btn.title = 'Загрузки с edpro';
    btn.setAttribute('aria-label', 'Загрузки с edpro');
    btn.innerHTML = ICONS.globe;                    // same icon style as «Сохранить сессию»
    const right = $('.topbar-right');
    if (right) right.insertBefore(btn, $('#gear'));

    const panel = el('aside', 'dl-panel');
    panel.id = 'dl-panel';
    panel.setAttribute('aria-label', 'Загрузки с edpro');
    panel.setAttribute('role','dialog');
    panel.setAttribute('aria-labelledby','dl-title');
    btn.setAttribute('aria-controls',panel.id);
    btn.setAttribute('aria-expanded','false');
    panel.innerHTML = `
      <header class="dl-head">
        <div class="dl-logo" data-icon="globe"></div>
        <div><h2 id="dl-title">Загрузки с edpro</h2><p>Материалы курса → База знаний</p></div>
        <button id="dl-close" class="icon-btn" type="button" aria-label="Закрыть" data-icon="x"></button>
      </header>
      <div class="dl-body scroller">
        <section class="dl-step" id="dl-account">
          <div class="dl-line"><span class="dl-num">1</span><h3>Вход в edpro</h3>
            <button type="button" class="kb-link" id="dl-change" hidden>Сменить</button>
          </div>
          <div id="dl-auth">
            <p>Войдите в отдельном окне, затем вернитесь сюда и подтвердите вход.</p>
            <div class="dl-row">
              <button id="dl-login" class="btn btn-primary" type="button">Войти в edpro ↗</button>
              <button id="dl-logged" class="btn btn-soft" type="button">Я вошёл</button>
            </div>
          </div>
        </section>
        <section class="dl-step" id="dl-course">
          <div class="dl-line"><span class="dl-num">2</span><h3>Выбор курса</h3></div>
          <label for="dl-url">Ссылка на курс</label>
          <input id="dl-url" type="text" autocomplete="off" spellcheck="false" placeholder="https://my.edprodpo.ru/course/view/…">
          <label class="dl-only"><input id="dl-only" type="checkbox" checked><span class="dl-sw"></span>Только конспекты под видео</label>
          <button id="dl-scan" class="btn btn-primary" type="button" disabled><span data-icon="search"></span>Найти файлы</button>
        </section>
        <section class="dl-step" id="dl-results">
          <div class="dl-line"><span class="dl-num">3</span><h3>Материалы</h3><span id="dl-count"></span></div>
          <p id="dl-empty">Здесь появится список файлов. Видео останутся на сайте.</p>
          <div id="dl-list" role="list"></div>
        </section>
      </div>
      <footer class="dl-footer" hidden>
        <p id="dl-status" role="status"></p>
        <div id="dl-running" hidden>
          <div class="dl-progress"><i id="dl-bar"></i></div>
          <div id="dl-meter"></div>
        </div>
        <button id="dl-start" class="btn btn-primary" type="button" hidden><span data-icon="download"></span>Скачать в приложение</button>
        <button id="dl-stop" class="btn btn-soft" type="button" hidden>Стоп</button>
      </footer>`;
    fillIcons(panel);
    $('#stage').append(panel);
    panel.setAttribute('aria-hidden', 'true');
    btn.insertAdjacentHTML('beforeend', '<span class="dl-badge"></span>');
    const badge = $('.dl-badge', btn);
    let badgeTimer = 0;
    const indeterminate = (on) => { const p = $('.dl-progress', panel); if (p) p.classList.toggle('ind', on); };
    const busy = (on, text) => {
      clearTimeout(badgeTimer);
      btn.classList.toggle('busy', on);
      if (on) badge.textContent = text || '…';
    };
    const status = (t) => { const s = $('#dl-status'); if (s) s.textContent = t || ''; };
    /* Speed and remaining time while files arrive. */
    let dlStart = 0;
    const fmtB = (n) => {
      if (!n || n < 0) return '';
      const u = ['Б', 'КБ', 'МБ', 'ГБ'];
      let i = 0, x = n;
      while (x >= 1024 && i < u.length - 1) { x /= 1024; i++; }
      return (i ? x.toFixed(1).replace('.', ',') : Math.round(x)) + ' ' + u[i];
    };
    const fmtEta = (s) => {
      if (!isFinite(s) || s <= 0) return '';
      const total = Math.round(s);                    // round once: 119.6 s must be 2 min, not 1 min 60 s
      if (total < 60) return total + ' с';
      const h = Math.floor(total / 3600), m = Math.floor((total % 3600) / 60), sec = total % 60;
      if (h) return h + ' ч' + (m ? ' ' + m + ' мин' : '');
      return m + ' мин' + (sec ? ' ' + sec + ' с' : '');
    };
    const meterEl = $('#dl-meter');
    let ema = 0, lastB = null, lastT = 0;
    function meter(d) {                                  // the speed is smoothed over the last seconds, not averaged over the whole run
      const now = performance.now(), bytes = d.done_bytes || 0;
      if (lastB != null && bytes > lastB && now > lastT) {
        const inst = (bytes - lastB) / ((now - lastT) / 1000);
        ema = ema ? ema * 0.75 + inst * 0.25 : inst;
      }
      lastB = bytes; lastT = now;
      let speed = ema, eta = NaN;
      if (speed > 0 && d.total_bytes) eta = (d.total_bytes - bytes) / speed;
      else if (d.index != null && d.count && d.index > 0 && dlStart) eta = ((now - dlStart) / 1000) / d.index * (d.count - d.index);   // no bytes: by the pace of the files
      if (!(speed > 0) && !isFinite(eta)) return;
      meterEl.innerHTML = '<span>Скорость: <b></b></span><span>Осталось: <b></b></span>';
      const b = meterEl.querySelectorAll('b');
      b[0].textContent = speed > 0 ? fmtB(speed) + '/с' : '—';
      const etaText = isFinite(eta) ? fmtEta(eta) : '';
      b[1].textContent = etaText ? '≈ ' + etaText : '—';
    }
    function statsText(d) {
      if (!dlStart) dlStart = performance.now();
      const elapsed = (performance.now() - dlStart) / 1000;
      const bytes = d.done_bytes || 0;
      const speed = elapsed > 0.4 ? bytes / elapsed : 0;          // average over the whole run
      const parts = [];
      if (d.index != null && d.count) parts.push(`Файл ${d.index + 1} из ${d.count}`);
      if (speed > 0) parts.push(fmtB(speed) + '/с');
      if (speed > 0 && d.total_bytes) {
        const eta = fmtEta((d.total_bytes - bytes) / speed);
        if (eta) parts.push('осталось ~' + eta);
      }
      if (bytes) parts.push(fmtB(bytes) + (d.total_bytes ? ' из ' + fmtB(d.total_bytes) : ''));
      return parts.join(' · ');
    }
    function barPct(d) {
      if (d.total_bytes) return Math.max(0, Math.min(1, (d.done_bytes || 0) / d.total_bytes));
      if (d.index != null && d.count) {
        const frac = d.file_total ? Math.min(1, d.file_done / d.file_total) : 0;
        return Math.max(0, Math.min(1, (d.index + frac) / d.count));
      }
      return d.total ? Math.max(0, Math.min(1, d.done / d.total)) : 0;
    }
    const show = () => { panel.classList.add('open'); panel.setAttribute('aria-hidden', 'false'); btn.classList.add('on'); btn.setAttribute('aria-expanded','true'); $('#dl-close').focus({preventScroll:true}); };
    const hide = () => { panel.classList.remove('open'); panel.setAttribute('aria-hidden', 'true'); btn.classList.remove('on'); btn.setAttribute('aria-expanded','false'); btn.focus({preventScroll:true}); };
    document.addEventListener('keydown', (e) => { if (e.key === 'Escape' && panel.classList.contains('open') && !$('#palette')) hide(); });
    btn.addEventListener('click', () => (panel.classList.contains('open') ? hide() : show()));
    $('#dl-close').addEventListener('click', hide);
    $('#dl-url').value = 'https://my.edprodpo.ru/course/view/257301';

    const url = $('#dl-url'), only = $('#dl-only'), scan = $('#dl-scan');
    const start = $('#dl-start'), stop = $('#dl-stop'), logIn = $('#dl-login'), confirm = $('#dl-logged');
    const change = $('#dl-change'), footer = $('.dl-footer', panel), listBox = $('#dl-list');
    let connected = false, phase = 'login', automatic = false;
    function setPhase(next, message = '') {
      phase = next;
      const loading = next === 'loading', searching = next === 'searching';
      const locked = loading || searching || next === 'stopping' || next === 'auth';
      const ready = next === 'ready';
      panel.dataset.phase = next;
      $('#dl-auth').hidden = connected;
      change.hidden = !connected;
      change.disabled = locked;
      $('#dl-account h3').textContent = connected ? 'Вход выполнен' : 'Вход в edpro';
      $('#dl-account .dl-num').textContent = connected ? '✓' : '1';
      $('#dl-account').classList.toggle('complete', connected);
      $('#dl-course').classList.toggle('active', connected && !ready && !loading && next !== 'stopping');
      $('#dl-results').classList.toggle('active', ready || loading || next === 'stopping');
      logIn.disabled = confirm.disabled = locked;
      url.disabled = only.disabled = locked;
      scan.disabled = !connected || locked || !url.value.trim();
      scan.lastChild.textContent = searching ? 'Ищу материалы…' : 'Найти файлы';
      start.hidden = !ready;
      stop.hidden = $('#dl-running').hidden = !(loading || next === 'stopping');
      stop.disabled = next === 'stopping';
      stop.textContent = stop.disabled ? 'Останавливаю…' : 'Стоп';
      footer.hidden = !message && start.hidden && stop.hidden;
      indeterminate(loading);
      busy(searching || loading || next === 'stopping', '…');
      status(message);
    }
    function clearResults() {
      listBox.replaceChildren();
      $('#dl-count').textContent = '';
      $('#dl-empty').hidden = false;
      meterEl.replaceChildren();
      $('#dl-bar').style.width = '0%';
      dlStart = ema = 0;
      lastB = null;
    }
    function resetCourse() {
      clearResults();
      setPhase(connected ? 'course' : 'login');
    }
    function failed(message) {
      automatic = false;
      setPhase('error', message || 'Операцию не удалось завершить. Попробуйте ещё раз.');
    }
    function searching() {
      clearResults();
      setPhase('searching', only.checked ? 'Ищу конспекты…' : 'Ищу файлы…');
    }
    logIn.addEventListener('click', async () => {
      setPhase('auth', 'Открываю окно входа…');
      const r = await call('open_login');
      if (phase === 'auth') setPhase('login', r.ok ? 'После входа нажмите «Я вошёл».' : r.error);
    });
    confirm.addEventListener('click', async () => {
      setPhase('auth', 'Проверяю вход…');
      const r = await call('login_done');
      if (phase !== 'auth') return;
      if (!r.ok) return failed(r.error);
      connected = true;
      resetCourse();
      url.focus();
    });
    change.addEventListener('click', () => {
      connected = false;
      resetCourse();
      logIn.focus();
    });
    url.addEventListener('input', resetCourse);
    only.addEventListener('change', resetCourse);
    url.addEventListener('keydown', e => { if (e.key === 'Enter') scan.click(); });
    scan.addEventListener('click', async () => {
      if (scan.disabled) return;
      searching();
      const r = await call('dl_scan', url.value.trim(), only.checked);
      if (!r.ok && phase === 'searching') failed(r.error);
    });
    function begin() {
      dlStart = performance.now();
      setPhase('loading', 'Готовлю загрузку…');
    }
    start.addEventListener('click', async () => {
      if (phase !== 'ready') return;
      begin();
      const r = await call('dl_start');
      if (!r.ok && phase === 'loading') setPhase('ready', r.error);
    });
    stop.addEventListener('click', async () => {
      if (phase !== 'loading') return;
      setPhase('stopping', 'Завершаю текущую загрузку…');
      const r = await call('dl_cancel');
      if (!r.ok && phase === 'stopping') setPhase('loading', r.error);
    });
    setPhase('login');

    function renderTasks(list) {
      clearResults();
      connected = true;
      const files = list.filter(t => t.kind === 'file');
      for (const t of files) {
        const row = el('div', 'dl-item pending');
        row.setAttribute('role', 'listitem');
        row.dataset.url = t.url;
        const icon = el('span', 'dl-type', ICONS.file);
        const info = el('div', 'dl-info');
        const name = el('div', 'dl-n');
        name.textContent = shortName(t.name);
        name.title = t.name;
        info.append(name);
        if (t.lesson) {
          const lesson = el('small');
          lesson.textContent = t.lesson;
          info.append(lesson);
        }
        row.append(icon, info, el('span', 'dl-s'));
        listBox.append(row);
      }
      $('#dl-empty').hidden = files.length > 0;
      $('#dl-count').textContent = files.length + ' ' + plural(files.length, ['файл','файла','файлов']);
      if (automatic && files.length) begin();
      else setPhase(files.length ? 'ready' : 'course', files.length
        ? 'Проверьте список перед загрузкой.' : 'Материалы не найдены. Проверьте ссылку и фильтр.');
      automatic = false;
      if (files.length && panel.classList.contains('open')) {
        $('.dl-body', panel).scrollTo({top: $('#dl-results').offsetTop - 12, behavior: reduced ? 'auto' : 'smooth'});
      }
    }
    function scanned(e) {
      if (phase !== 'searching') searching();
      busy(true, e.total ? Math.round(e.done / e.total * 100) + '%' : '…');
      status('Проверяю уроки: ' + e.done + ' из ' + e.total + (e.lesson ? ' · ' + e.lesson : ''));
    }
    function fromChat(course) {
      if (course) url.value = course;
      automatic = true;
      searching();
    }
    function logged() {
      connected = true;
      show();
      fromChat();
    }

    function item(d) {
      if (phase !== 'loading' && phase !== 'stopping') begin();
      const row = [...$('#dl-list').children].find((r) => r.dataset.url === d.url);
      if (!row) return;
      row.classList.remove('pending', 'done', 'error');
      row.classList.add(d.status === 'done' ? 'done' : d.status === 'error' ? 'error' : 'pending');
      $('.dl-s', row).textContent = d.status === 'done' ? '✓' : d.status === 'error' ? 'ошибка' : '';
      if (d.path) row.title = d.path;
      indeterminate(false);
      const pct = barPct(d);
      $('#dl-bar').style.width = (pct * 100).toFixed(1) + '%';
      busy(true, Math.round(pct * 100) + '%');
      const s = statsText(d);
      status(`Скачано ${d.done} из ${d.total}` + (s ? '. ' + s : ''));
      meter(d);
    }
    function progress(d) {
      if (phase !== 'loading' && phase !== 'stopping') begin();
      indeterminate(false);
      const pct = barPct(d);
      $('#dl-bar').style.width = (pct * 100).toFixed(1) + '%';
      busy(true, Math.round(pct * 100) + '%');
      const s = statsText(d);
      if (s) status(s);
      meter(d);
    }
    function done(d) {
      automatic = false;
      const errors = listBox.querySelectorAll('.dl-item.error').length;
      const added = Math.max(0, d.done - errors);
      const intro = d.cancelled ? 'Остановлено.' : 'Готово.';
      const counts = ' Добавлено в базу знаний: ' + added + ' из ' + d.total + '.';
      setPhase('finished', intro + counts + (errors ? ' Ошибок: ' + errors + '.' : ''));
      if (added) {
        busy(true, '✓');
        badgeTimer = setTimeout(() => busy(false), 4000);
        loadLibrary();
      }
      dlStart = ema = 0;
      lastB = null;
    }
    dlUI = { renderTasks, item, progress, done, show, scanned, logged, failed, fromChat };
  }

  /* A chat command like «зайди на edpro и скачай файлы» starts the downloader instead of the model. */
  function downloadCommand(text) {
    const url = (text.match(/https?:\/\/my\.edprodpo\.ru\/course\/view\/\d+/i) || [])[0];
    if (url) return url;
    const wants = /(зайд|скач|загруз|забер|выгруз|сохран)/i.test(text);
    const site = /(сайт|edpro|edprodpo|edgepro|едпро|курс)/i.test(text);
    if (wants && site) return '';
    return null;
  }
  async function runDownloadCommand(text, url) {
    qInput.value = '';
    autosize();
    updateHasText();
    appendLive(questionEl(text));
    if (dlUI) { dlUI.show(); dlUI.fromChat(url); }
    const r = await call('chat_download', url);
    if (!r.ok) dlUI?.failed(r.error);
    else if (r.data.need_login) dlUI?.failed('Войдите в edpro в открывшемся окне.');
    const msg = !r.ok ? r.error
      : r.data.need_login
        ? 'Открыл отдельное окно для входа на edpro. Войдите в НЁМ (не в своём браузере) — загрузка начнётся автоматически. Если окно не появилось, нажмите «Войти на edpro» в панели «Загрузки».'
        : 'Запустил загрузку с edpro. Прогресс — в панели «Загрузки», файлы добавятся в базу знаний приложения.';
    const note = el('article', 'msg a explain');
    note.innerHTML = '<div class="a-head"><span class="badge info"><span>Чат</span></span></div><div class="x-text rt"></div>';
    richBlocks($('.x-text', note), msg);
    appendLive(note);
    scrollDown();
  }

  /* ----------------------------------------------------------- settings */
  const settingsPanel = $('#settings');
  function fillSettings() {
    buildExtraKeys();
    buildVoice();
    const s = S.settings;
    $('#model-id').value = s.model_id;
    $('#base-url').value = s.base_url;
    $('#explain-toggle').checked = s.explain !== false;
    $('#memory-select').value = String(s.memory_turns === undefined ? 3 : s.memory_turns);
    if ($('#memory-select').value !== String(s.memory_turns)) $('#memory-select').value = '3';
    $('#model-hint').textContent = 'ID из каталога сервиса, обычно вида vendor/model. В интерфейсе: ' + s.model_label;
    $('#key-mask').textContent = s.key_mask;
    $('#key-input').value = '';
    $('#key-block').dataset.mode = s.has_key ? 'view' : 'edit';
    const shown = S.scale || s.scale || 1;                    // the size that is really applied
    $('#scale-input').value = String(Math.round(shown * 100));
    $('#scale-value').textContent = Math.round(shown * 100) + '%';
    $('#key-safe').textContent = s.key_protected
      ? 'Ключ API хранится в зашифрованном виде (защита Windows) и работает только под вашей учётной записью.'
      : 'Ключ API хранится в файле настроек на этом компьютере.';
    $('#version-line').textContent = 'Версия ' + S.version;
    const vl = $('#version-line');
    if (vl && !vl._wn) { vl._wn = true; vl.style.cursor = 'pointer'; vl.title = 'Что нового в этой версии'; vl.addEventListener('click', openWhatsNew); }
    $('#price-in').value = s.price_in ? String(s.price_in) : store.get('nc-price-in', '');
    $('#price-out').value = s.price_out ? String(s.price_out) : store.get('nc-price-out', '');
    fillExtraKeys();
    fillVoice();
    fillHotkeys();
    setResult('');
  }
  /* ------------------------------------------------------ extra keys: the service key
     A separate key (address, model, prices) for the small jobs: names of sessions and files, descriptions of files.
     The main key keeps answering the questions. The block is added to the settings page by this code. */
  const XK = 'service';
  const xkSlot = () => ((S.settings && S.settings.extra_keys) || []).find((x) => x.id === XK) || { id: XK, enabled: false, has_key: false, key_mask: '', base_url: '', model_id: '', price_in: 0, price_out: 0 };
  function xkStyle() {
    const st = document.createElement('style');
    st.textContent = `
      .xk-card { border-radius: 16px; background: var(--surface-2); box-shadow: inset 0 0 0 1px var(--border); overflow: hidden; transition: box-shadow .4s var(--ease); }
      .xk-card:focus-within { box-shadow: inset 0 0 0 1px color-mix(in srgb, var(--accent) 55%, var(--border)); }
      .xk-head { display: flex; align-items: center; gap: 12px; padding: 12px 14px; cursor: pointer; user-select: none; -webkit-user-select: none; }
      .xk-head:focus-visible { outline: 2px solid var(--accent); outline-offset: -2px; border-radius: 16px; }
      .xk-ico svg { width: 20px; height: 20px; color: var(--accent); }
      .xk-ttl { flex: 1; min-width: 0; display: flex; flex-direction: column; gap: 2px; }
      .xk-ttl b { font-weight: 600; } .xk-ttl small { color: var(--text-2); font-size: 12px; }
      .xk-state { flex: none; font-size: 11.5px; padding: 3px 9px; border-radius: 99px; background: var(--surface); color: var(--text-2); transition: background-color .4s var(--ease), color .4s var(--ease); }
      .xk-card[data-on="1"] .xk-state { background: color-mix(in srgb, var(--accent) 16%, transparent); color: var(--accent); }
      .xk-chev svg { width: 18px; height: 18px; transition: transform .55s var(--spring); }
      .xk-card[data-open="1"] .xk-chev svg { transform: rotate(180deg); }
      .xk-fold { display: grid; grid-template-rows: 0fr; transition: grid-template-rows .6s var(--spring); }
      .xk-card[data-open="1"] .xk-fold { grid-template-rows: 1fr; }
      .xk-body { overflow: hidden; min-height: 0; padding: 0 14px; opacity: 0; transition: opacity .35s var(--ease), padding .5s var(--ease); }
      .xk-card[data-open="1"] .xk-body { padding: 4px 14px 16px; opacity: 1; }
      .xk-sw { position: relative; flex: none; width: 44px; height: 25px; cursor: pointer; }
      .xk-sw input { position: absolute; inset: 0; opacity: 0; margin: 0; cursor: pointer; }
      .xk-sw span { position: absolute; inset: 0; border-radius: 99px; background: var(--surface); box-shadow: inset 0 0 0 1px var(--border); transition: background-color .4s var(--ease); pointer-events: none; }
      .xk-sw span::after { content: ""; position: absolute; left: 3px; top: 3px; width: 19px; height: 19px; border-radius: 50%; background: #fff; box-shadow: 0 2px 5px rgba(0,0,0,.3); transition: transform .5s var(--spring); }
      .xk-sw input:checked + span { background: var(--accent); }
      .xk-sw input:checked + span::after { transform: translateX(19px); }
      .xk-sw input:focus-visible + span { outline: 2px solid var(--accent); outline-offset: 2px; }
      .xk-row { margin-top: 12px; } .xk-row > .lbl { display: block; margin-bottom: 6px; }
      .xk-line { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; } .xk-line .field { flex: 1 1 220px; min-width: 220px; }
      .xk-prices { display: grid; grid-template-columns: 1fr 1fr; gap: 8px; flex: 1; min-width: 220px; }
      .xk-eye { flex: none; }
      .xk-ta { width: 100%; min-height: 86px; resize: vertical; border: 0; outline: 0; border-radius: 12px; padding: 10px 12px; font: inherit; font-size: 13px; line-height: 1.5;
        color: var(--text); background: var(--surface); box-shadow: inset 0 0 0 1px var(--border); transition: box-shadow .3s var(--ease); }
      .xk-ta:focus { box-shadow: inset 0 0 0 1.5px var(--accent); }
      .xk-tools { display: flex; justify-content: space-between; align-items: center; gap: 10px; margin-top: 6px; }
      .xk-note { font-size: 12px; color: var(--text-2); }
      @media (prefers-reduced-motion: reduce) { .xk-fold, .xk-chev svg, .xk-body, .xk-sw span, .xk-sw span::after { transition: none; } }`;
    document.head.appendChild(st);
  }
  function buildExtraKeys() {
    if ($('#xk-block')) return;
    const iface = $('#appearance-heading');
    const prices = $('#price-out') && $('#price-out').closest('.set-group');
    const anchor = iface || (prices && prices.nextElementSibling);
    if (!anchor) return;
    xkStyle();
    const block = el('div', 'xk-block');
    block.id = 'xk-block';
    block.innerHTML = `
      <div class="divider"><b class="dot"></b><span>Дополнительные ключи</span></div>
      <div class="set-group">
        <div class="xk-card" id="xk-card" data-open="1">
          <div class="xk-head" id="xk-head" role="button" tabindex="0" aria-expanded="true" aria-controls="xk-fold">
            <span class="xk-ico">${ICONS.spark}</span>
            <span class="xk-ttl"><b>Служебный ключ</b><small>Имена сессий и файлов, описания файлов</small></span>
            <span class="xk-state" id="xk-state"></span>
            <label class="xk-sw" title="Использовать этот ключ для служебных задач"><input id="xk-enabled" type="checkbox" aria-label="Использовать служебный ключ"><span></span></label>
            <span class="xk-chev">${ICONS.chevron}</span>
          </div>
          <div class="xk-fold" id="xk-fold"><div class="xk-body">
            <p class="hint">Основной ключ отвечает на вопросы. Этот ключ берёт на себя мелкие задачи, чтобы они не тратили дорогую модель. Пустые адрес и модель значат «как у основного».</p>
            <div class="xk-row"><label class="lbl" for="xk-key">Ключ API</label>
              <div class="xk-line"><div class="field"><input id="xk-key" type="password" autocomplete="off" spellcheck="false"></div>
                <button id="xk-eye" class="icon-btn xk-eye" type="button" title="Показать ключ" aria-label="Показать ключ">${ICONS.eye}</button>
                <button id="xk-clear" class="kb-link" type="button">Удалить ключ</button></div></div>
            <div class="xk-row"><label class="lbl" for="xk-url">Адрес сервиса</label>
              <div class="xk-line"><div class="field"><input id="xk-url" type="text" autocomplete="off" spellcheck="false"></div>
                <button id="xk-detect" class="btn btn-soft sm" type="button">Определить провайдера</button></div></div>
            <div class="xk-row"><label class="lbl" for="xk-model">Модель</label>
              <div class="field"><input id="xk-model" type="text" autocomplete="off" spellcheck="false"></div></div>
            <div class="xk-row"><label class="lbl">Цена за 1 млн токенов, рублей</label>
              <div class="xk-line"><div class="xk-prices">
                  <div class="field"><input id="xk-pin" type="text" inputmode="decimal" autocomplete="off" placeholder="вход"></div>
                  <div class="field"><input id="xk-pout" type="text" inputmode="decimal" autocomplete="off" placeholder="выход"></div></div>
                <button id="xk-price" class="btn btn-soft sm" type="button">Определить цены</button></div></div>
            <div class="xk-row xk-line"><button id="xk-test" class="btn btn-soft sm" type="button">Проверить соединение</button><span id="xk-result" class="result"></span></div>
            <div class="xk-row"><label class="xk-line" for="xk-namefiles" style="cursor:pointer"><span class="xk-sw"><input id="xk-namefiles" type="checkbox"><span></span></span>
                <span>Давать файлам имена: русское для меня, английское для модели</span></label>
              <p class="hint">Когда вы нажимаете «Описать файлы», у каждого файла появляется понятное русское имя. Оригинальное имя видно в подсказке. Модель в ссылках на источники видит короткое английское.</p></div>
            <div class="xk-row"><label class="lbl" for="xk-p-session">Запрос для имени сессии</label>
              <textarea id="xk-p-session" class="xk-ta" spellcheck="false"></textarea>
              <div class="xk-tools"><span class="xk-note">Пусто: стандартный запрос (он показан серым).</span><button id="xk-r-session" class="kb-link" type="button">Сбросить</button></div></div>
            <div class="xk-row"><label class="lbl" for="xk-p-file">Запрос для имён файлов</label>
              <textarea id="xk-p-file" class="xk-ta" spellcheck="false"></textarea>
              <div class="xk-tools"><span class="xk-note">Ответ всегда просим в виде {"ru": …, "en": …}.</span><button id="xk-r-file" class="kb-link" type="button">Сбросить</button></div></div>
          </div></div>
        </div>
      </div>`;
    anchor.before(block);
    const card = $('#xk-card');
    const open = (on, save = true) => {
      card.dataset.open = on ? '1' : '0';
      $('#xk-head').setAttribute('aria-expanded', String(on));
      if (save) store.set('nc-xk-open', on ? '1' : '0');
    };
    open(store.get('nc-xk-open', '1') !== '0', false);
    $('#xk-head').addEventListener('click', (e) => { if (!e.target.closest('.xk-sw')) open(card.dataset.open !== '1'); });
    $('#xk-head').addEventListener('keydown', (e) => {
      if ((e.key === 'Enter' || e.key === ' ') && e.target === $('#xk-head')) { e.preventDefault(); open(card.dataset.open !== '1'); }
    });
    $('#xk-enabled').addEventListener('change', xkState);
    $('#xk-key').addEventListener('input', xkState);
    $('#xk-eye').addEventListener('click', xkEye);
    $('#xk-clear').addEventListener('click', xkClear);
    $('#xk-detect').addEventListener('click', xkDetect);
    $('#xk-price').addEventListener('click', xkPrice);
    $('#xk-test').addEventListener('click', xkTest);
    $('#xk-r-session').addEventListener('click', () => { $('#xk-p-session').value = ''; });
    $('#xk-r-file').addEventListener('click', () => { $('#xk-p-file').value = ''; });
  }
  function xkState() {
    const slot = xkSlot(), typed = $('#xk-key').value.trim(), on = $('#xk-enabled').checked, hasKey = !!typed || slot.has_key;
    const card = $('#xk-card');
    card.dataset.on = on && hasKey ? '1' : '0';
    $('#xk-state').textContent = !hasKey ? 'Нет ключа' : on ? 'Включён' : 'Выключен';
    $('#xk-clear').hidden = !slot.has_key;
  }
  function fillExtraKeys() {
    if (!$('#xk-block')) return;
    const s = S.settings, slot = xkSlot(), def = s.prompt_defaults || {};
    $('#xk-enabled').checked = !!slot.enabled;
    $('#xk-key').value = '';
    $('#xk-key').type = 'password';
    $('#xk-key').placeholder = slot.has_key ? slot.key_mask + '  (сохранён, вставьте новый, чтобы заменить)' : 'Вставьте ключ';
    $('#xk-eye').innerHTML = ICONS.eye;
    $('#xk-url').value = slot.base_url || '';
    $('#xk-url').placeholder = s.base_url || '';
    $('#xk-model').value = slot.model_id || '';
    $('#xk-model').placeholder = s.model_id || '';
    $('#xk-pin').value = slot.price_in ? String(slot.price_in) : '';
    $('#xk-pout').value = slot.price_out ? String(slot.price_out) : '';
    $('#xk-namefiles').checked = s.name_files !== false;
    $('#xk-p-session').value = s.prompt_session_title || '';
    $('#xk-p-session').placeholder = def.session_title || '';
    $('#xk-p-file').value = s.prompt_file_name || '';
    $('#xk-p-file').placeholder = def.file_name || '';
    setXk('');
    xkState();
  }
  function extraValues() {
    if (!$('#xk-block')) return {};
    const num = (v) => parseFloat(String(v).replace(',', '.')) || 0;
    const slot = { id: XK, enabled: $('#xk-enabled').checked, base_url: $('#xk-url').value.trim(), model_id: $('#xk-model').value.trim(),
      price_in: num($('#xk-pin').value), price_out: num($('#xk-pout').value) };
    const key = $('#xk-key').value.trim();
    if (key) slot.api_key = key;
    return { extra_keys: [slot], prompt_session_title: $('#xk-p-session').value.trim(), prompt_file_name: $('#xk-p-file').value.trim(), name_files: $('#xk-namefiles').checked };
  }
  const xkCreds = () => {
    const c = { slot: XK, base_url: $('#xk-url').value.trim(), model_id: $('#xk-model').value.trim() };
    const key = $('#xk-key').value.trim();
    if (key) c.api_key = key;                            // a key typed here is used before it is saved
    return c;
  };
  function setXk(text, kind) {
    const r = $('#xk-result');
    r.classList.remove('show');
    if (!text) return;
    setTimeout(() => { r.textContent = text; r.className = 'result ' + (kind || '') + ' show'; }, 120);
  }
  async function xkEye() {                               // the eye: show or hide the key
    const input = $('#xk-key'), btn = $('#xk-eye');
    if (input.type === 'password') {
      if (!input.value && xkSlot().has_key) {
        const r = await call('extra_key_reveal', XK);
        if (!r.ok) return setXk(r.error, 'bad');
        input.value = r.data;
        xkState();
      }
      input.type = 'text';
      btn.innerHTML = ICONS.eyeOff;
      btn.title = 'Скрыть ключ';
    } else {
      input.type = 'password';
      btn.innerHTML = ICONS.eye;
      btn.title = 'Показать ключ';
    }
  }
  async function xkClear() {
    const r = await call('save_settings', { extra_keys: [{ id: XK, clear_key: true }] });
    if (!r.ok) return setXk(r.error, 'bad');
    S.settings = r.data;
    syncTtsFlag();
    fillExtraKeys();
    setXk('Ключ удалён, служебные задачи снова идут через основной.', 'ok');
  }
  async function xkDetect() {
    const btn = $('#xk-detect');
    btn.disabled = true;
    setXk('Определяю сервис…');
    const r = await call('detect_provider', xkCreds());
    btn.disabled = false;
    if (!r.ok) return setXk(r.error, 'bad');
    $('#xk-url').value = r.data.base_url;
    setXk(`Похоже на ${r.data.provider}. Адрес подставлен: ${r.data.base_url}`, 'ok');
    if ($('#xk-model').value.trim() || S.settings.model_id) xkPrice(true);
  }
  async function xkPrice(silent) {
    const btn = $('#xk-price');
    btn.disabled = true;
    if (silent !== true) setXk('');
    const r = await call('model_prices', xkCreds());
    btn.disabled = false;
    if (!r.ok) { if (silent !== true) setXk(r.error, 'bad'); return; }
    $('#xk-pin').value = String(r.data.in);
    $('#xk-pout').value = String(r.data.out);
    const cur = r.data.currency && r.data.currency !== 'RUB' ? ' ' + r.data.currency : ' ₽';
    setXk(`Цены подставлены: вход ${r.data.in}${cur}, выход ${r.data.out}${cur}. Нажмите «Сохранить».`, 'ok');
  }
  async function xkTest() {
    const btn = $('#xk-test');
    btn.disabled = true;
    setXk('');
    const r = await call('test_connection', xkCreds());
    btn.disabled = false;
    setXk(r.ok ? r.data : r.error, r.ok ? 'ok' : 'bad');
  }


  /* ------------------------------------------------------ voice settings (v1.5)
     The «Озвучка» block of the settings page. Everything is chosen from lists (the model, then that model's
     voices); the price and the daily limit are numbers; a typed model or voice is still possible («Другая…»).
     The model id is saved in the «voice» key slot, the rest in the ordinary settings. */
  const VC = 'voice', VC_OTHER = '__other', VC_NONE = '';
  const vc = { catalog: null, model: '', voice: '', prevCatalogPrice: null };
  const vcSlot = () => ((S.settings && S.settings.extra_keys) || []).find((x) => x.id === VC) || { id: VC, enabled: false, has_key: false, key_mask: '', base_url: '', model_id: '' };
  const CHECK_SVG = '<svg class="dd-check" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M5 12.5l4.5 4.5L19 7.5" pathLength="1"/></svg>';
  /* A dropdown with the look of the settings page's own one. The list is a separate layer on the page (fixed, not
     inside the settings panel), so it is never cut off by the panel, and it opens the same way every time: below
     the button if it fits there, otherwise above, with the height trimmed to the room that is left. */
  function makeDropdown(ariaLabel, onChange) {
    const root = el('div', 'field dd vc-dd');
    root.innerHTML = `<button class="dd-btn" type="button" aria-haspopup="listbox" aria-expanded="false"><span class="dd-label"></span>
      <svg class="dd-chev" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="M6 9l6 6 6-6"/></svg></button>`;
    const btn = $('.dd-btn', root), label = $('.dd-label', root);
    btn.setAttribute('aria-label', ariaLabel);
    const uid = 'vc-list-' + Math.random().toString(36).slice(2, 8);
    btn.setAttribute('aria-controls', uid);
    let opts = [], value = '', active = -1, menu = null, items = [], handlers = null;
    const isOpen = () => !!menu;
    const paintLabel = (anim) => {
      const cur = opts.find((o) => o.value === value) || opts[0];
      const txt = cur ? cur.label : '';
      if (label.textContent === txt) return;
      label.textContent = txt;
      if (anim && !reduced) { label.classList.remove('swap'); void label.offsetWidth; label.classList.add('swap'); }
    };
    const place = () => {
      if (!menu) return;
      const r = btn.getBoundingClientRect(), pad = 10, gap = 6;
      const width = Math.min(Math.max(r.width, 300), window.innerWidth - 2 * pad);
      menu.style.width = width + 'px';
      menu.style.maxHeight = 'none';
      const natural = menu.scrollHeight, cap = 300;
      const below = window.innerHeight - r.bottom - pad - gap, above = r.top - pad - gap;
      const down = below >= Math.min(natural, 220) || below >= above;
      const h = Math.max(96, Math.min(natural, cap, down ? below : above));
      menu.style.maxHeight = h + 'px';
      menu.style.left = Math.max(pad, Math.min(r.left, window.innerWidth - width - pad)) + 'px';
      menu.style.top = (down ? r.bottom + gap : r.top - gap - Math.min(h, natural)) + 'px';
      menu.classList.toggle('up', !down);
    };
    const setActive = (i) => {
      active = i;
      items.forEach((li, k) => li.classList.toggle('active', k === i));
      if (i >= 0 && items[i]) { items[i].scrollIntoView({ block: 'nearest' }); btn.setAttribute('aria-activedescendant', items[i].id); }
    };
    const close = (focusBtn) => {
      if (!menu) return;
      const m = menu;
      menu = null;
      items = [];
      active = -1;
      document.removeEventListener('pointerdown', handlers.down, true);
      document.removeEventListener('scroll', handlers.scroll, true);
      window.removeEventListener('resize', handlers.away);
      root.classList.remove('open');
      btn.setAttribute('aria-expanded', 'false');
      btn.removeAttribute('aria-activedescendant');
      m.classList.remove('in');
      setTimeout(() => m.remove(), reduced ? 0 : 200);
      if (focusBtn) btn.focus();
    };
    const choose = (i) => {
      const v = opts[i].value, changed = v !== value;
      value = v;
      paintLabel(true);
      close(true);
      if (changed && onChange) onChange(v);
    };
    const open = () => {
      if (menu || !opts.length) return;
      menu = el('div', 'vc-pop');
      menu.id = uid;
      menu.setAttribute('role', 'listbox');
      menu.setAttribute('aria-label', ariaLabel);
      items = opts.map((o, i) => {
        const li = el('div', 'vc-opt');
        li.setAttribute('role', 'option');
        li.id = uid + '-' + i;
        li.setAttribute('aria-selected', o.value === value ? 'true' : 'false');
        li.innerHTML = `<span class="vc-opt-main"><span class="vc-opt-name"></span><small class="vc-opt-hint"></small></span>${CHECK_SVG}`;
        $('.vc-opt-name', li).textContent = o.label;
        $('.vc-opt-hint', li).textContent = o.hint || '';
        li.addEventListener('pointermove', () => { if (active !== i) setActive(i); });
        li.addEventListener('click', () => choose(i));
        menu.append(li);
        return li;
      });
      menu.style.visibility = 'hidden';
      document.body.append(menu);
      place();
      menu.style.visibility = '';
      root.classList.add('open');
      btn.setAttribute('aria-expanded', 'true');
      setActive(Math.max(0, opts.findIndex((o) => o.value === value)));
      handlers = {
        down: (e) => { if (!root.contains(e.target) && !(menu && menu.contains(e.target))) close(); },
        scroll: (e) => { if (menu && !menu.contains(e.target)) close(); },
        away: () => close(),
      };
      document.addEventListener('pointerdown', handlers.down, true);
      document.addEventListener('scroll', handlers.scroll, true);
      window.addEventListener('resize', handlers.away);
      requestAnimationFrame(() => { if (menu) menu.classList.add('in'); });
    };
    btn.addEventListener('click', () => (isOpen() ? close() : open()));
    btn.addEventListener('keydown', (e) => {
      const n = items.length, k = e.key;
      if (k === 'ArrowDown' || k === 'ArrowUp') { e.preventDefault(); if (!isOpen()) return open(); setActive((active + (k === 'ArrowDown' ? 1 : -1) + n) % n); }
      else if (k === 'Home' || k === 'End') { if (isOpen()) { e.preventDefault(); setActive(k === 'Home' ? 0 : n - 1); } }
      else if (k === 'Enter' || k === ' ') { e.preventDefault(); if (isOpen()) choose(active < 0 ? 0 : active); else open(); }
      else if (k === 'Escape') { if (isOpen()) { e.preventDefault(); e.stopPropagation(); close(true); } }
      else if (k === 'Tab') close();
    });
    const panel = $('#settings');
    if (panel) new MutationObserver(() => { if (!panel.classList.contains('open')) close(); }).observe(panel, { attributes: true, attributeFilter: ['class'] });
    return {
      root,
      get value() { return value; },
      open, close,
      set(options, v) {
        close();
        opts = options;
        value = options.some((o) => o.value === v) ? v : (options[0] ? options[0].value : '');
        paintLabel(false);
      },
    };
  }
  const vcModels = () => (vc.catalog ? vc.catalog.models : []);
  const vcModelOpts = () => [
    { value: VC_NONE, label: 'Голос системы', hint: 'бесплатно' },
    ...vcModels().map((m) => ({ value: m.id, label: m.label, hint: m.price ? fmtNum(Math.round(m.price)) + ' ₽ / 1 млн' : 'цена в каталоге' })),
    { value: VC_OTHER, label: 'Другая модель…', hint: 'ввести ID' },
  ];
  const vcVoicesOf = (id) => {
    const m = vcModels().find((x) => x.id === id);
    if (m) return m.voices || [];
    const l = String(id || '').toLowerCase();
    const fam = vcModels().find((x) => x.voices && x.voices.length && ((l.includes('elevenlabs') && x.id.includes('elevenlabs')) || (l.startsWith('openai/') && x.id.startsWith('openai/'))));
    return fam ? fam.voices : [];
  };
  const vcVoiceOpts = (modelId) => [
    { value: VC_NONE, label: 'Стандартный голос', hint: 'выбирает сервис' },
    ...vcVoicesOf(modelId).map((v) => ({ value: v.id, label: v.name, hint: v.hint })),
    { value: VC_OTHER, label: 'Другой голос…', hint: 'ввести имя' },
  ];
  const vcEffModel = () => (vc.ddModel.value === VC_OTHER ? $('#vc-model-other').value.trim() : vc.ddModel.value);
  const vcEffVoice = () => (vc.ddVoice.value === VC_OTHER ? $('#vc-voice-other').value.trim() : vc.ddVoice.value);
  function vcFlash(node) { if (reduced) return; node.classList.remove('flash'); void node.offsetWidth; node.classList.add('flash'); }
  function vcModelChanged(fromUser) {
    const id = vcEffModel(), spoken = !!id;
    $('#vc-model-other-row').hidden = vc.ddModel.value !== VC_OTHER;
    const known = vcModels().find((m) => m.id === id);
    const priceBox = $('#vc-price');
    if (fromUser && known && known.price && (!priceBox.value || Number(String(priceBox.value).replace(',', '.')) === vc.prevCatalogPrice)) {
      priceBox.value = String(known.price);                       // the catalog price, unless the person typed their own
      vcFlash(priceBox);
    }
    vc.prevCatalogPrice = known && known.price ? known.price : null;
    const note = $('#vc-model-note');
    note.textContent = !spoken ? 'Читает голос Windows или macOS. Нужен русский голос в системе.'
      : known ? known.note + (known.price ? ` Цена из каталога polza.ai на ${vc.catalog.price_date.split('-').reverse().join('.')}: проверьте её у своего сервиса.` : '')
        : 'Модель не из списка: цену и голос укажите сами.';
    vc.ddVoice.set(vcVoiceOpts(id), vc.ddVoice.value === VC_OTHER ? VC_OTHER : (vcVoicesOf(id).some((v) => v.id === vc.ddVoice.value) ? vc.ddVoice.value : VC_NONE));
    $('#vc-voice-other-row').hidden = vc.ddVoice.value !== VC_OTHER;
    $('#vc-paid').hidden = !spoken;
    $('#vc-voice-row').hidden = !spoken;
  }
  function buildVoice() {
    if ($('#vc-block') || !$('#xk-block')) return;
    const st = document.createElement('style');
    st.textContent = '#vc-own-box{display:grid;grid-template-rows:0fr;transition:grid-template-rows .5s var(--ease)}#vc-own-box>div{overflow:hidden;min-height:0}#vc-own-box[data-open="1"]{grid-template-rows:1fr}@media (prefers-reduced-motion:reduce){#vc-own-box{transition:none}}';
    document.head.appendChild(st);
    const block = el('div', 'vc-block');
    block.id = 'vc-block';
    const sw = (id, text) => `<label class="xk-line vc-sw" for="${id}" style="cursor:pointer"><span class="xk-sw"><input id="${id}" type="checkbox"><span></span></span><span>${text}</span></label>`;
    block.innerHTML = `
      <div class="divider"><b class="dot"></b><span>Озвучка</span></div>
      <div class="set-group">
        <p class="hint">Кнопка «Слушать» под ответом читает его вслух. Голос системы бесплатный. Голос нейросети звучит живее, но платный: перед каждой озвучкой показывается цена, а готовые записи хранятся на диске и повторно не оплачиваются.</p>
        <div class="xk-row"><label class="lbl">Модель озвучки</label><div id="vc-model-slot"></div>
          <div class="xk-row" id="vc-model-other-row" hidden><div class="field"><input id="vc-model-other" type="text" autocomplete="off" spellcheck="false" placeholder="ID модели, например vendor/model"></div></div>
          <p class="hint vc-note" id="vc-model-note"></p></div>
        <div id="vc-paid">
          <div class="xk-row" id="vc-voice-row"><label class="lbl">Голос</label>
            <div class="vc-pair"><div id="vc-voice-slot"></div><button id="vc-preview" class="btn btn-soft sm vc-preview" type="button" title="Прослушать образец голоса">${ICONS.play}<span>Образец</span></button></div>
            <div class="xk-row" id="vc-voice-other-row" hidden><div class="field"><input id="vc-voice-other" type="text" autocomplete="off" spellcheck="false" placeholder="Имя голоса у этого сервиса"></div></div></div>
          <div class="vc-grid">
            <div class="xk-row"><label class="lbl" for="vc-price">Цена, ₽ за 1 млн знаков</label><div class="field"><input id="vc-price" type="text" inputmode="decimal" autocomplete="off" placeholder="0"></div></div>
            <div class="xk-row"><label class="lbl" for="vc-limit">Лимит на день, ₽</label><div class="field"><input id="vc-limit" type="text" inputmode="decimal" autocomplete="off" placeholder="Без лимита"></div></div>
          </div>
          <p class="hint">Цена нужна, чтобы показывать стоимость до озвучки и считать расходы. Её берут в каталоге вашего сервиса. Лимит не даст потратить на озвучку больше за день: когда он исчерпан, платная озвучка отказывает, а записи с диска продолжают играть.</p>
          ${sw('vc-confirm', 'Спрашивать подтверждение с ценой перед каждой платной озвучкой')}
          ${sw('vc-quote', 'Читать цитату после пояснения')}
          ${sw('vc-own', 'Озвучка у другого сервиса: свой ключ и адрес')}
          <div id="vc-own-box"><div>
            <div class="xk-row"><label class="lbl" for="vc-key">Ключ API озвучки</label><div class="field"><input id="vc-key" type="password" autocomplete="off" spellcheck="false"></div></div>
            <div class="xk-row"><label class="lbl" for="vc-url">Адрес сервиса озвучки</label><div class="field"><input id="vc-url" type="text" autocomplete="off" spellcheck="false"></div></div>
          </div></div>
          <div class="xk-row xk-line"><button id="vc-test" class="btn btn-soft sm" type="button">Проверить озвучку</button>
            <button id="vc-clear" class="kb-link" type="button">Удалить сохранённые записи</button></div>
        </div>
        <span id="vc-result" class="result"></span>
      </div>`;
    $('#xk-block').after(block);
    vc.ddModel = makeDropdown('Модель озвучки', () => vcModelChanged(true));
    vc.ddVoice = makeDropdown('Голос', () => { $('#vc-voice-other-row').hidden = vc.ddVoice.value !== VC_OTHER; });
    $('#vc-model-slot').append(vc.ddModel.root);
    $('#vc-voice-slot').append(vc.ddVoice.root);
    $('#vc-model-other').addEventListener('input', () => vcModelChanged(false));
    $('#vc-own').addEventListener('change', vcOwn);
    $('#vc-test').addEventListener('click', vcTest);
    $('#vc-preview').addEventListener('click', vcTest);
    $('#vc-clear').addEventListener('click', vcClear);
    vc.ddModel.set(vcModelOpts(), VC_NONE);
    vc.ddVoice.set(vcVoiceOpts(''), VC_NONE);
  }
  function vcOwn() { $('#vc-own-box').dataset.open = $('#vc-own').checked ? '1' : '0'; }
  function setVc(text, kind) {
    const r = $('#vc-result');
    r.classList.remove('show');
    if (!text) return;
    setTimeout(() => { r.textContent = text; r.className = 'result ' + (kind || '') + ' show'; }, 120);
  }
  async function fillVoice() {
    if (!$('#vc-block')) return;
    if (!vc.catalog) {
      const r = await call('tts_catalog');
      if (r.ok && r.data) vc.catalog = r.data;
      else vc.catalog = { models: [], price_date: '2026-11-06' };
    }
    const s = S.settings, slot = vcSlot();
    const known = vcModels().some((m) => m.id === slot.model_id);
    vc.ddModel.set(vcModelOpts(), !slot.model_id ? VC_NONE : known ? slot.model_id : VC_OTHER);
    $('#vc-model-other').value = known ? '' : (slot.model_id || '');
    const voices = vcVoicesOf(slot.model_id);
    const vKnown = !s.tts_voice || voices.some((v) => v.id === s.tts_voice);
    vc.ddVoice.set(vcVoiceOpts(slot.model_id), !s.tts_voice ? VC_NONE : vKnown ? s.tts_voice : VC_OTHER);
    $('#vc-voice-other').value = vKnown ? '' : s.tts_voice;
    $('#vc-price').value = s.tts_price ? String(s.tts_price).replace('.', ',') : '';
    $('#vc-limit').value = s.tts_daily_limit ? String(s.tts_daily_limit).replace('.', ',') : '';
    $('#vc-confirm').checked = s.tts_confirm !== false;
    $('#vc-quote').checked = s.tts_read_quote !== false;
    $('#vc-own').checked = !!slot.enabled;
    $('#vc-key').value = '';
    $('#vc-key').placeholder = slot.has_key ? slot.key_mask + '  (сохранён, вставьте новый, чтобы заменить)' : 'Вставьте ключ';
    $('#vc-url').value = slot.base_url || '';
    $('#vc-url').placeholder = s.base_url || '';
    vc.prevCatalogPrice = (vcModels().find((m) => m.id === slot.model_id) || {}).price || null;
    vcOwn();
    vcModelChanged(false);
    setVc('');
    syncTtsFlag();
  }
  /* Adds the voice settings to the values the page saves. */
  function voiceMerge(v) {
    if (!$('#vc-block') || !vc.ddModel) return v;
    const own = $('#vc-own').checked;
    const slot = { id: VC, enabled: own, base_url: own ? $('#vc-url').value.trim() : '', model_id: vcEffModel() };
    const key = $('#vc-key').value.trim();
    if (key) slot.api_key = key;
    v.extra_keys = [...(v.extra_keys || []), slot];
    v.tts_voice = vcEffVoice();
    v.tts_price = $('#vc-price').value.trim();
    v.tts_daily_limit = $('#vc-limit').value.trim();
    v.tts_confirm = $('#vc-confirm').checked;
    v.tts_read_quote = $('#vc-quote').checked;
    return v;
  }
  async function vcTest() {
    ttsStop(true);
    const btns = [$('#vc-test'), $('#vc-preview')];
    btns.forEach((b) => { b.disabled = true; });
    setVc('Запрашиваю образец…');
    const r = await call('tts_test', { own: $('#vc-own').checked, api_key: $('#vc-key').value.trim(), base_url: $('#vc-url').value.trim(),
      model_id: vcEffModel(), voice: vcEffVoice() });
    btns.forEach((b) => { b.disabled = false; });
    if (!r.ok) return setVc(r.error, 'bad');
    try {
      const url = ttsBlobUrl(r.data), a = new Audio(url);
      a.onended = () => URL.revokeObjectURL(url);
      await a.play();
      const pr = Number(String($('#vc-price').value).replace(',', '.')) || 0;
      setVc('Работает. Образец стоил ' + (pr ? fmtRub(((r.data.chars || 0) * pr) / 1e6) : fmtSigns(r.data.chars || 0)) + '. Если слышите голос, нажмите «Сохранить».', 'ok');
    } catch (e) { setVc('Сервис ответил, но звук не воспроизвёлся. Попробуйте другую модель.', 'bad'); }
  }
  async function vcClear() {
    const r = await call('tts_clear_cache');
    setVc(r.ok ? (r.data ? 'Удалено записей: ' + r.data + '. Повторное прослушивание снова будет платным.' : 'Сохранённых записей нет.') : r.error, r.ok ? 'ok' : 'bad');
  }

  /* ------------------------------------------------ adjustable widths (v1.5.2)
     The sidebar and the two drawers (settings; statistics and the other side panels) have a handle on their inner
     edge: drag it, use the arrow keys (Shift = bigger steps, Home / End = narrowest / widest) or double-click to go
     back to the usual width. The width is remembered. The page may be zoomed (the interface scale), so pointer
     distances are divided by the zoom before they become CSS pixels. */
  const zoomK = (n) => { const r = n.getBoundingClientRect(); return n.offsetWidth && r.width ? r.width / n.offsetWidth : 1; };
  function makeResizer(cfg) {
    const host = cfg.host;
    if (!host || host.querySelector(':scope > .resizer')) return;
    const h = el('div', 'resizer ' + (cfg.edge === 'left' ? 'r-left' : 'r-right'));
    h.setAttribute('role', 'separator');
    h.setAttribute('aria-orientation', 'vertical');
    h.setAttribute('aria-label', cfg.label);
    h.title = cfg.label + ': потяните или используйте стрелки. Двойной щелчок — сброс (Enter)';
    h.tabIndex = 0;
    h.innerHTML = '<i class="rz-line"></i><i class="rz-grip"><b></b><b></b><b></b></i><span class="rz-tip" aria-hidden="true"></span>';
    host.append(h);
    const tip = $('.rz-tip', h);
    const maxPx = () => Math.max(cfg.min, Math.min(cfg.maxAbs, Math.floor(($('#stage').clientWidth || window.innerWidth / zoomK(host)) - cfg.reserve)));
    const clamp = (v) => Math.round(Math.min(maxPx(), Math.max(cfg.min, v)));
    const current = () => host.offsetWidth || width || cfg.def;      // the real width if it can be measured, else what was set
    let width = parseFloat(store.get(cfg.key, ''));
    width = Number.isFinite(width) && width > 0 ? width : null;
    const apply = (px) => {
      width = px == null ? null : clamp(px);
      if (width == null) cfg.target.style.removeProperty(cfg.cssVar); else cfg.target.style.setProperty(cfg.cssVar, width + 'px');
      h.setAttribute('aria-valuemin', String(cfg.min));
      h.setAttribute('aria-valuemax', String(maxPx()));
      h.setAttribute('aria-valuenow', String(width == null ? current() : width));
      tip.textContent = (width == null ? current() : width) + ' px';
    };
    const save = () => {
      preferred = width;
      store.set(cfg.key, width == null ? '' : String(width));
    };
    const flash = () => { h.classList.add('tip'); clearTimeout(h._t); h._t = setTimeout(() => h.classList.remove('tip'), 900); };
    let preferred = width;
    let drag = null;
    h.addEventListener('pointerdown', (e) => {
      if (e.button) return;
      e.preventDefault();
      h.focus({ preventScroll: true });
      drag = { x: e.clientX, w: current(), k: zoomK(host) };
      try { h.setPointerCapture(e.pointerId); } catch (err) { /* not everywhere */ }
      h.classList.add('drag');
      document.documentElement.classList.add('resizing');
    });
    h.addEventListener('pointermove', (e) => {
      if (!drag) return;
      const dx = (e.clientX - drag.x) / drag.k;
      if (!drag.moved && !dx) return;
      drag.moved = true;
      apply(drag.w + (cfg.edge === 'left' ? -dx : dx));
      tip.textContent = width + ' px';
    });
    const end = () => {
      if (!drag) return;
      const moved = drag.moved;
      drag = null;
      h.classList.remove('drag');
      document.documentElement.classList.remove('resizing');
      if (!moved) return;
      save();
      flash();
    };
    h.addEventListener('pointerup', end);
    h.addEventListener('pointercancel', end);
    h.addEventListener('lostpointercapture', end);
    h.addEventListener('dblclick', () => {
      const root = document.documentElement;
      root.classList.add('snap');
      apply(null);
      save();
      flash();
      setTimeout(() => root.classList.remove('snap'), 560);
    });
    h.addEventListener('keydown', (e) => {
      const grow = cfg.edge === 'left' ? 'ArrowLeft' : 'ArrowRight', shrink = cfg.edge === 'left' ? 'ArrowRight' : 'ArrowLeft';
      const step = e.shiftKey ? 96 : 24;
      let next = null;
      if (e.key === grow) next = current() + step;
      else if (e.key === shrink) next = current() - step;
      else if (e.key === 'Home') next = cfg.min;
      else if (e.key === 'End') next = maxPx();
      else if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); h.dispatchEvent(new MouseEvent('dblclick')); return; }
      if (next == null) return;
      e.preventDefault();
      apply(next);
      save();
      flash();
    });
    const fit = () => { if (!drag && !$('#stage').hasAttribute('data-zooming')) apply(preferred); };
    window.addEventListener('nc-scale-end',fit);
    window.addEventListener('resize', fit);
    if (window.ResizeObserver) new ResizeObserver(fit).observe($('#stage'));
    apply(width);
    h.addEventListener('focus', flash);
  }
  function initResizers() {
    const app = $('#app');
    const common = { reserve: 0 };
    makeResizer({ ...common, host: $('#sidebar'), target: app, cssVar: '--sb-w', key: 'nc-w-sidebar', edge: 'right', label: 'Ширина левой панели', min: 210, maxAbs: 560, def: 290, reserve: 620 });
    makeResizer({ ...common, host: $('#settings'), target: $('#settings'), cssVar: '--pw', key: 'nc-w-settings', edge: 'left', label: 'Ширина настроек', min: 340, maxAbs: 980, def: 420, reserve: 80 });
    makeResizer({ ...common, host: $('#side'), target: $('#side'), cssVar: '--pw', key: 'nc-w-side', edge: 'left', label: 'Ширина панели', min: 360, maxAbs: 1100, def: 520, reserve: 80 });
  }

  /* ---------------------------------------------- speech in the statistics panel (v1.5) */
  async function buildVoiceStats(body, sp, hasPrice) {
    const chart=$('#market',body);
    const r = await call('tts_stats');
    if (!r.ok || !r.data || !chart?.isConnected) return;
    const st = r.data, t = st.total;
    if (!t.calls && !t.hit && !ttsReady()) return;
    body.append(el('div', 'divider', '<b class="dot"></b><span>Озвучка</span>'));
    const grid = el('div', 'stat-grid');
    const cards = [
      ['Озвучено', t.chars, (x) => fmtNum(Math.round(x)), 'знаков, ' + fmtNum(t.calls) + ' ' + plural(t.calls, ['запрос', 'запроса', 'запросов'])],
      ['Потрачено', st.price > 0 ? t.rub : t.chars, st.price > 0 ? (x) => fmtRub(x) : (x) => fmtNum(Math.round(x)), st.price > 0 ? (t.per_1k ? fmtRub(t.per_1k) + ' за 1000 знаков' : 'пока ничего') : 'знаков, цена не указана'],
      ['Сэкономил кэш', st.price > 0 ? t.saved_rub : t.hit, st.price > 0 ? (x) => fmtRub(x) : (x) => fmtNum(Math.round(x)), t.hit_share + '% повторов бесплатно'],
    ];
    cards.forEach(([label, v, f, small], i) => {
      const c = el('div', 'stat-card sm vs-card', '<b></b><small></small><span></span>');
      c.style.setProperty('--i', i);
      countUp($('b', c), v, f);
      $('small', c).textContent = small;
      $('span', c).textContent = label;
      grid.append(c);
    });
    body.append(grid);
    if (st.limit > 0) {                                              // today against the daily limit
      const pct = Math.min(100, (st.today / st.limit) * 100);
      const g = el('div', 'vs-gauge' + (pct >= 100 ? ' over' : pct >= 80 ? ' warn' : ''), '<div class="vs-gh"><span>Сегодня</span><b></b></div><div class="tp-bar"><i></i></div>');
      $('b', g).textContent = fmtRub(st.today) + ' из ' + fmtRub(st.limit);
      g.style.setProperty('--w', pct + '%');
      body.append(g);
    }
    const key = st.price > 0 ? 'rub' : 'chars', maxd = Math.max(1e-9, ...st.days.map((x) => x[key]));
    const sk = el('div', 'spark spend vs-spark');
    st.days.forEach((x, i) => {
      const col = el('div', x[key] ? '' : 'zero');
      col.style.height = (x[key] ? Math.max(8, (100 * x[key]) / maxd) : 4) + '%';
      col.style.setProperty('--i', i);
      col.title = `${x.date}: ${fmtSigns(x.chars)}` + (st.price > 0 ? ' · ' + fmtRub(x.rub) : '');
      sk.append(col);
    });
    body.append(sk, el('div', 'spark-axis', `<span>${st.days[0].date.slice(5)}</span><span>${st.days[st.days.length - 1].date.slice(5)}</span>`));
    if (st.models.length) {
      const ul = el('ul', 'rank vs-rank');
      const top = Math.max(1e-9, ...st.models.map((m) => (st.price > 0 ? m.rub : m.chars)));
      st.models.forEach((m, i) => {
        const val = st.price > 0 ? m.rub : m.chars;
        const li = el('li', null, '<span><span class="rv-t"></span><small></small><i class="vs-share"></i></span><span></span>');
        li.style.setProperty('--i', i);
        $('.rv-t', li).textContent = m.model;
        $('small', li).textContent = fmtSigns(m.chars) + ' · ' + fmtNum(m.calls) + ' ' + plural(m.calls, ['запрос', 'запроса', 'запросов']);
        $('.vs-share', li).style.setProperty('--w', Math.max(4, (100 * val) / top) + '%');
        li.lastElementChild.textContent = st.price > 0 ? fmtRub(m.rub) : '';
        ul.append(li);
      });
      body.append(ul);
    }
    if (hasPrice || st.price > 0) {                                   // tokens + speech together, and a forecast
      const tokRub = sp.all.rub, voiceRub = t.rub, sum = tokRub + voiceRub;
      const recent = sp.days.reduce((a, x) => a + (x.rub || 0), 0) + st.days.reduce((a, x) => a + x.rub, 0);
      const split = el('div', 'vs-split', '<div class="vs-sh"><span>Всего за всё время</span><b></b></div><div class="vs-sbar"><i class="a"></i><i class="b"></i></div><div class="vs-legend"><span class="a"></span><span class="b"></span></div>');
      countUp($('b', split), sum, (x) => fmtRub(x));
      split.style.setProperty('--a', sum > 0 ? (100 * tokRub) / sum + '%' : '50%');
      split.style.setProperty('--b', sum > 0 ? (100 * voiceRub) / sum + '%' : '50%');
      $('.vs-legend .a', split).textContent = 'Ответы модели ' + fmtRub(tokRub);
      $('.vs-legend .b', split).textContent = 'Озвучка ' + fmtRub(voiceRub);
      body.append(split);
      if (recent > 0) body.append(el('p', 'hint', 'За последние 14 дней вы тратили в среднем ' + fmtRub(recent / 14) + ' в день. При таком темпе за месяц выйдет около ' + fmtRub((recent / 14) * 30) + ' (ответы модели и озвучка вместе).'));
    }
    body.append(el('p', 'hint', st.price > 0
      ? 'Озвучка считается по цене из настроек и записывается в день, когда была сделана. Повторное прослушивание с диска ничего не стоит и попадает в «Сэкономил кэш».'
      : 'Укажите цену озвучки в настройках, и здесь появятся рубли. Пока считаются знаки.'));
  }

  function setResult(text, kind) {
    const r = $('#test-result');
    r.classList.remove('show');
    if (!text) return;
    setTimeout(() => {
      r.textContent = text;
      r.className = 'result ' + (kind || '') + ' show';
    }, 120);
  }
  for (const button of settingsPanel.querySelectorAll('[data-jump]')) {
    button.onclick = () => {
      const heading = document.getElementById(button.dataset.jump);
      heading.focus({preventScroll: true});
      window.ncMotion ? ncMotion.jump(heading) : heading.scrollIntoView({block:'start'});
    };
  }
  function openSettings() {
    if (sideOpen()) closeSide();
    S.settingsOpener = document.activeElement;
    fillSettings();
    refreshBalance();                                     // the balance is shown here, and only here
    const gear = $('#gear');
    gear.classList.remove('spin-once');
    void gear.offsetWidth;
    gear.classList.add('spin-once');
    gear.querySelector('svg').addEventListener('animationend', () => gear.classList.remove('spin-once'), { once: true });
    $('#scrim').classList.add('on');
    settingsPanel.classList.add('open');
    settingsPanel.setAttribute('aria-hidden', 'false');
    const body = $('.panel-body', settingsPanel);
    if (body) body.scrollTop = 0;                         // always open at the top (API key)
    window.ncMotion?.reset();
    if (!S.settings.has_key) $('#key-input').focus({preventScroll: true});
  }
  function closeSettings() {
    const wasOpen = settingsPanel.classList.contains('open');
    $('#scrim').classList.remove('on');
    window.ncMotion?.stop();
    settingsPanel.classList.remove('open');
    settingsPanel.setAttribute('aria-hidden', 'true');
    if (wasOpen) focusBack(S.settingsOpener);
  }
  function formValues() {
    const v = {
      model_id: $('#model-id').value.trim(),
      base_url: $('#base-url').value.trim(),
      explain: $('#explain-toggle').checked,
      memory_turns: +$('#memory-select').value,
      price_in: parseFloat(String($('#price-in').value).replace(',', '.')) || 0,
      price_out: parseFloat(String($('#price-out').value).replace(',', '.')) || 0,
    };
    const key = $('#key-input').value.trim();
    if (key) v.api_key = key;
    return voiceMerge(Object.assign(v, extraValues()));
  }
  async function testConnection() {
    const btn = $('#test-conn');
    btn.disabled = true;
    setResult('');
    const res = await call('test_connection', formValues());
    btn.disabled = false;
    setResult(res.ok ? res.data : res.error, res.ok ? 'ok' : 'bad');
    if (res.ok) autoPrice(true);                 // pour the model's own prices into the fields
  }
  async function autoPrice(silent) {
    const btn = $('#price-auto');
    if (btn) btn.disabled = true;
    if (!silent) setResult('');
    const r = await call('model_prices', formValues());
    if (btn) btn.disabled = false;
    if (!r.ok) { if (!silent) setResult(r.error, 'bad'); return; }
    const d = r.data;
    $('#price-in').value = String(d.in);
    $('#price-out').value = String(d.out);
    store.set('nc-price-in', $('#price-in').value.trim());
    store.set('nc-price-out', $('#price-out').value.trim());
    renderSpend();
    call('save_settings', { price_in: d.in, price_out: d.out });   // persist right away, so the cost of new calls is counted correctly
    const cur = d.currency && d.currency !== 'RUB' ? ' ' + d.currency : ' ₽';
    if (!silent) setResult(`Цены подставлены за 1 млн токенов: вход ${d.in}${cur}, выход ${d.out}${cur}.`, 'ok');
  }
  async function detectProvider() {
    const btn = $('#addr-auto');
    btn.disabled = true;
    setResult('Определяю сервис…');
    const r = await call('detect_provider', formValues());
    btn.disabled = false;
    if (!r.ok) return setResult(r.error, 'bad');
    $('#base-url').value = r.data.base_url;
    setResult(`Похоже на ${r.data.provider}. Адрес подставлен: ${r.data.base_url}`, 'ok');
    autoPrice(true);                       // and pull the model's prices from it
  }
  async function saveSettings() {
    const btn = $('#save-settings');
    btn.disabled = true;
    const res = await call('save_settings', formValues());
    btn.disabled = false;
    if (!res.ok) return setResult(res.error, 'bad');
    store.set('nc-price-in', $('#price-in').value.trim());
    store.set('nc-price-out', $('#price-out').value.trim());
    renderSpend();
    refreshBalance();                     // the account may be on another service now
    S.settings = res.data;
    refreshEmptyText();
    syncTtsFlag();
    $('#model-label').textContent = res.data.model_label;
    $('#model-label').title = res.data.model_label;
    fillSettings();
    setResult('Настройки сохранены.', 'ok');
    feedback($('#save-settings'), [{boxShadow:'0 0 0 4px var(--accent)'},{boxShadow:'none'}]);
  }

  /* --------------------------------------------------------------- init */
  window.NutriChek = {
    onEvent(e) {
      if (!e) return;
      if (e.event === 'doc_progress' && dropProgress && e.name === dropProgress.name && e.session_id === dropProgress.sid) {
        const d=dropProgress;
        showProgress(d.label,(d.i+Math.min(1,e.value))/d.total);
      }
      if (e.event === 'scan') onScan(e);
      else if (e.event === 'update_progress') {
        const v = typeof e.value === 'number' ? e.value : (e.total ? e.done / e.total : 0);
        const ut = $('#update-text'); if (ut) ut.textContent = `Устанавливаю обновление… ${Math.round(v * 100)}%`;
        setUpdateProgress(v, e);
        setUpdateScreenPct(v);
      }
      else if (e.event === 'dl_scan') dlUI?.scanned(e);
      else if (e.event === 'dl_tasks') { if (dlUI) dlUI.renderTasks(e.tasks || []); }
      else if (e.event === 'dl_item') { if (dlUI) dlUI.item(e); }
      else if (e.event === 'dl_progress') { if (dlUI) dlUI.progress(e); }
      else if (e.event === 'dl_done') { if (dlUI) dlUI.done(e); }
      else if (e.event === 'dl_logged') dlUI?.logged();
      else if (e.event === 'dl_error') dlUI?.failed(e.message);
      else if (e.event === 'session_title') {
        const s = S.sessions.find((x) => x.id === e.session_id);
        if (s) { s.title = e.title; delete LIVE[s.id]; renderSessions(); if (s.id === S.activeId) setTopbarTitle(e.title, { type: true }); }
      }
    },
  };

  function bindStatic() {
    $('#theme-toggle').addEventListener('click', toggleTheme);
    document.addEventListener('keydown', onHotkey, true);
    window.addEventListener('pagehide', flushNotes);
    window.addEventListener('beforeunload', flushNotes);
    document.addEventListener('visibilitychange', () => { if (document.hidden) flushNotes(); });
    $('#btn-search').addEventListener('click', () => openSide('search'));
    $('#btn-marks').addEventListener('click', () => openSide('marks'));
    $('#btn-stats').addEventListener('click', () => openSide('stats'));
    $('#btn-export').addEventListener('click', () => openSide('export'));
    $('#btn-tags').addEventListener('click', () => openSide('tags'));
    $('#side-close').addEventListener('click', closeSide);
    $('#viewer-expand').addEventListener('click', () => expandViewer(!$('#viewer').classList.contains('expanded')));
    $('#viewer-close').addEventListener('click', closeViewer);
    $('#viewer').addEventListener('click', (e) => { if (e.target.id === 'viewer') closeViewer(); });
    $('#scale-input').addEventListener('input', e => applyScale(e.target.value / 100));
    $('#scale-input').addEventListener('change', e => {
      const value = e.target.value / 100;
      if (S.scale !== value) applyScale(value);
      clearTimeout(scaleTimer);
      call('set_scale', value);
    });
    const updCheck = $('#update-check');
    if (updCheck) updCheck.addEventListener('click', checkUpdate);
    const updInstall = $('#update-install');
    if (updInstall) updInstall.addEventListener('click', installUpdate);
    $('#batch-file').addEventListener('click', async () => {
      const r = await call('pick_claims_file');
      if (!r.ok) return showToastError(r.error);
      if (r.data.cancelled) return;
      const area = $('#batch-text');
      area.value = area.value.trim() ? area.value.replace(/\s+$/, '') + '\n' + r.data.text : r.data.text;
      updateBatchCount();
      toast(`Загружено из файла: ${r.data.count} ${plural(r.data.count, ['утверждение', 'утверждения', 'утверждений'])}`);
    });
    $('#new-session').addEventListener('click', newSession);
    $('#gear').addEventListener('click', openSettings);
    $('#settings-close').addEventListener('click', closeSettings);
    $('#scrim').addEventListener('click', () => { closeSettings(); closeSide(); });
    $('#key-replace').addEventListener('click', () => {
      $('#key-block').dataset.mode = 'edit';
      setTimeout(() => $('#key-input').focus(), 250);
    });
    $('#test-conn').addEventListener('click', testConnection);
    $('#addr-auto').addEventListener('click', detectProvider);
    $('#price-auto').addEventListener('click', () => autoPrice(false));
    $('#save-settings').addEventListener('click', saveSettings);

    $('#chat-toggle').addEventListener('click', toggleChat);
    $('#think-toggle').addEventListener('click', toggleThink);
    document.querySelectorAll('#modes .mode').forEach((b) => b.addEventListener('click', () => setMode(b.dataset.mode)));
    bindKb();
    setupClaimChips();
    qInput.addEventListener('input', saveDraft);
    $('#batch-toggle').addEventListener('click', openBatch);
    $('#batch-close').addEventListener('click', closeBatch);
    $('#batch-run').addEventListener('click', runBatch);
    $('#batch-stop').addEventListener('click', stopBatch);
    $('#batch-text').addEventListener('input', updateBatchCount);
    $('#batch-text').addEventListener('keydown', (e) => {
      if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') { e.preventDefault(); runBatch(); }
    });

    $('#composer').addEventListener('submit', (e) => { e.preventDefault(); submit(); });
    qInput.addEventListener('input', () => { autosize(); updateHasText(); liveTitleSync(); });
    qInput.addEventListener('keydown', (e) => {
      if (e.key === 'Enter' && !e.shiftKey && !e.isComposing) { e.preventDefault(); submit(); }
    });

    const list = $('#session-list');
    list.addEventListener('click', (e) => {
      const li = e.target.closest('.session');
      if (!li) return;
      const act = e.target.closest('[data-act]');
      if (!act) { if (!li.classList.contains('renaming')) selectSession(li.dataset.id); return; }
      e.stopPropagation();
      switch (act.dataset.act) {
        case 'pin': pinSession(li); break;
        case 'rename': startRename(li); break;
        case 'rename-save': finishRename(li, true); break;
        case 'delete': li.classList.add('confirming'); break;
        case 'delete-no': li.classList.remove('confirming'); break;
        case 'delete-yes': deleteSession(li); break;
        default: break;
      }
    });
    list.addEventListener('keydown', (e) => {
      const input = e.target.closest('.s-rename input');
      const li = e.target.closest('.session');
      if (input) {
        if (e.key === 'Enter') { e.preventDefault(); finishRename(li, true); }
        if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); finishRename(li, false); }
        return;
      }
      if (li && e.target === li && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); selectSession(li.dataset.id); }
    });

    // Global keys: picker has priority over the settings panel.
    document.addEventListener('keydown', (e) => {
      const P = S.picker;
      if (P && !P.closing) {
        if (e.key === 'Escape') {
          e.preventDefault();
          if (P.mode === 'other') { P.mode = 'list'; P.otherField.classList.remove('open'); P.root.focus(); }
          else cancelPicker();
        } else if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
          e.preventDefault();
          if (P.mode === 'other') { P.mode = 'list'; P.otherField.classList.remove('open'); P.root.focus(); }
          movePicker(e.key === 'ArrowDown' ? 1 : -1);
        } else if (e.key === 'Enter' && P.mode === 'list') {
          e.preventDefault();
          confirmPicker();
        }
        return;
      }
      if (e.key === 'Escape' && viewerOpen()) { closeViewer(); return; }
      if (e.key === 'Escape' && sideOpen()) { closeSide(); return; }
      if (e.key === 'Escape' && settingsPanel.classList.contains('open')) { closeSettings(); return; }
      if (e.key === 'Escape' && kbMenu) { closeKbMenu(); return; }
      if (e.key === 'Escape' && S.batchOpen && !activeRun()) closeBatch();
    });
  }

  function setupReading() {
    const viewer = $('#viewer'), body = $('#viewer-body');
    if (!viewer || $('#reading-nav')) return;
    const full = () => !reduced && document.documentElement.dataset.motion !== 'calm';
    const button = (label, run) => {
      const b = el('button', 'v-tool');
      b.type = 'button';
      b.textContent = label;
      b.addEventListener('click', run);
      return b;
    };
    const recent = button('Продолжить чтение',()=>{
      if (recent._doc) openViewer(recent._doc,null,recent._index);
    });
    recent.classList.add('reading-recent');
    recent.hidden=true;
    kbList.before(recent);
    function showRecent(){
      const [id,index]=store.get('nc-last-read','').split('/').map(Number);
      const doc=S.documents.find(d=>d.id===id);
      recent.hidden=!doc || !Number.isInteger(index) || index<0;
      if (recent.hidden) return;
      recent._doc=id; recent._index=index;
      recent.textContent='Продолжить · '+doc.name;
      recent.title='Продолжить чтение с фрагмента № '+(index+1);
    }
    new MutationObserver(showRecent).observe(kbList,{childList:true});
    let lastChunk=null;
    function remember(){
      if (lastChunk && lastChunk.doc===V.docId) {
        store.set('nc-last-read',lastChunk.doc+'/'+lastChunk.i);
        showRecent();
      }
    }
    window.addEventListener('pagehide',remember);
    const nav = el('div', 'reading-nav');
    nav.id = 'reading-nav';
    const position = el('span', 'reading-position');
    const track = el('div', 'reading-track', '<i></i><b></b><em></em>');
    track.setAttribute('aria-hidden', 'true');
    const quote = button('К цитате', () => jump(origin));
    const saved = button('Закладка', () => jump(bookmark()));
    nav.append(position, track, quote, saved);
    body.before(nav);
    const actions = el('div', 'reading-actions');
    actions.setAttribute('role', 'group');
    actions.setAttribute('aria-label', 'Действия с выделенным текстом');
    actions.hidden = true;
    body.after(actions);
    const resume = el('div', 'reading-resume');
    resume.hidden = true;
    $('.dock-inner').prepend(resume);
    let origin = null, selected = '', selectedIndex = null, frame = 0, pending = 0;
    const key = () => 'nc-read-mark-' + V.docId;
    function bookmark() {
      const n = Number(store.get(key(), '-1'));
      return Number.isInteger(n) && n >= 0 && n < V.total ? n : null;
    }
    const chunk = i => $('.v-chunk[data-i="' + i + '"]', body);
    function refresh() {
      frame = 0;
      if (!viewerOpen() || !V.total) return;
      const target = $('.v-chunk.target', body);
      if (target) origin = target;
      const box = body.getBoundingClientRect();
      const center = (box.top + box.bottom) / 2;
      const list = body.querySelectorAll('.v-chunk');
      if (!list.length) return;
      let a = 0, b = list.length - 1;
      while (a < b) {
        const mid = (a + b) >> 1;
        if (list[mid].getBoundingClientRect().bottom < center) a = mid + 1;
        else b = mid;
      }
      const i = Number(list[a].dataset.i);
      lastChunk={doc:V.docId,i};
      const pct = n => (100 * (n + .5) / V.total) + '%';
      position.textContent = '№ ' + (i + 1) + ' / ' + V.total;
      track.style.setProperty('--pos', pct(i));
      track.style.setProperty('--start', 100 * V.start / V.total + '%');
      track.style.setProperty('--end', 100 * V.end / V.total + '%');
      quote.hidden = $('b', track).hidden = !origin;
      if (origin) {
        track.style.setProperty('--quote', pct(Number(origin.dataset.i)));
        quote.title = 'К цитате во фрагменте № ' + (+origin.dataset.i + 1);
      }
      const mark = bookmark();
      saved.hidden = mark === null;
      if (mark !== null) saved.textContent = '★ № ' + (mark + 1);
    }
    function schedule() { if (!frame) frame = requestAnimationFrame(refresh); }
    async function jump(where) {
      if (where == null) return;
      const id = ++pending;
      const n = typeof where === 'number' ? where : Number(where.dataset.i);
      let node = chunk(n);
      if (node && origin && Number(origin.dataset.i) === n && node !== origin) {
        node.replaceWith(origin);
        node = origin;
      }
      if (!node) {
        const r = await call('document_view', V.docId, null, Math.max(0, n - 4), 10);
        if (id !== pending || !viewerOpen()) return;
        if (!r.ok) return toast(r.error);
        if (!r.data.chunks.some(c => c.i === n)) return toast('Фрагмент больше не найден.');
        V.start = r.data.start;
        V.end = r.data.end;
        body.replaceChildren(...r.data.chunks.map((c, i) =>
          origin && Number(origin.dataset.i) === c.i ? origin : chunkEl(c, null, i)));
        renderViewerEdges();
        node = chunk(n);
      }
      const to = $('mark', node) || node;
      to.scrollIntoView({ block: 'center', behavior: full() ? 'smooth' : 'instant' });
      if (full()) {
        node.classList.remove('reading-flash');
        void node.offsetWidth;
        node.classList.add('reading-flash');
      }
      schedule();
    }
    function clearSelection() {
      selected = '';
      selectedIndex = null;
      actions.hidden = !actions.classList.contains('speaking');
      actions.classList.add('reading-audio-only');
    }
    function compose(mode) {
      if (!selected) return;
      if (activeRun() || S.batchOpen || S.picker) return toast('Сначала завершите текущую проверку.');
      const text = (mode === 'explain' ? 'Объясни простыми словами: ' : '') + selected;
      const next = qInput.value.trim() ? qInput.value + '\n' + text : text;
      if (next.length > qInput.maxLength) return toast('Выделите фрагмент покороче. Лимит поля — ' + qInput.maxLength + ' знаков.');
      const offset = body.scrollTop;
      const name = $('#viewer-name').textContent;
      const back = button('← К чтению · ' + name, () => {
        if (sideOpen()) closeSide();
        V.opener = qInput;
        viewer.classList.add('open');
        viewer.setAttribute('aria-hidden', 'false');
        body.scrollTo({ top: offset, behavior: full() ? 'smooth' : 'instant' });
        focusBack($('#viewer-close'));
        resume.hidden = true;
      });
      back.title = name;
      const dismiss = button('×', () => { resume.hidden = true; });
      dismiss.setAttribute('aria-label', 'Скрыть возврат к чтению');
      resume.replaceChildren(back, dismiss);
      resume.hidden = false;
      window.getSelection()?.removeAllRanges();
      closeViewer();
      if (sideOpen()) closeSide();
      setMode(mode);
      qInput.value = next;
      qInput.dispatchEvent(new Event('input', { bubbles: true }));
      qInput.focus();
    }
    const mark = button('Закладка', () => {
      if (selectedIndex === null) return;
      const next = bookmark() === selectedIndex ? -1 : selectedIndex;
      store.set(key(), String(next));
      if (bookmark() !== (next < 0 ? null : next)) return toast('Не удалось сохранить закладку.');
      toast(next < 0 ? 'Закладка снята' : 'Закладка на фрагменте № ' + (next + 1));
      updateMark();
      schedule();
    });
    function updateMark() {
      const prev = bookmark();
      mark.textContent = prev === selectedIndex ? 'Снять закладку' : prev === null ? 'Закладка' : 'Перенести закладку';
      mark.title = 'Одна закладка на документ. На устройстве сохраняется только номер фрагмента.';
    }
    const voice = listenEl(() => selected, actions, 'Фрагмент');
    actions.append(button('Объяснить', () => compose('explain')), button('Проверить', () => compose('check')),
      button('Копировать', async () => toast(await copyText(selected) ? 'Скопировано' : 'Не удалось скопировать')),
      mark, voice);
    actions.addEventListener('mousedown', e => { if (e.target.closest('button')) e.preventDefault(); });
    new MutationObserver(() => {
      if (!selected && voice.dataset.state === 'idle') actions.hidden = true;
    }).observe(voice, { attributes: true, attributeFilter: ['data-state'] });
    document.addEventListener('selectionchange', () => {
      if (!viewerOpen()) return;
      const sel = window.getSelection();
      if (!sel?.rangeCount || sel.isCollapsed) return clearSelection();
      const range = sel.getRangeAt(0);
      const textNode = n => (n.nodeType === 1 ? n : n.parentElement)?.closest('.v-text');
      const start = textNode(range.startContainer);
      if (!start || !body.contains(start) || start !== textNode(range.endContainer)) return clearSelection();
      selected = sel.toString().replace(/\u00ad/g, '').trim();
      if (!selected) return clearSelection();
      selectedIndex = Number(start.closest('.v-chunk').dataset.i);
      updateMark();
      actions.classList.remove('reading-audio-only');
      actions.hidden = false;
    });
    body.addEventListener('scroll', schedule, { passive: true });
    if (window.ResizeObserver) new ResizeObserver(schedule).observe(body);
    new MutationObserver(schedule).observe(body, { childList: true });
    new MutationObserver(() => {
      ++pending;
      if (!viewerOpen()) {
        remember();
        if (tts.ctl?.owner === voice) ttsStop();
        clearSelection();
        return;
      }
      if (!resume.hidden) resume.hidden = true;
      schedule();
    }).observe(viewer, { attributes: true, attributeFilter: ['aria-hidden'] });
    new MutationObserver(() => {
      origin = $('.v-chunk.target', body);
      resume.hidden = true;
      schedule();
    }).observe($('#viewer-name'), { childList: true });
  }

  function setupExtras() {
    let active = null, timer;
    const tip = el('div', 'source-peek');
    tip.id = 'source-peek';
    tip.hidden = true;
    tip.setAttribute('role', 'tooltip');
    document.body.append(tip);
    function hide() {
      clearTimeout(timer);
      active?.removeAttribute('aria-describedby');
      active = null;
      tip.hidden = true;
    }
    async function show(button) {
      const { getId, quote } = button._preview;
      const id = getId();
      if (!id) return;
      const r = await call('document_view', id, quote);
      if (!r.ok || !r.data || active !== button || !button.isConnected || viewerOpen()) return;
      const d = r.data, hl = d.highlight;
      const piece = hl && d.chunks.find(c => c.i === hl.chunk);
      const title = el('strong'), excerpt = el('p');
      title.textContent = d.name + (piece ? ' · ' + (piece.label || '№ ' + (piece.i + 1)) : '');
      if (piece && hl.ranges?.length) {
        const from = Math.max(0, hl.ranges[0][0] - 78);
        const to = Math.min(piece.text.length, from + 320);
        if (from) excerpt.append('…');
        appendRanged(excerpt, piece.text, from, to, hl.ranges);
        if (to < piece.text.length) excerpt.append('…');
      } else excerpt.textContent = quote.slice(0, 300) + (quote.length > 300 ? '…' : '');
      tip.replaceChildren(title, excerpt);
      tip.hidden = false;
      button.setAttribute('aria-describedby', tip.id);
      const rect = button.getBoundingClientRect(), box = tip.getBoundingClientRect();
      const scale = box.width / tip.offsetWidth || 1;
      const x = Math.max(8, Math.min(rect.left, innerWidth - box.width - 8));
      const y = rect.top > box.height + 16 ? rect.top - box.height - 8 : Math.min(innerHeight - box.height - 8, rect.bottom + 8);
      tip.style.left = x / scale + 'px';
      tip.style.top = Math.max(8, y) / scale + 'px';
    }
    function enter(e) {
      const button = e.target.closest?.('.has-preview');
      if (!button || active === button || e.pointerType === 'touch') return;
      hide();
      active = button;
      timer = setTimeout(() => show(button), 360);
    }
    function leave(e) {
      if (active && active.contains(e.target) && !active.contains(e.relatedTarget)) hide();
    }
    document.addEventListener('pointerover', enter);
    document.addEventListener('focusin', enter);
    document.addEventListener('pointerout', leave);
    document.addEventListener('focusout', leave);
    document.addEventListener('scroll', hide, true);
    document.addEventListener('click', hide, true);
    document.addEventListener('keydown', e => { if (e.key === 'Escape') hide(); });
    window.addEventListener('resize', hide);
  }
  function sourcePreview(b, getId, quote) {
    if (!quote) return;
    b._preview = { getId, quote };
    b.classList.add('has-preview');
    b.removeAttribute('title');
  }
  function extraDraft(mode, text) {
    if (activeRun() || S.batchOpen || S.picker) return toast('Сначала завершите текущую проверку.');
    const value = qInput.value.trim() ? qInput.value + '\n' + text : text;
    if (value.length > qInput.maxLength) return toast('Не хватает места в черновике. Лимит — ' + qInput.maxLength + ' знаков.');
    if (sideOpen()) closeSide();
    setMode(mode);
    qInput.value = value;
    qInput.dispatchEvent(new Event('input', { bubbles: true }));
    qInput.focus();
    qInput.setSelectionRange(value.length, value.length);
  }
  function quickDraft(label, mode, text) {
    const b = el('button', 'quick-draft');
    b.type = 'button';
    b.textContent = label;
    b.title = 'Добавить в поле ввода без отправки';
    b.addEventListener('click', () => extraDraft(mode, text));
    return b;
  }
  function quickAnswers(wrap, m, qText, quote) {
    if (m.kind === 'batch') return;
    const topic = String(qText || quote || m.text || '').trim();
    if (!topic) return;
    const row = el('div', 'quick-answers');
    const mode = m.kind === 'chat' ? 'chat' : 'explain';
    row.append(quickDraft('Объяснить проще', mode, 'Объясни простыми словами: ' + topic),
      quickDraft('Привести пример', mode, 'Приведи пример по теме «' + topic + '».'));
    if (quote) row.append(quickDraft('Проверить цитату', 'check', quote));
    else if (qText && m.verdict) row.append(quickDraft('Исправить утверждение', 'check', qText));
    wrap.append(row);
  }
  function extraSearch(field, input) {
    const clear = el('button', 'search-clear', '×');
    clear.type = 'button';
    clear.hidden = true;
    clear.setAttribute('aria-label', 'Очистить поиск');
    clear.title = 'Очистить поиск';
    clear.addEventListener('click', () => {
      input.value = '';
      input.dispatchEvent(new Event('input', { bubbles: true }));
      input.focus();
    });
    input.addEventListener('input', () => { clear.hidden = !input.value; });
    field.append(clear);
    const status = el('div', 'search-count');
    status.setAttribute('role', 'status');
    field.after(status);
    return status;
  }
  function filterMarks(body, data) {
    const field = el('div', 'field search-field', '<input type="text" placeholder="Поиск по закладкам и заметкам" aria-label="Поиск по закладкам" autocomplete="off">');
    body.prepend(field);
    const input = $('input', field), status = extraSearch(field, input);
    const norm = s => s.toLowerCase().replace(/ё/g, 'е').replace(/\u00ad/g, '');
    const rows = Array.from(body.querySelectorAll('.mark-item'), (node, i) => {
      const m = data[i], a = m.answer || {};
      return { node, text: norm([m.session_title, m.note, m.question, a.text, a.document, answerText(a, null)].join(' ')) };
    });
    const update = () => {
      const words = norm(input.value).split(/\s+/).filter(Boolean);
      let n = 0;
      rows.forEach(row => {
        row.node.hidden = !words.every(w => row.text.includes(w));
        if (!row.node.hidden) n++;
      });
      status.textContent = n ? 'Показано ' + n + ' из ' + rows.length : 'Совпадений нет. Попробуйте другое слово.';
    };
    input.addEventListener('input', update);
    update();
  }

  // Speech player. The timeline is text-based because future clips have no duration yet.
  let voiceBar;
  function setupPlayer() {
    const bar = voiceBar = el('section', 'voice-bar');
    bar.setAttribute('aria-label', 'Озвучка ответа');
    bar.hidden = true;
    $('#dock .dock-inner').prepend(bar);
    function button(name, icon, title, action) {
      const b = el('button', 'vp-' + name, icon);
      b.type = 'button';
      b.title = title;
      b.setAttribute('aria-label', title);
      b.onclick = () => { if (tts.ctl) action(tts.ctl, b); };
      bar.append(b);
      return b;
    }
    button('toggle', ICONS.pause, 'Пауза', c => ttsPauseToggle(c));
    button('back', '−10', 'Назад примерно на 10 секунд', c => voiceSkip(c, -1));
    const track = el('div', 'vp-track', '<div class="vp-caption"></div><div class="vp-wave" aria-hidden="true"></div><input type="range" min="0" max="1000" step="1" value="0" aria-label="Позиция в тексте ответа">');
    bar.append(track);
    const slider = $('input', track);
    slider.oninput = () => {
      if (!tts.ctl) return;
      tts.ctl.scrub = slider.value / 1000;
      voicePaint(tts.ctl);
    };
    slider.onchange = () => {
      const c = tts.ctl;
      if (!c) return;
      c.scrub = null;
      voiceSeek(c, slider.value / 1000);
    };
    slider.onpointercancel = () => { if (tts.ctl) tts.ctl.scrub = null; };
    button('next', '+10', 'Вперёд примерно на 10 секунд', c => voiceSkip(c, 1));
    button('rate', '1×', 'Изменить скорость', c => {
      $('.a-rate', c.owner).click();
      voicePaint(c);
    });
    button('follow', svg('<path d="M4 8V4h4m8 0h4v4M4 16v4h4m8 0h4v-4M7 10h10M7 14h7"/>'), 'Следовать за голосом', c => {
      c.follow = !c.follow;
      c.lastWord = null;
      voicePaint(c);
    });
    button('mini', ICONS.chevron, 'Свернуть плеер', (_, b) => {
      const mini = bar.classList.toggle('compact');
      b.title = mini ? 'Развернуть плеер' : 'Свернуть плеер';
      b.setAttribute('aria-label', b.title);
      b.setAttribute('aria-expanded', String(!mini));
      store.set('nc-voice-mini', mini ? '1' : '0');
    });
    button('stop', ICONS.stop, 'Завершить озвучку', c => { ttsStop(); focusBack($('.a-listen-main', c.owner)); });
    const pauseFollow = () => {
      const c = tts.ctl;
      if (c && c.follow) { c.follow = false; voicePaint(c); }
    };
    for (const type of ['wheel', 'touchstart', 'pointerdown']) $('#thread-wrap').addEventListener(type, pauseFollow, { passive: true });
  }
  function voiceTokens(text) { return [...text.matchAll(/[\p{L}\p{N}]+/gu)]; }
  function voiceMap(c) {
    const root = c.owner.closest('.msg');
    if (!root || !window.Highlight || !window.CSS?.highlights) return;
    const nodes = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
    const tokens = [];
    while (nodes.nextNode()) {
      const n = nodes.currentNode;
      if (n.parentElement.closest('button,.a-tools,script,style,[hidden]')) continue;
      for (const token of voiceTokens(n.data)) tokens.push({ n, token });
    }
    let i = 0;
    for (const word of c.words) {
      for (let j = i; j < Math.min(i + 22, tokens.length); j++) {
        const { n, token } = tokens[j];
        if (token[0].toLowerCase() !== word[0].toLowerCase()) continue;
        word.node = n; word.start = token.index; i = j + 1; break;
      }
    }
  }
  function voiceOpen(c, cloud) {
    c.cloud = cloud;
    if (!cloud) c.chunks = ttsSmallPieces(c.chunks);
    c.text = c.chunks.join(' ');
    c.words = voiceTokens(c.text);
    c.offsets = [];
    let offset = 0;
    for (const chunk of c.chunks) { c.offsets.push(offset); offset += chunk.length + 1; }
    c.run = 0; c.position = 0; c.urls = new Set(); c.follow = true;
    voiceMap(c);
    voiceBar.hidden = false;
    const mini = store.get('nc-voice-mini', '0') === '1';
    voiceBar.classList.toggle('compact', mini);
    const fold = $('.vp-mini', voiceBar);
    fold.title = mini ? 'Развернуть плеер' : 'Свернуть плеер';
    fold.setAttribute('aria-label', fold.title);
    fold.setAttribute('aria-expanded', String(!mini));
    const wave = $('.vp-wave', voiceBar);
    wave.replaceChildren();
    // Text density per bucket, not fabricated sound amplitude.
    for (let i = 0; i < 64; i++) {
      const s = c.text.slice(Math.floor(i*c.text.length/64), Math.ceil((i+1)*c.text.length/64));
      const tick = el('i');
      tick.style.height = 20 + 75 * s.replace(/[^\p{L}\p{N}]/gu,'').length / Math.max(1,s.length) + '%';
      tick.style.setProperty('--shift', i*100 + '%');
      wave.append(tick);
    }
    voicePaint(c);
    voicePlay(c, 0);
  }
  function voicePaint(c) {
    if (c.dead || !c.words) return;
    const bar = voiceBar;
    const frac = c.scrub ?? c.position / Math.max(1,c.text.length);
    const pos = Math.floor(frac*c.text.length);
    const slider = $('input', bar);
    if (c.scrub == null) slider.value = Math.round(frac*1000);
    const percent = Math.round(frac*100) + '%';
    slider.setAttribute('aria-valuetext', percent + ' ответа');
    bar.style.setProperty('--played', (100*frac) + '%');
    const toggle = $('.vp-toggle', bar);
    if (bar.dataset.state !== c.state) {
      bar.dataset.state = c.state;
      toggle.innerHTML = c.paused ? ICONS.play : ICONS.pause;
      toggle.disabled = c.state === 'loading';
      toggle.title = toggle.disabled ? 'Подготовка озвучки' : c.paused ? 'Продолжить' : 'Пауза';
      toggle.setAttribute('aria-label', toggle.title);
    }
    $('.vp-follow', bar).setAttribute('aria-pressed', String(c.follow));
    $('.vp-rate', bar).textContent = ttsRateText(ttsRate());
    const word = c.words.findLast(w => w.index <= pos) || c.words[0];
    const caption = $('.vp-caption', bar);
    const prefix = c.scrub != null ? 'Переход' : c.state === 'loading' ? 'Готовлю' : c.paused ? 'Пауза' : c.cloud ? '≈ По тексту' : 'Чтение';
    const remaining = c.i===c.chunks.length-1 && Number.isFinite(c.audio?.duration)
      ? Math.ceil(Math.max(0,c.audio.duration-c.audio.currentTime)/ttsRate()) : null;
    const time = remaining==null ? '' : ' · −'+Math.floor(remaining/60)+':'+String(remaining%60).padStart(2,'0');
    caption.textContent = prefix + time + ' · ' + percent + '   ' + c.text.slice(word?.index ?? pos, (word?.index ?? pos)+100);
    if (c.scrub != null || !word || c.lastWord === word) return;
    c.lastWord = word;
    window.CSS?.highlights?.delete('nc-voice');
    if (!word.node?.isConnected || word.start + word[0].length > word.node.length) return;
    const range = document.createRange();
    range.setStart(word.node, word.start);
    range.setEnd(word.node, word.start + word[0].length);
    CSS.highlights.set('nc-voice', new Highlight(range));
    if (c.follow) {
      const wrap = $('#thread-wrap'), box = wrap.getBoundingClientRect(), r = range.getBoundingClientRect();
      if (r.height && (r.top < box.top + 16 || r.bottom > box.bottom - 20)) {
        wrap.scrollBy({top: (r.top - box.top - box.height*.4) * wrap.offsetHeight / box.height, behavior: reduced ? 'instant' : 'smooth'});
      }
    }
  }
  function voicePosition(c, pos) {
    c.position = pos;
    c.set(c.state, pos / Math.max(1,c.text.length));
  }
  function voiceCancel(c) {
    c.run++;
    if (c.audio) {
      const a = c.audio;
      c.audio = null;
      a.onended = a.onerror = a.ontimeupdate = a.onloadedmetadata = null;
      a.pause(); a.removeAttribute('src'); a.load();
    }
    if (c.utterance) {
      c.utterance.onstart = c.utterance.onboundary = c.utterance.onend = c.utterance.onerror = null;
      c.utterance = null;
      window.speechSynthesis.cancel();
    }
  }
  function voiceClose(c) {
    voiceCancel(c);
    for (const url of c.urls) URL.revokeObjectURL(url);
    c.urls.clear();
    window.CSS?.highlights?.delete('nc-voice');
    voiceBar.hidden = true;
    $('.vp-caption', voiceBar).textContent = '';
  }
  function voiceSkip(c, direction) {
    const charsPerSec = c.audio?.duration ? c.chunks[c.i].length / c.audio.duration : 14;
    voiceSeek(c, (c.position + direction * 10 * charsPerSec) / Math.max(1,c.text.length));
  }
  function voiceSeek(c, fraction) {
    let pos = Math.max(0, Math.min(c.text.length-1, Math.floor(fraction*c.text.length)));
    if (!c.cloud) pos = c.words.findLast(w => w.index <= pos)?.index ?? 0;
    if (c.paused) { voiceCancel(c); c.pending = pos; voicePosition(c, pos); return; }
    voicePlay(c, pos);
  }
  async function voicePlay(c, pos) {
    voiceCancel(c);
    const run = c.run;
    const valid = () => !c.dead && c.run === run;
    const fail = err => { if (valid()) ttsFail(c, err?.message || 'Не удалось воспроизвести звук.'); };
    const start = () => {
      if (!valid()) return;
      if (!c.started) { c.started = true; announce('Озвучка началась'); }
      c.set('playing', c.position / Math.max(1,c.text.length));
    };
    try {
      if (!c.chunks.length) return ttsStop();
      const i = c.i = Math.max(0, c.offsets.findLastIndex(x => x <= pos));
      const base = c.offsets[i], text = c.chunks[i], offset = Math.min(pos-base, Math.max(0,text.length-1));
      const next = () => {
        if (!valid()) return;
        if (i + 1 >= c.chunks.length) return ttsStop();
        voicePlay(c, c.offsets[i+1]);
      };
      c.position = pos;
      c.set('loading', pos / Math.max(1,c.text.length));
      if (c.cloud) {
        const current = ttsFetch(c, i);
        if (i+1 < c.chunks.length) ttsFetch(c, i+1);
        const url = await current;
        if (!valid()) return;
        const a = c.audio = new Audio();
        a.onerror = fail;
        a.onended = next;
        a.ontimeupdate = () => {
          if (valid() && Number.isFinite(a.duration) && a.duration > 0) voicePosition(c, base + text.length*a.currentTime/a.duration);
        };
        a.onloadedmetadata = () => {
          if (!valid()) return;
          if (offset && Number.isFinite(a.duration)) a.currentTime = a.duration * offset / text.length;
          a.playbackRate = ttsRate();
          a.play().then(start, fail);
        };
        a.preload = 'auto'; a.src = url;
      } else {
        if (!window.speechSynthesis) return ttsFail(c, 'Встроенная озвучка недоступна.');
        const voice = c.voice || await ttsRuVoice();
        if (!valid()) return;
        if (!voice) return ttsFail(c, 'Добавьте русский голос в настройках Windows или выберите модель озвучки.');
        c.voice = voice;
        const u = c.utterance = new SpeechSynthesisUtterance(text.slice(offset));
        u.voice = voice; u.lang = voice.lang; u.rate = ttsRate();
        u.onstart = start;
        u.onboundary = e => { if (valid()) voicePosition(c, base + offset + e.charIndex); };
        u.onend = next; u.onerror = fail;
        window.speechSynthesis.resume();
        window.speechSynthesis.speak(u);
      }
    } catch (e) { fail(e); }
  }

  function setupEmblem() {
    const thread = $('#thread'), bg = $('#bg'), composer = $('#composer');
    if (!thread || !bg || !composer || $('.nc-daylight', bg)) return;
    const light = el('div', 'nc-daylight');
    bg.append(light);
    const media = matchMedia('(prefers-reduced-motion: reduce)');
    let seal, frame = 0, x = 0, y = 0;
    const still = () => media.matches || ['off','calm'].includes(document.documentElement.dataset.motion);
    function syncSeal() {
      const empty = $('.empty-state', thread);
      const state = document.hidden || still() ? 'quiet' : $('.waiting', thread) ? 'thinking' :
        !empty ? 'reading' : composer.classList.contains('has-text') ? 'writing' : 'welcome';
      light.dataset.light = state;
      if (!empty) { seal = null; return; }
      seal = $('.nc-seal', empty);
      if (!seal) {
        const daily = $('.gi, .ring', empty);
        if (!daily) return;
        seal = el('div', 'nc-seal');
        seal.setAttribute('aria-hidden', 'true');
        daily.before(seal);
        seal.innerHTML = '<svg class="nc-bough" viewBox="0 0 124 110" fill="none" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round">' +
          '<path opacity=".36" stroke-width="1.5" d="M37 9C-8 29 5 97 55 100M86 10C117 26 122 67 92 90"/>' +
          '<g class="nc-leaf"><path fill="currentColor" stroke="none" d="' + leafPath + '"/>' +
          '<path stroke-width="2.7" d="M43 87Q54 91 62 100"/><path stroke="var(--bg)" stroke-width="1.8" d="M63 99Q74 94 81 87"/></g>' +
          '<circle cx="45" cy="6" r="2" fill="currentColor"/><circle cx="79" cy="7" r="2" fill="currentColor"/></svg>';
        seal.append(daily);
      }
      seal.dataset.light = state;
      if (state !== 'welcome') seal.style.removeProperty('--lean');
    }
    const observe = new MutationObserver(syncSeal);
    observe.observe(thread, {childList:true});
    observe.observe(composer, {attributes:true, attributeFilter:['class']});
    observe.observe(document.documentElement, {attributes:true, attributeFilter:['data-motion']});
    media.addEventListener('change', syncSeal);
    document.addEventListener('visibilitychange', syncSeal);
    syncSeal();
  }

  async function init() {
    setupPlayer();
    fillIcons();
    applyScale(parseFloat(store.get('nc-scale', '1')) || 1, true);
    bindScrollers();
    bindStatic();
    setupReading();
    setupExtras();
    setupEmblem();
    const composer=$('#composer');
    let hoverFrame=0;
    composer.addEventListener('pointermove',e=>{
      if(reduced || document.documentElement.dataset.motion==='calm' || hoverFrame || e.pointerType==='touch') return;
      hoverFrame=requestAnimationFrame(()=>{
        hoverFrame=0;
        const rect=composer.getBoundingClientRect();
        if (!rect.width || !rect.height) return;
        composer.style.setProperty('--mx', (e.clientX-rect.left)*composer.offsetWidth/rect.width+'px');
        composer.style.setProperty('--my', (e.clientY-rect.top)*composer.offsetHeight/rect.height+'px');
      });
    },{passive:true});
    initResizers();
    initDockVars();
    initHyphenation();
    await whenReady();
    const r = await call('bootstrap');
    if (!r.ok) {
      $('#thread').append(Object.assign(el('div', 'msg err', '<span data-icon="warning"></span><p></p>'), {}));
      $('#thread .err p').textContent = r.error;
      fillIcons();
      return;
    }
    const d = r.data;
    S.settings = d.settings;
    syncTtsFlag();
    S.version = d.version;
    showVersion();
    S.features = d.features || {};
    applyScale(d.settings.scale || 1, true);
    S.sessions = d.sessions;
    S.documents = d.documents || [];
    S.folders = d.folders || [];
    S.tags = (d.tags && d.tags.by_session) || {};
    S.collections = (d.tags && d.tags.collections) || [];
    applyTheme(d.settings.theme === 'dark' ? 'dark' : 'light', false);
    $('#model-label').textContent = d.settings.model_label;
    $('#model-label').title = d.settings.model_label;
    S.activeId = S.sessions[0].id;
    renderKb();
    loadLibrary();
    renderSessions();
    renderTags();
    // a saved collection filter may hide the first chat: open the first one that is actually visible
    const start = visibleSessions()[0] || S.sessions[0];
    S.activeId = start.id;
    renderSessions();
    setTopbarTitle(start.title);
    const msgs = await call('get_messages', S.activeId);
    renderThread(msgs.ok ? msgs.data : []);
    setMarksFromMessages(msgs.ok ? msgs.data : []);
    syncDock();
    resumeBatch(S.activeId);
    updateHasText();
    qInput.focus();
    setupDownloads();
    setupTrash();
    bindSessionDrag();
    setTimeout(backfillSpend, 6000);
    const balChip = $('#balance-chip');
    if (balChip) balChip.addEventListener('click', refreshBalance);
    setTimeout(refreshBalance, 1200);    // the account balance, when the service exposes it
    refreshTrash();
    setTimeout(autoCheckUpdate, 1000);   // one silent check on open; a top button appears if an update is ready
    setTimeout(checkWhatsNew, 800);      // show «что нового» once after an in-app update
  }

  init();
})();
