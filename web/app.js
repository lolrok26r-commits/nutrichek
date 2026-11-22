/* NutriChek — front-end logic. Talks to Python through window.pywebview.api.* */
(() => {
  'use strict';

  /* ------------------------------------------------------------ helpers */
  const $ = (sel, root = document) => root.querySelector(sel);
  const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
  const reduced = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
  const raf2 = () => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r)));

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
    `<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="butt" stroke-linejoin="miter" aria-hidden="true">${inner}</svg>`;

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
    trash: svg('<path d="M4 7h16M9 7V4h6v3M6 7l1 13h10l1-13M10 11v5M14 11v5"/>'),
    check: svg('<path d="M5 12.5l4.5 4.5L19 7.5" pathLength="1"/>'),
    x: svg('<path d="M6 6l12 12M18 6L6 18"/>'),
    file: svg('<path d="M6 3h8l4 4v14H6z"/><path d="M14 3v4h4M9 12h6M9 16h6"/>'),
    send: svg('<path d="M12 19V5M6 11l6-6 6 6"/>'),
    warning: svg('<path d="M12 4l9 16H3z"/><path d="M12 10v4M12 17v.5"/>'),
    swap: svg('<path d="M4 8h13l-3-3M20 16H7l3 3"/>'),
    list: svg('<path d="M9 6h11M9 12h11M9 18h11M4 6h1M4 12h1M4 18h1"/>'),
    spark: svg('<path d="M12 3v5M12 16v5M3 12h5M16 12h5M6 6l3 3M15 15l3 3M18 6l-3 3M9 15l-3 3"/>'),
    chevron: svg('<path d="M6 9l6 6 6-6"/>'),
    word: svg('<path d="M6 3h8l4 4v14H6z"/><path d="M14 3v4h4M9 11l1.2 6 1.8-5 1.8 5 1.2-6"/>'),
    gear: svg(gearPath()),
  };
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
    documents: [],       // the library
    activeId: null,
    settings: null,
    runs: {},            // sessionId -> running work: {kind:'ask'|'batch', ...}; sessions work in the background
    drafts: {},          // sessionId -> unsent text
    unread: new Set(),   // sessions that finished something while not in view
    notices: {},         // sessionId -> error to show when the session is opened
    picker: null,
    switching: 0,
    upload: null,
    batchOpen: false,
    mode: store.get('nc-mode', 'check') === 'explain' ? 'explain' : 'check',
    think: store.get('nc-think', '0') === '1',
  };
  const activeRun = () => S.runs[S.activeId] || null;
  const activeDoc = () => {
    const s = S.sessions.find((x) => x.id === S.activeId);
    return s && s.document_id ? S.documents.find((d) => d.id === s.document_id) || null : null;
  };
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

  /* -------------------------------------------------------------- theme */
  function applyTheme(theme, animate) {
    const root = document.documentElement;
    if (animate) {
      const bg = $('#bg');
      bg.classList.remove('sigh');
      void bg.offsetWidth;
      bg.classList.add('sigh');
      setTimeout(() => bg.classList.remove('sigh'), 700);
    }
    root.dataset.theme = theme;
    try { localStorage.setItem('nc-theme', theme); } catch (e) { /* storage may be unavailable */ }
  }
  function toggleTheme() {
    const next = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark';
    applyTheme(next, true);
    call('set_theme', next);
  }

  /* ----------------------------------------------------------- sessions */
  function sessionEl(s) {
    const li = el('li', 'session');
    li.dataset.id = s.id;
    li.tabIndex = 0;
    li.innerHTML = `
      <i class="s-glow"></i><i class="bar"></i><i class="s-state" aria-hidden="true"></i>
      <div class="s-main">
        <div class="s-title"></div><div class="s-meta"></div>
        <div class="s-rename"><div class="field"><input type="text" maxlength="80" aria-label="Название сессии"></div>
          <button class="s-ok" type="button" data-act="rename-save" aria-label="Сохранить">${ICONS.check}</button></div>
      </div>
      <div class="s-actions">
        <button class="icon-btn sm" type="button" data-act="rename" aria-label="Переименовать" title="Переименовать">${ICONS.pencil}</button>
        <button class="icon-btn sm" type="button" data-act="delete" aria-label="Удалить" title="Удалить">${ICONS.trash}</button>
      </div>
      <div class="s-confirm"><span>Удалить?</span>
        <button class="btn btn-del" type="button" data-act="delete-yes">Да</button>
        <button class="btn btn-soft" type="button" data-act="delete-no">Нет</button></div>`;
    return li;
  }
  function updateSessionEl(li, s) {
    if (!li.classList.contains('renaming')) $('.s-title', li).textContent = s.title;
    $('.s-meta', li).textContent = `${s.count} ${plural(s.count, ['вопрос', 'вопроса', 'вопросов'])}`;
    li.classList.toggle('active', s.id === S.activeId);
    li.classList.toggle('running', !!S.runs[s.id]);
    li.classList.toggle('unread', S.unread.has(s.id) && s.id !== S.activeId);
  }
  function renderSessions() {
    const list = $('#session-list');
    const existing = new Map();
    [...list.children].forEach((li) => { if (!li.classList.contains('removing')) existing.set(li.dataset.id, li); });
    let prev = null;
    S.sessions.forEach((s) => {
      let li = existing.get(s.id);
      if (!li) {
        li = sessionEl(s);
        li.classList.add('entering');
        li.addEventListener('animationend', () => li.classList.remove('entering'), { once: true });
      }
      existing.delete(s.id);
      updateSessionEl(li, s);
      const ref = prev ? prev.nextElementSibling : list.firstElementChild;
      if (ref !== li) list.insertBefore(li, ref);
      prev = li;
    });
    existing.forEach((li) => removeSessionEl(li));
  }
  function removeSessionEl(li) {
    li.style.height = li.offsetHeight + 'px';
    void li.offsetHeight;
    softRemove(li, 'removing', 450);
  }
  function setTopbarTitle(text) {
    const box = $('.session-name');
    const span = $('#topbar-title');
    if (span.textContent === text) return;
    box.classList.add('swap');
    setTimeout(() => {
      span.textContent = text;
      box.classList.remove('swap');
    }, reduced ? 0 : 280);
  }
  function activeSession() { return S.sessions.find((s) => s.id === S.activeId); }
  function patchSession(updated) {
    if (!updated) return;
    const i = S.sessions.findIndex((s) => s.id === updated.id);
    if (i >= 0) S.sessions[i] = updated;
    renderSessions();
    if (updated.id === S.activeId) setTopbarTitle(updated.title);
  }

  async function selectSession(id, { force = false } = {}) {
    if (!force && id === S.activeId) return;
    if (S.picker && !force) return;               // the picker is answered or cancelled first
    saveDraft();
    const token = ++S.switching;
    S.activeId = id;
    S.unread.delete(id);
    hidePopovers();
    renderSessions();
    const sess = activeSession();
    if (sess) setTopbarTitle(sess.title);
    renderDoc();
    const thread = $('#thread');
    thread.classList.remove('entering');
    thread.classList.add('leaving');
    const [res] = await Promise.all([call('get_messages', id), sleep(reduced ? 0 : 250)]);
    if (token !== S.switching) return;
    renderThread(res.ok ? res.data : []);
    restoreRunView(id);
    resumeBatch(id);
    thread.classList.remove('leaving');
    thread.classList.add('entering');
    $('#thread-wrap').scrollTop = $('#thread-wrap').scrollHeight;
    setTimeout(() => thread.classList.remove('entering'), 900);
    qInput.value = S.drafts[id] || '';
    autosize();
    updateHasText();
    const note = S.notices[id];
    if (note) { delete S.notices[id]; showError(note); }
    syncDock();
    if (!activeRun()) setTimeout(() => qInput.focus(), 200);
  }
  function saveDraft() {
    if (S.activeId && !S.picker) S.drafts[S.activeId] = qInput.value;
  }

  async function newSession() {
    if (S.picker) return;
    const r = await call('create_session', S.activeId);
    if (!r.ok) return showToastError(r.error);
    S.sessions.unshift(r.data);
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
  async function deleteSession(li) {
    const id = li.dataset.id;
    if (S.picker && id === S.activeId) await cancelPicker();
    const r = await call('delete_session', id);
    if (!r.ok) return showToastError(r.error);
    const wasActive = id === S.activeId;
    const run = S.runs[id];
    if (run && run.timer) clearTimeout(run.timer);
    delete S.runs[id]; delete S.drafts[id]; delete S.notices[id];
    S.unread.delete(id);
    S.sessions = r.data;
    if (wasActive) {
      S.activeId = S.sessions[0].id;
      renderSessions();
      await selectSession(S.activeId, { force: true });
    } else {
      renderSessions();
    }
  }

  /* -------------------------------------------------------------- thread */
  function ringSvg() {
    return `<svg class="ring" viewBox="0 0 74 74" fill="none" stroke="currentColor" stroke-width="1.4" aria-hidden="true">
      <circle cx="37" cy="37" r="12"/><circle cx="37" cy="37" r="22"/><circle cx="37" cy="37" r="33"/></svg>`;
  }
  function emptyState() {
    const hasDoc = !!activeDoc();
    const box = el('div', 'empty-state');
    box.innerHTML = `${ringSvg()}<h3>Что проверим сегодня?</h3><p>${
      hasDoc
        ? 'Задайте вопрос или напишите свою догадку — ответ будет строго по загруженному документу.'
        : 'Сначала загрузите документ слева. Затем задайте вопрос или напишите свою догадку.'
    }</p>`;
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
  const fmtNum = (n) => String(n).replace(/\B(?=(\d{3})+(?!\d))/g, '\u00A0');
  function footEl(a, q, { rethink = false } = {}) {
    const parts = [];
    if (a.document) parts.push(a.document);
    if (a.reasoning) parts.push('с размышлением');
    const u = a.usage;
    if (u && u.total) {
      let t = `${fmtNum(u.total)} ${plural(u.total, ['токен', 'токена', 'токенов'])}`;
      if (a.reasoning && u.reasoning) t += `, из них на размышление ${fmtNum(u.reasoning)}`;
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
  function explainEl(a, delay = 350) {
    const n = el('article', 'msg a explain');
    const head = el('div', 'a-head');
    head.innerHTML = '<span class="badge info"><span>Объяснение</span></span>';
    n.append(head);
    const txt = el('div', 'x-text');
    String(a.text || '').split(/\n{2,}|\n/).filter(Boolean).forEach((para) => {
      const p = el('p');
      p.textContent = para;
      txt.append(p);
    });
    n.append(txt);
    if (a.status === 'answer' && !a.cited) {
      const note = el('p', 'a-note');
      note.textContent = 'Это пересказ без дословной цитаты: проверьте по документу.';
      n.append(note);
    }
    (a.citations || []).forEach((c, i) => {
      const cite = el('div', 'cite');
      cite.innerHTML = '<div class="cite-clip"><div class="cite-body"><div class="cite-label"></div><div class="cite-quote"></div></div></div>';
      $('.cite-label', cite).textContent = 'Цитата' + (c.source_location ? ' · ' + c.source_location : '');
      $('.cite-quote', cite).textContent = c.quote;
      n.append(cite);
      setTimeout(() => cite.classList.add('open'), reduced ? 0 : delay + i * 120);
    });
    if (a.partial) {
      const note = el('p', 'a-note');
      note.textContent = 'Документ большой, поэтому ответ строился по наиболее подходящим фрагментам.';
      n.append(note);
    }
    const foot = footEl(a, null);
    if (foot) n.append(foot);
    return n;
  }
  function answerEl(a, delay = 350, q = null) {
    const yes = a.verdict === 'yes';
    const n = el('article', 'msg a');
    const head = el('div', 'a-head');
    head.innerHTML = `<span class="badge ${yes ? 'yes' : 'no'}">${yes ? checkIcon() : crossIcon()}<span>${yes ? 'Да' : 'Нет'}</span></span>`;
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
      cite.innerHTML = '<div class="cite-clip"><div class="cite-body"><div class="cite-label"></div><div class="cite-quote"></div></div></div>';
      $('.cite-label', cite).textContent = 'Цитата' + (a.source_location ? ' · ' + a.source_location : '');
      $('.cite-quote', cite).textContent = a.quote;
      n.append(cite);
      setTimeout(() => cite.classList.add('open'), reduced ? 0 : delay);
    }
    if (!yes && a.partial) {
      const note = el('p', 'a-note');
      note.textContent = 'Документ большой, поэтому проверка шла по наиболее подходящим фрагментам.';
      n.append(note);
    }
    const foot = footEl(a, q, { rethink: true });
    if (foot) n.append(foot);
    return n;
  }
  function renderThread(messages) {
    const th = $('#thread');
    th.innerHTML = '';
    if (!messages.length) { th.append(emptyState()); return; }
    let lastQ = null;
    messages.forEach((m, i) => {
      if (m.role === 'user') lastQ = { text: m.text, kind: m.kind };
      const node = m.role === 'user'
        ? questionEl(m.kind === 'batch' ? batchTitle(m.claims ? m.claims.length : 0) : m.text)
        : (m.kind === 'batch' ? batchCardEl(m.items, m).node
          : m.kind === 'explain' ? explainEl(m, 250 + i * 20)
          : answerEl(m, 250 + i * 20, lastQ && !lastQ.kind ? lastQ : null));
      node.style.animationDelay = Math.min(i * 35, 350) + 'ms';
      th.append(node);
    });
  }
  function clearEmptyState() {
    const e = $('#thread .empty-state');
    if (e) { e.style.animation = 'vanish .25s var(--ease) forwards'; setTimeout(() => e.remove(), 260); }
  }
  function scrollDown(smooth = true) {
    const w = $('#thread-wrap');
    w.scrollTo({ top: w.scrollHeight, behavior: smooth && !reduced ? 'smooth' : 'auto' });
  }
  function appendLive(node) {
    $('#thread').append(node);
    scrollDown();
    return node;
  }
  function waitingEl() {
    return el('div', 'waiting', '<i></i><i></i><i></i>');
  }
  function clearErrors() {
    document.querySelectorAll('#thread .msg.err').forEach((n) => softRemove(n, 'removing', 300));
  }
  function showError(res) {
    clearErrors();
    const n = el('div', 'msg err', `<span data-icon="warning"></span><div><p></p></div>`);
    $('p', n).textContent = res.error || 'Что-то пошло не так. Попробуйте ещё раз.';
    fillIcons(n);
    if (res.code === 'no_key' || res.code === 'invalid_key' || res.code === 'bad_settings') {
      const b = el('button', 'btn btn-soft sm', 'Открыть настройки');
      b.type = 'button';
      b.addEventListener('click', openSettings);
      $('div', n).append(b);
    } else if (res.code === 'no_document') {
      attractDocument();
    }
    appendLive(n);
  }
  function showToastError(text) { showError({ error: text }); }
  function attractDocument() {
    const dz = $('#dropzone');
    dz.style.transition = 'box-shadow .5s, transform .5s';
    dz.style.boxShadow = '0 0 34px 4px var(--glow)';
    dz.style.transform = 'scale(1.03)';
    setTimeout(() => { dz.style.boxShadow = ''; dz.style.transform = ''; }, 1600);
  }

  /* ------------------------------------------------------------ composer */
  const qInput = $('#q');
  function autosize() {
    qInput.style.height = 'auto';
    qInput.style.height = Math.min(qInput.scrollHeight, 160) + 'px';
  }
  function updateHasText() {
    $('#composer').classList.toggle('has-text', qInput.value.trim().length > 0);
  }
  function collapseComposer(flag) {
    $('#composer-collapse').classList.toggle('collapsed', flag);
  }
  function setGear(on) { $('#gear').classList.toggle('busy', on); }

  const PLACEHOLDERS = {
    check: 'Задайте вопрос или напишите утверждение для проверки',
    explain: 'Спросите о чём угодно по документу',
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
    $('#batch-toggle').disabled = S.mode === 'explain';
    const tt = $('#think-toggle');
    tt.classList.toggle('on', S.think);
    tt.setAttribute('aria-pressed', S.think ? 'true' : 'false');
    $('#batch-think-note').classList.toggle('show', S.think);
    setGear(Object.keys(S.runs).length > 0);
  }
  function setMode(mode) {
    if (S.mode === mode) return;
    S.mode = mode;
    store.set('nc-mode', mode);
    if (mode === 'explain' && S.batchOpen) S.batchOpen = false;
    syncDock();
  }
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
      run.waitNode = appendLive(waitingEl());
    }
  }
  function restoreRunView(sid) {
    if (!S.runs[sid]) return;
    attachRunView(sid);
  }

  async function submit() {
    const sid = S.activeId;
    if (!sid || S.runs[sid]) return;
    const text = qInput.value.trim();
    if (!text) return;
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
    await execAsk(sid, run, run.preset || null);
  }
  async function execAsk(sid, run, clarification) {
    const opts = { reasoning: run.reasoning };
    const send = () => {
      if (run.mode === 'explain') return call('explain_question', sid, run.text, opts);
      if (clarification) return call('ask_clarified', sid, run.text, clarification, opts);
      return call('ask', sid, run.text, opts);
    };
    const [res] = await Promise.all([send(), sleep(reduced ? 0 : 450)]);
    if (S.runs[sid] !== run) return;         // the session was deleted meanwhile
    finishAsk(sid, run, res);
  }
  async function finishAsk(sid, run, res) {
    const active = sid === S.activeId;
    const wait = run.waitNode;
    run.waitNode = null;
    if (wait && wait.isConnected) {
      wait.classList.add('leaving');
      await sleep(reduced ? 0 : 250);
      wait.remove();
    }
    if (S.runs[sid] !== run) return;
    if (!res.ok) {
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
    if (sid === S.activeId) {
      appendLive(d.kind === 'explain' ? explainEl(d) : answerEl(d, 350, { text: run.text }));
      setTimeout(() => scrollDown(), 900);   // after the citation has expanded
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
  const MAX_CLAIMS = 30;
  const VERDICT_TEXT = { pending: 'Ждёт', yes: 'Да', no: 'Нет', unclear: 'Уточнить', error: 'Ошибка', skipped: 'Не проверено' };

  function parseClaims(text) {   // same rules as backend/batch.py
    return text.split(/\r?\n/)
      .map((l) => l.replace(/^\s*(?:[-•*–]|\d+[.)])\s+/, '').replace(/\s+/g, ' ').trim())
      .filter(Boolean)
      .map((l) => l.slice(0, 500));
  }
  function batchTitle(n) {
    return `Проверка списка: ${n} ${plural(n, ['утверждение', 'утверждения', 'утверждений'])}`;
  }

  function fillBatchRow(row, it) {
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
      if (it.source_location) {
        const loc = el('div', 'b-loc');
        loc.textContent = it.source_location;
        body.append(loc);
      }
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
    const parts = [`Проверено ${items.length - c.pending - c.skipped} из ${items.length}`];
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
          if (!prev || prev.verdict !== it.verdict) fillBatchRow(rowEls[i], it);
          api.items[i] = it;
        });
        $('.b-summary', node).textContent = summaryText(api.items);
      },
      finish(note, m = {}) {
        const saved = $('.b-saved', node);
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
        const foot = footEl(m, null);
        const slot = $('.b-usage-slot', node);
        slot.replaceChildren();
        if (foot) slot.append(foot);
      },
    };
    api.update(items);
    if (meta.kind === 'batch' || meta.items) api.finish(meta.cancelled ? 'Проверка была остановлена.' : meta.note, meta);
    return api;
  }

  function updateBatchCount() {
    const n = parseClaims($('#batch-text').value).length;
    const cnt = $('#batch-count');
    cnt.textContent = n ? `${n} из ${MAX_CLAIMS}` : `До ${MAX_CLAIMS} утверждений`;
    cnt.classList.toggle('bad', n > MAX_CLAIMS);
    $('#batch-run').disabled = n === 0 || n > MAX_CLAIMS;
  }
  function updateBatchProgress(run) {
    const done = run.done || 0;
    $('#batch-progress-text').textContent = `Проверено ${done} из ${run.total}`;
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
  async function runBatch() {
    const sid = S.activeId;
    if (!sid || activeRun()) return;
    const text = $('#batch-text').value;
    const claims = parseClaims(text);
    if (!claims.length || claims.length > MAX_CLAIMS) return;
    const r = await call('start_batch', sid, text, askOptions());
    if (!r.ok) {                                  // e.g. no document or no key: show it like any other error
      closeBatch();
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
    const meta = { document: d.document, reasoning: d.reasoning, usage: d.usage };
    if (live) {
      if (d.state === 'cancelled') run.card.finish('Проверка была остановлена. Готовые результаты сохранены.', meta);
      else if (d.state === 'failed' && worked) run.card.finish(d.error, meta);
      else if (d.state === 'failed') {                // nothing was checked: remove the empty card, show the reason
        softRemove(run.card.node, 'removing', 300);
        if (run.qNode) softRemove(run.qNode, 'removing', 300);
        showError({ error: failedText, code: /Ключ API/.test(failedText) ? 'invalid_key' : '' });
      } else run.card.finish(null, meta);
    } else if (d.state === 'failed' && !worked) {
      S.notices[sid] = { error: failedText };
    }
    if (!live) S.unread.add(sid);
    if (d.session) patchSession(d.session);
    if (d.state === 'done') $('#batch-text').value = '';
    renderSessions();
    syncDock();
    setTimeout(() => scrollDown(), 700);
  }
  async function stopBatch() {
    const run = activeRun();
    if (!run || run.kind !== 'batch') return;
    run.stopping = true;
    updateBatchProgress(run);
    await call('cancel_batch', run.jobId);
  }

  /* ----------------------------------------------------------- document */
  const docEl = $('#doc');
  const fmtChars = (n) => (n >= 1e6 ? (n / 1e6).toFixed(1).replace('.', ',') + ' млн' : n >= 1e3 ? Math.round(n / 1e3) + ' тыс.' : String(n));

  function renderDoc() {
    if (S.upload) return;                       // the upload animation owns the card until it ends
    const info = activeDoc();
    if (info) {
      $('#doc-name').textContent = info.name;
      $('#doc-name').title = info.name;
      $('#doc-status').textContent = `Загружен · ${fmtChars(info.chars)} знаков · ${info.chunks} ${plural(info.chunks, ['фрагмент', 'фрагмента', 'фрагментов'])}`;
      const warn = $('#doc-warn');
      warn.textContent = (info.warnings || []).join(' ');
      warn.classList.toggle('show', !!(info.warnings && info.warnings.length));
      docEl.dataset.state = 'loaded';
    } else {
      docEl.dataset.state = 'empty';
    }
    $('#lib-open').hidden = S.documents.length === 0;
    $('#doc-library').hidden = S.documents.length < 2;
    renderLibrary();
    const empty = $('#thread .empty-state');
    if (empty) empty.replaceWith(emptyState());
  }

  /* ------------------------------------------------------------ library */
  function libOpen() { return $('#lib').classList.contains('open'); }
  function setLib(on) {
    $('#lib').classList.toggle('open', on);
    $('#lib').setAttribute('aria-hidden', on ? 'false' : 'true');
    $('#doc-library').setAttribute('aria-expanded', on ? 'true' : 'false');
    $('#doc-library').classList.toggle('open', on);
    if (on) renderLibrary();
  }
  function hidePopovers() { setLib(false); }
  function renderLibrary() {
    const ul = $('#lib-list');
    const cur = activeDoc();
    ul.replaceChildren();
    S.documents.forEach((d) => {
      const li = el('li', 'lib-item' + (cur && cur.id === d.id ? ' current' : ''));
      li.dataset.id = d.id;
      li.tabIndex = 0;
      li.innerHTML = '<div class="lib-main"><div class="lib-name"></div><div class="lib-meta"></div></div>' +
        `<button class="icon-btn sm" type="button" data-act="lib-del" aria-label="Удалить из библиотеки" title="Удалить из библиотеки">${ICONS.trash}</button>` +
        '<div class="lib-confirm"><span>Удалить?</span><button class="btn btn-del" type="button" data-act="lib-del-yes">Да</button>' +
        '<button class="btn btn-soft" type="button" data-act="lib-del-no">Нет</button></div>';
      $('.lib-name', li).textContent = d.name;
      $('.lib-name', li).title = d.name;
      $('.lib-meta', li).textContent = `${fmtChars(d.chars)} знаков`;
      ul.append(li);
    });
  }
  async function chooseDocument(id) {
    const sid = S.activeId;
    const r = await call('select_document', sid, id);
    if (!r.ok) { showBanner(r.error); return; }
    patchSession(r.data);
    setLib(false);
    renderDoc();
    docEl.classList.remove('flash-ok'); void docEl.offsetWidth; docEl.classList.add('flash-ok');
    setTimeout(() => docEl.classList.remove('flash-ok'), 1600);
  }
  async function deleteDocument(id) {
    const r = await call('remove_document', id);
    if (!r.ok) { showBanner(r.error); return; }
    S.documents = r.data.documents;
    S.sessions = r.data.sessions;
    renderSessions();
    renderDoc();
    if (!S.documents.length) setLib(false);
  }
  function bindLibrary() {
    const toggle = () => setLib(!libOpen());
    $('#doc-library').addEventListener('click', toggle);
    $('#lib-open').addEventListener('click', toggle);
    $('#lib-upload').addEventListener('click', () => { setLib(false); pickDocument(); });
    $('#lib-list').addEventListener('click', (e) => {
      const li = e.target.closest('.lib-item');
      if (!li) return;
      const act = e.target.closest('[data-act]');
      if (!act) { chooseDocument(+li.dataset.id); return; }
      e.stopPropagation();
      if (act.dataset.act === 'lib-del') li.classList.add('confirming');
      else if (act.dataset.act === 'lib-del-no') li.classList.remove('confirming');
      else if (act.dataset.act === 'lib-del-yes') deleteDocument(+li.dataset.id);
    });
    $('#lib-list').addEventListener('keydown', (e) => {
      const li = e.target.closest('.lib-item');
      if (li && e.target === li && (e.key === 'Enter' || e.key === ' ')) { e.preventDefault(); chooseDocument(+li.dataset.id); }
    });
  }

  function showBanner(text) {
    const b = $('#doc-banner');
    b.classList.remove('show');
    void b.offsetWidth;
    $('#doc-banner-text').textContent = text;
    b.classList.add('show');
  }
  function hideBanner() { $('#doc-banner').classList.remove('show'); }

  let creep = null;
  function setProgress(v) {
    const bar = $('#progress-bar');
    const cur = parseFloat(bar.dataset.v || '0');
    const next = Math.max(cur, Math.min(1, v));
    bar.dataset.v = next;
    bar.style.transform = `scaleX(${next})`;
  }
  function beginUpload(name) {
    if (S.upload) return;
    hideBanner();
    S.upload = { name, started: performance.now() };
    $('#up-name').textContent = name;
    const bar = $('#progress-bar');
    bar.dataset.v = '0';
    bar.style.transform = 'scaleX(0)';
    const file = $('.up-file');
    file.style.animation = 'none'; void file.offsetWidth; file.style.animation = '';
    docEl.dataset.state = 'uploading';
    clearInterval(creep);
    creep = setInterval(() => {
      const cur = parseFloat(bar.dataset.v || '0');
      if (cur < 0.8) setProgress(cur + (0.85 - cur) * 0.09);
    }, 300);
  }
  async function finishUpload(res) {
    if (!S.upload) beginUpload('Документ');
    const up = S.upload;
    const elapsed = performance.now() - up.started;
    if (elapsed < 1300 && !reduced) await sleep(1300 - elapsed);
    clearInterval(creep);
    if (res.ok && res.data && res.data.document) {
      setProgress(1);
      await sleep(reduced ? 0 : 500);
      S.upload = null;
      S.documents = res.data.documents || S.documents;
      if (res.data.session) patchSession(res.data.session);
      renderDoc();
      docEl.classList.remove('flash-ok');
      void docEl.offsetWidth;
      docEl.classList.add('flash-ok');
      setTimeout(() => docEl.classList.remove('flash-ok'), 1600);
    } else {
      S.upload = null;
      docEl.dataset.state = activeDoc() ? 'loaded' : 'empty';
      showBanner((res && res.error) || 'Не удалось загрузить файл.');
    }
    S.upload = null;
  }

  async function pickDocument() {
    if (S.upload) return;
    const res = await call('pick_document', S.activeId);
    if (res.ok && res.data && res.data.cancelled) { S.upload = null; return; }
    await finishUpload(res);
  }
  function toBase64(buf) {
    let bin = '';
    const bytes = new Uint8Array(buf);
    for (let i = 0; i < bytes.length; i += 0x8000) bin += String.fromCharCode.apply(null, bytes.subarray(i, i + 0x8000));
    return btoa(bin);
  }
  async function dropFile(file) {
    if (S.upload) return;
    if (!/\.(txt|docx|pdf)$/i.test(file.name)) {
      return showBanner('Поддерживаются только файлы .txt, .docx и .pdf.');
    }
    beginUpload(file.name);
    let res;
    if (file.pywebviewFullPath) {
      res = await call('load_document_path', file.pywebviewFullPath, S.activeId);
    } else {
      try {
        res = await call('load_document_bytes', file.name, toBase64(await file.arrayBuffer()), S.activeId);
      } catch (e) {
        res = { ok: false, error: 'Не удалось прочитать файл.' };
      }
    }
    await finishUpload(res);
  }
  function bindDocument() {
    const dz = $('#dropzone');
    dz.addEventListener('click', pickDocument);
    dz.addEventListener('keydown', (e) => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); pickDocument(); } });
    $('#doc-replace').addEventListener('click', pickDocument);
    let depth = 0;
    window.addEventListener('dragenter', (e) => { e.preventDefault(); depth++; document.body.classList.add('dragging'); });
    window.addEventListener('dragleave', () => { depth = Math.max(0, depth - 1); if (!depth) document.body.classList.remove('dragging'); });
    window.addEventListener('dragover', (e) => e.preventDefault());
    window.addEventListener('drop', (e) => {
      e.preventDefault();
      depth = 0;
      document.body.classList.remove('dragging');
      const f = e.dataTransfer && e.dataTransfer.files && e.dataTransfer.files[0];
      if (f) dropFile(f);
    });
  }

  /* ----------------------------------------------------------- settings */
  const settingsPanel = $('#settings');
  function fillSettings() {
    const s = S.settings;
    $('#model-id').value = s.model_id;
    $('#base-url').value = s.base_url;
    $('#explain-toggle').checked = s.explain !== false;
    $('#model-hint').textContent = 'ID из каталога сервиса, обычно вида vendor/model. В интерфейсе: ' + s.model_label;
    $('#key-mask').textContent = s.key_mask;
    $('#key-input').value = '';
    $('#key-block').dataset.mode = s.has_key ? 'view' : 'edit';
    setResult('');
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
  function openSettings() {
    fillSettings();
    const gear = $('#gear');
    gear.classList.remove('spin-once');
    void gear.offsetWidth;
    gear.classList.add('spin-once');
    gear.querySelector('svg').addEventListener('animationend', () => gear.classList.remove('spin-once'), { once: true });
    $('#scrim').classList.add('on');
    settingsPanel.classList.add('open');
    settingsPanel.setAttribute('aria-hidden', 'false');
    setTimeout(() => (S.settings.has_key ? $('#model-id') : $('#key-input')).focus(), 350);
  }
  function closeSettings() {
    $('#scrim').classList.remove('on');
    settingsPanel.classList.remove('open');
    settingsPanel.setAttribute('aria-hidden', 'true');
  }
  function formValues() {
    const v = {
      model_id: $('#model-id').value.trim(),
      base_url: $('#base-url').value.trim(),
      explain: $('#explain-toggle').checked,
    };
    const key = $('#key-input').value.trim();
    if (key) v.api_key = key;
    return v;
  }
  async function testConnection() {
    const btn = $('#test-conn');
    btn.disabled = true;
    setResult('');
    const res = await call('test_connection', formValues());
    btn.disabled = false;
    setResult(res.ok ? res.data : res.error, res.ok ? 'ok' : 'bad');
  }
  async function saveSettings() {
    const btn = $('#save-settings');
    btn.disabled = true;
    const res = await call('save_settings', formValues());
    btn.disabled = false;
    if (!res.ok) return setResult(res.error, 'bad');
    S.settings = res.data;
    $('#model-label').textContent = res.data.model_label;
    fillSettings();
    setResult('Настройки сохранены.', 'ok');
  }

  /* --------------------------------------------------------------- init */
  window.NutriChek = {
    onEvent(e) {
      if (!e) return;
      if (e.event === 'doc_start') beginUpload(e.name || 'Документ');
      else if (e.event === 'doc_progress') setProgress(e.value || 0);
    },
  };

  function bindStatic() {
    $('#theme-toggle').addEventListener('click', toggleTheme);
    $('#new-session').addEventListener('click', newSession);
    $('#gear').addEventListener('click', openSettings);
    $('#settings-close').addEventListener('click', closeSettings);
    $('#scrim').addEventListener('click', closeSettings);
    $('#key-replace').addEventListener('click', () => {
      $('#key-block').dataset.mode = 'edit';
      setTimeout(() => $('#key-input').focus(), 250);
    });
    $('#test-conn').addEventListener('click', testConnection);
    $('#save-settings').addEventListener('click', saveSettings);

    $('#think-toggle').addEventListener('click', toggleThink);
    document.querySelectorAll('#modes .mode').forEach((b) => b.addEventListener('click', () => setMode(b.dataset.mode)));
    bindLibrary();
    document.addEventListener('click', (e) => {
      if (libOpen() && !e.target.closest('#lib') && !e.target.closest('#doc-library') && !e.target.closest('#lib-open')) setLib(false);
    });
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
    qInput.addEventListener('input', () => { autosize(); updateHasText(); });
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
      if (e.key === 'Escape' && settingsPanel.classList.contains('open')) { closeSettings(); return; }
      if (e.key === 'Escape' && libOpen()) { setLib(false); return; }
      if (e.key === 'Escape' && S.batchOpen && !activeRun()) closeBatch();
    });
  }

  async function init() {
    fillIcons();
    bindScrollers();
    bindStatic();
    bindDocument();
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
    S.sessions = d.sessions;
    S.documents = d.documents || [];
    applyTheme(d.settings.theme === 'dark' ? 'dark' : 'light', false);
    $('#model-label').textContent = d.settings.model_label;
    S.activeId = S.sessions[0].id;
    renderDoc();
    renderSessions();
    setTopbarTitle(S.sessions[0].title);
    const msgs = await call('get_messages', S.activeId);
    renderThread(msgs.ok ? msgs.data : []);
    syncDock();
    resumeBatch(S.activeId);
    updateHasText();
    qInput.focus();
  }

  init();
})();
