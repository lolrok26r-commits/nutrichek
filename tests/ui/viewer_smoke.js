/* Smoke test of the document viewer and of the short messages, in a simulated window (jsdom) with a fake Python
   bridge: text put back together (paragraphs, bullets, headings, no gaps) with the highlight on the right words,
   font size, reading progress, copying, the messages placed above the input bar and titles shortened by words.
   Run: npm install && node viewer_smoke.js */
const { JSDOM, VirtualConsole } = require('jsdom');
const fs = require('fs');
const path = require('path');
const webDir = path.join(__dirname, '..', '..', 'web') + path.sep;
const html = fs.readFileSync(webDir + 'index.html', 'utf8').replace(/^\uFEFF/, '').replace(/<link[^>]+fonts\.(googleapis|gstatic)[^>]*>/g, '');
const hyphenCode = fs.readFileSync(webDir + 'hyphen.js', 'utf8');
const code = fs.readFileSync(webDir + 'app.js', 'utf8').replace(/^\uFEFF/, '');
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const results = [];
const ok = (name, cond) => results.push((cond ? 'PASS ' : 'FAIL ') + name);

const LONG_TITLE = 'подготовь меня к мониторинговой по всей биохимии витаминов и минералов';
const RAW = [
  'Белок состоит из последовательности цепочки',
  'аминокислот — аминокислоты между собой соединены',
  'пептидной связью.',
  'Эта цепочка в пространстве определенным образом',
  'укладывается в альфа-спираль или бета-лист, между',
  'собой изгибы цепочки удерживаются водородными',
  'связями.', '', '', '', '',
  'Вторичная структура образуется водородными связями.',
  'Третичная структура — уже уложенные спирали и листы.', '',
  '● При присоединении сульфатной группы SO4 эти жиры становятся',
  'водорастворимыми и способными транспортироваться',
  '● Из 2 молекул цистеина синтезируется глутатион',
  '', '', '', '', '',
  'Конспект к уроку «Сера» 4', '',
].join('\n');
const span = (needle) => { const a = RAW.indexOf(needle); return [a, a + needle.length]; };
const RANGES = [span('соединены\nпептидной'), span('глутатион')];
const SESSIONS = [{ id: 's1', title: 'Тест', pinned: false }, { id: 's2', title: LONG_TITLE, pinned: false }];
const SETTINGS = { base_url: 'https://polza.ai/api/v1', model_id: 'x/y', model_label: 'y', theme: 'light', explain: true, memory_turns: 3, scale: 1, price_in: 0, price_out: 0,
  key_protected: false, has_key: true, key_mask: '****', tts_voice: '', tts_model: '', tts_price: 0, tts_confirm: true, tts_daily_limit: 0, tts_read_quote: true, tts_ready: false,
  extra_keys: [{ id: 'service' }, { id: 'voice' }], prompt_defaults: {}, name_files: true };
const errors = [], calls = [];
const handlers = {
  bootstrap: () => ({ version: '1.3.68', settings: SETTINGS, sessions: SESSIONS, documents: [{ id: 7, name: 'Конспект Сера(1).pdf', folder_id: null, size: 1000, chunks: 4 }], folders: [], features: {} }),
  get_messages: () => [
    { id: 1, role: 'user', text: 'Белок состоит из аминокислот?' },
    { id: 2, role: 'assistant', kind: 'check', verdict: 'yes', explanation: 'Да.', quote: 'Белок состоит из последовательности цепочки', source_location: 'Стр. 5', document: 'Конспект Сера(1).pdf', document_id: 7 },
  ],
  document_view: () => ({ name: 'Конспект Сера(1).pdf', start: 0, end: 2, total: 4,
    chunks: [{ i: 0, label: 'Стр. 3', text: 'Короткий первый фрагмент без переносов.' }, { i: 1, label: 'Стр. 5–6', text: RAW }],
    highlight: { chunk: 1, ranges: RANGES } }),
  delete_session: () => [SESSIONS[0]],
  balance: () => ({ available: 1234.5, currency: 'RUB' }),
  set_scale: (v) => v,
};
const vcon = new VirtualConsole();
vcon.on('jsdomError', (e) => errors.push(String(e.detail || e.message || e)));
const dom = new JSDOM(html, { url: 'http://localhost/', runScripts: 'outside-only', pretendToBeVisual: true, virtualConsole: vcon });
const w = dom.window;
w.matchMedia = () => ({ matches: false, addEventListener() {}, removeEventListener() {} });
w.HTMLElement.prototype.scrollTo = function () {}; w.Element.prototype.scrollTo = function () {}; w.Element.prototype.scrollIntoView = function () {};
w.Element.prototype.animate = function () { const a = { onfinish: null, cancel() {}, finished: Promise.resolve() }; setTimeout(() => a.onfinish && a.onfinish(), 0); return a; };   // no Web Animations in jsdom
w.pywebview = { api: new Proxy({}, { get: (_, name) => async (...a) => { calls.push([name, ...a]); const h = handlers[name]; return { ok: true, data: h ? await h(...a) : null }; } }) };
try { w.eval(hyphenCode); w.eval(code); } catch (e) { errors.push('eval: ' + e.stack); }
const d = w.document;
const strip = (t) => t.replace(/\u00AD/g, '');
const text = (n) => strip(n.textContent).replace(/\s+/g, ' ').trim();

(async () => {
  const deadline = Date.now() + 5000;
  while (!calls.some(([name]) => name === 'balance') && Date.now() < deadline) await sleep(50);
  /* 1. the messages sit above the input bar */
  const dock = d.querySelector('#dock');
  dock.getBoundingClientRect = () => ({ top: 560, left: 280, width: 700, height: 130, right: 980, bottom: 690, x: 280, y: 560 });
  w.dispatchEvent(new w.Event('resize'));
  const root = d.documentElement.style;
  ok('the input bar\'s place is measured: free room above it', root.getPropertyValue('--dock-up') === (w.innerHeight - 560 + 12) + 'px');
  ok('and its centre and width, so messages are centred over the bar, not the window', root.getPropertyValue('--dock-cx') === '630px' && root.getPropertyValue('--dock-w') === '700px');
  dock.getBoundingClientRect = () => ({ top: 0, left: 0, width: 0, height: 0 });
  w.dispatchEvent(new w.Event('resize'));
  ok('when the bar is hidden the variables go away and the old place is used', !root.getPropertyValue('--dock-up'));

  /* 1b. balance only in the settings; hyphens in names */
  ok('the balance chip is no longer in the top bar', !d.querySelector('.topbar #balance-chip') && !d.querySelector('.topbar-right #balance-chip'));
  ok('it is in the settings, in its own row', !!d.querySelector('#settings #balance-row #balance-chip'));
  ok('the row shows the balance once the service answered', !d.querySelector('#balance-row').hidden && text(d.querySelector('#balance-chip')) === '1 234,50 ₽');
  const title2 = d.querySelector('.session[data-id="s2"] .s-title');
  const snippet = Array.from(LONG_TITLE).slice(0, 30).join("").trimEnd() + "\u2026";
  ok("the sidebar shows an abbreviated title with syllable breaks and preserves the full title", /\u00AD/.test(title2.textContent) && strip(title2.textContent) === snippet && title2.title === LONG_TITLE);
  ok("the visible title follows the syllable breaking rules", title2.textContent === w.NutriHyphen.hyphenate(snippet));
  const sel = w.getSelection(); const rng = d.createRange(); rng.selectNodeContents(title2); sel.removeAllRanges(); sel.addRange(rng);
  let copied = null; const cev = new w.Event('copy', { bubbles: true, cancelable: true }); cev.clipboardData = { setData: (type, v) => { copied = v; } };
  d.dispatchEvent(cev);
  ok('copying a title puts the plain text on the clipboard (no hidden characters)', copied === LONG_TITLE && cev.defaultPrevented);

  /* 1c. the size of the interface */
  d.querySelector('#gear').click(); await sleep(200);
  const range = d.querySelector('#scale-input');
  range.value = '120'; range.dispatchEvent(new w.Event('change', { bubbles: true }));
  await sleep(480);
  ok('the size settles at the requested scale', d.querySelector('#stage').style.getPropertyValue('--s') === '1.2' && d.querySelector('#stage').hasAttribute('data-scaled'));
  ok('and is saved without pressing «Сохранить»', calls.some((c) => c[0] === 'set_scale' && c[1] === 1.2));
  d.querySelector('#scrim').click(); await sleep(150); d.querySelector('#gear').click(); await sleep(250);
  ok('opening the settings again shows the size that is really applied (not the old number)', d.querySelector('#scale-input').value === '120' && d.querySelector('#scale-value').textContent === '120%');
  range.value = '100'; range.dispatchEvent(new w.Event('change', { bubbles: true }));
  await sleep(480);
  ok('back to 100% restores the final geometry',
    d.querySelector('#stage').style.getPropertyValue('--s') === '1' && !d.querySelector('#stage').hasAttribute('data-scaled'));
  ok('reset to 100% is saved and shown immediately',
    calls.some((c) => c[0] === 'set_scale' && c[1] === 1) && d.querySelector('#scale-value').textContent === '100%');
  d.querySelector('#scrim').click(); await sleep(200);

  /* 2. a deleted session: the title is shortened by words */
  const li = d.querySelector('.session[data-id="s2"]');
  li.insertAdjacentHTML('beforeend', '<button data-act="delete-yes" type="button"></button>');
  li.querySelector('[data-act="delete-yes"]').click();
  await sleep(300);
  const undo = d.querySelector('#undo-bar .undo-text');
  ok('«session deleted» is shown', !!undo && /удалена$/.test(strip(undo.textContent)));
  ok('a long title is shortened at a word, never in the middle of one', /«подготовь меня к мониторинговой по всей…»/.test(strip(undo.textContent)) && !/биох/.test(strip(undo.textContent)));
  ok('the full title stays available as a hint', d.querySelector('#undo-bar').title === LONG_TITLE);

  /* 3. the viewer */
  const open = [...d.querySelectorAll('button')].find((b) => b.textContent.trim() === 'В документе');
  ok('the answer has «В документе»', !!open);
  open.click();
  await sleep(400);
  const chunks = d.querySelectorAll('#viewer-body .v-chunk');
  ok('both fragments are cards', chunks.length === 2 && chunks[0].tagName === 'ARTICLE');
  ok('the page label is a chip', text(chunks[1].querySelector('.v-label')) === 'Стр. 5–6' && !!chunks[1].querySelector('.v-label svg'));
  ok('the fragment found by the quote is marked as the target', chunks[1].classList.contains('target') && !chunks[0].classList.contains('target'));
  const body = chunks[1].querySelector('.v-text');
  const paras = [...body.querySelectorAll('p.v-p')];
  ok('hard-wrapped lines are joined into three paragraphs', paras.length === 3);
  ok('a sentence that runs to the page edge and a capital letter on the next line is still one paragraph', text(paras[2]) === 'Вторичная структура образуется водородными связями. Третичная структура — уже уложенные спирали и листы.');
  ok('the first paragraph reads as one sentence flow', text(paras[0]) === 'Белок состоит из последовательности цепочки аминокислот — аминокислоты между собой соединены пептидной связью.');
  ok('no raw line breaks are left in the text', [...body.querySelectorAll('p,li,h4')].every((n) => !/\n/.test(n.textContent)));
  const items = [...body.querySelectorAll('.v-list li')];
  ok('bullets become a list without the dot character', items.length === 2 && !/^[●•]/.test(strip(items[0].textContent).trim()));
  ok('a wrapped bullet is one item', text(items[0]) === 'При присоединении сульфатной группы SO4 эти жиры становятся водорастворимыми и способными транспортироваться');
  ok('a short line standing alone is a heading', body.querySelectorAll('h4.v-h').length === 1 && text(body.querySelector('h4.v-h')) === 'Конспект к уроку «Сера» 4');
  ok('the big empty gaps are gone (no empty blocks)', [...body.querySelectorAll('p,li,h4')].every((n) => n.textContent.trim().length > 0));
  const marks = [...body.querySelectorAll('mark')].map((m) => strip(m.textContent));
  ok('a highlight that runs across a line break still covers exactly those words', marks.slice(0, -1).join('') === 'соединены пептидной' && marks[marks.length - 1] === 'глутатион');
  ok('the second highlight is in the list item', !!items[1].querySelector('mark') && strip(items[1].querySelector('mark').textContent) === 'глутатион');
  ok('a fragment without breaks is one paragraph', chunks[0].querySelectorAll('.v-p').length === 1);

  /* 4. tools */
  ok('reading map and voice for selected text exist', !!d.querySelector('.reading-track') && !!d.querySelector('.reading-actions .a-listen'));
  ok('font size buttons and the progress line exist', d.querySelectorAll('.v-tools .v-tool').length === 2 && !!d.querySelector('.v-progress i'));
  d.querySelectorAll('.v-tools .v-tool')[1].click();
  ok('A+ makes the text bigger and remembers it', d.querySelector('#viewer').style.getPropertyValue('--v-size') === '17.5px' && w.localStorage.getItem('nc-v-size') === '17.5');
  d.querySelectorAll('.v-tools .v-tool')[0].click(); d.querySelectorAll('.v-tools .v-tool')[0].click(); d.querySelectorAll('.v-tools .v-tool')[0].click(); d.querySelectorAll('.v-tools .v-tool')[0].click();
  ok('A− stops at the smallest size', d.querySelector('#viewer').style.getPropertyValue('--v-size') === '14px');
  const vb = d.querySelector('#viewer-body');
  Object.defineProperty(vb, 'scrollHeight', { configurable: true, value: 1000 });
  Object.defineProperty(vb, 'clientHeight', { configurable: true, value: 400 });
  vb.scrollTop = 300;
  vb.dispatchEvent(new w.Event('scroll'));
  await sleep(80);
  ok('the reading progress follows the scroll (300 of 600 = 50%)', d.querySelector('.v-progress').style.getPropertyValue('--vp') === '50.0%');
  const cp = chunks[1].querySelector('.v-copy');
  let written = null, fallback = false;
  Object.defineProperty(w.navigator, 'clipboard', { value: { writeText: async () => { throw new Error('denied'); } } });
  d.execCommand = cmd => { fallback = cmd === 'copy'; return false; };
  cp.click(); await sleep(60);
  ok('failed copy tries the fallback and shows an error without a tick',
    fallback && !cp.classList.contains('done') && d.querySelector('#toast').classList.contains('show') &&
    text(d.querySelector('#toast')).includes('Не удалось скопировать'));
  w.navigator.clipboard.writeText = async value => { written = value; };
  cp.click(); await sleep(60);
  ok('the clipboard receives the original fragment', written === RAW);
  ok('copying a fragment shows a tick', cp.classList.contains('done'));
  ok('the viewer opened with no script errors', errors.length === 0);

  console.log(results.join('\n'));
  console.log(errors.length ? 'ERRORS:\n' + errors.slice(0, 6).join('\n') : 'no script errors');
  process.exit(results.some((r) => r.startsWith('FAIL')) || errors.length ? 1 : 0);
})();
