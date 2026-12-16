/* Smoke test of tags and collections in a simulated window (jsdom): chips filter the chat list,
   the panel edits the tags of the open chat and saves them through the Python bridge.
   Run: node tags_smoke.js */
const { JSDOM, VirtualConsole } = require('jsdom');
const fs = require('fs');
const path = require('path');
const webDir = path.join(__dirname, '..', '..', 'web') + path.sep;
const html0 = fs.readFileSync(webDir + 'index.html', 'utf8').replace(/^\uFEFF/, '').replace(/<link[^>]+fonts\.(googleapis|gstatic)[^>]*>/g, '');
const hyphenCode = fs.readFileSync(webDir + 'hyphen.js', 'utf8');
const code = fs.readFileSync(webDir + 'app.js', 'utf8').replace(/^\uFEFF/, '');
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const results = [];
const ok = (name, cond) => results.push((cond ? 'PASS ' : 'FAIL ') + name);

const SETTINGS = { base_url: '', model_id: 'x/y', model_label: 'y', theme: 'light', explain: true, memory_turns: 3, scale: 1,
  price_in: 0, price_out: 0, key_protected: false, has_key: true, key_mask: '****', tts_voice: '', tts_model: '', tts_price: 0,
  tts_confirm: true, tts_daily_limit: 0, tts_read_quote: true, tts_ready: false, extra_keys: [{ id: 'service' }, { id: 'voice' }],
  prompt_defaults: {}, name_files: true };

const SESSIONS = [{ id: 's1', title: 'Заявка про магний', pinned: false, count: 1 },
                  { id: 's2', title: 'Добавки для клиента', pinned: false, count: 2 }];

(async () => {
  const errors = [];
  const calls = [];
  const state = {
    by_session: { s1: ['заявки'], s2: ['заявки', 'добавки'] },
    collections: [{ name: 'добавки', count: 1 }, { name: 'заявки', count: 2 }],
  };
  const vcon = new VirtualConsole();
  vcon.on('jsdomError', (e) => errors.push(String(e.detail || e.message || e)));
  const dom = new JSDOM(html0, { url: 'http://localhost/', runScripts: 'outside-only', pretendToBeVisual: true, virtualConsole: vcon });
  const w = dom.window;
  w.matchMedia = () => ({ matches: false, addEventListener() {}, removeEventListener() {} });
  w.HTMLElement.prototype.scrollTo = function () {}; w.Element.prototype.scrollTo = function () {};
  w.Element.prototype.scrollIntoView = function () {};
  w.Element.prototype.animate = function () { return { onfinish: null, cancel() {}, finished: Promise.resolve() }; };
  w.Element.prototype.getAnimations = function () { return []; };
  w.HTMLCanvasElement.prototype.getContext = () => null;
  const handlers = {
    bootstrap: () => ({ version: 'x', settings: SETTINGS, sessions: SESSIONS, documents: [], folders: [], features: {}, tags: state }),
    get_messages: () => [],
    set_session_tags: (id, names) => {
      calls.push({ name: 'set_session_tags', id, names: names.slice() });
      state.by_session[id] = names.slice();
      const counts = {};
      Object.values(state.by_session).forEach((list) => list.forEach((n) => { counts[n] = (counts[n] || 0) + 1; }));
      state.collections = Object.keys(counts).sort().map((name) => ({ name, count: counts[name] }));
      return new Promise((resolve) => setTimeout(() => resolve(
        { session_id: id, tags: names.slice(), by_session: state.by_session, collections: state.collections }), 60));
    },
    get_tags: () => ({ by_session: state.by_session, collections: state.collections }),
    delete_collection: () => ({ by_session: state.by_session, collections: state.collections }),
  };
  w.pywebview = { api: new Proxy({}, { get: (_, name) => async (...a) => {
    const h = handlers[name];
    return { ok: true, data: h ? await h(...a) : null };
  } }) };
  try { w.eval(hyphenCode); w.eval(code); } catch (e) { errors.push('eval: ' + e.stack); }
  await sleep(500);

  const d = w.document;
  const chips = () => [...d.querySelectorAll('#tag-bar .tag-chip')];
  const titles = () => [...d.querySelectorAll('#session-list .session:not(.removing) .s-title')].map((n) => n.textContent);

  ok('no script errors on start', errors.length === 0);
  ok('the tag bar is visible', !d.querySelector('#tag-bar').hidden);
  ok('chips are "all" + two collections', chips().length === 3);
  ok('a chat shows its mini tags', d.querySelectorAll('#session-list .session .s-tag').length >= 3);

  chips().find((b) => /добавки/.test(b.textContent)).click();
  await sleep(700);
  ok('the collection filter keeps only its chats', titles().length === 1 && /Добавки/.test(titles()[0]));
  ok('the chosen chip is pressed', chips().find((b) => /добавки/.test(b.textContent)).classList.contains('on'));

  chips()[0].click();
  await sleep(700);
  ok('"all chats" brings everything back', titles().length === 2);
  // the filter can switch the open chat: go back to the first one before editing its tags
  d.querySelector('#session-list .session').click();
  await sleep(400);

  d.querySelector('#btn-tags').click();
  await sleep(150);
  ok('the panel opens with its title', d.querySelector('#side-title').textContent === 'Теги и подборки');
  ok('the open chat shows its tags', [...d.querySelectorAll('.tag-pill')].map((n) => n.textContent).some((t) => /заявки/.test(t)));
  ok('all collections are listed', d.querySelectorAll('.tag-row').length === 2);

  const input = d.querySelector('#side-body .field input');
  input.value = 'важное';
  d.querySelector('#side-body .field .btn').click();
  await sleep(200);
  const saved = calls.filter((c) => c.name === 'set_session_tags').pop();
  ok('the new tag is saved for the open chat', !!saved && saved.id === 's1' && saved.names.includes('важное'));
  ok('the chat chip appears after saving', [...d.querySelectorAll('#session-list .session .s-tag')].some((n) => /важное/.test(n.textContent)));

  // two fast clicks must not lose each other: «убрать заявки» + «добавить добавки» почти одновременно
  await sleep(300);
  const rows = () => [...d.querySelectorAll('.tag-row')];
  const rowOf = (text) => rows().find((r) => r.querySelector('.tname').textContent === text);
  rowOf('заявки').querySelector('.btn').click();
  rowOf('добавки').querySelector('.btn').click();
  await sleep(400);
  const last = calls.filter((c) => c.name === 'set_session_tags').pop();
  ok('fast clicks build on each other, not on a stale list',
    !!last && last.id === 's1' && last.names.includes('добавки') && last.names.includes('важное') && !last.names.includes('заявки'));

  ok('no script errors after using tags', errors.length === 0);
  console.log(results.join('\n'));
  if (results.some((r) => r.startsWith('FAIL'))) process.exitCode = 1;
})();
