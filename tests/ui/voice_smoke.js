/* Smoke test of the reading-aloud interface in a simulated window (jsdom) with a fake Python bridge.
   Checks what a person does: press «Слушать», see the price, confirm or cancel, pause, change speed,
   download, and set the voice up in Settings. Run:  npm install && node voice_smoke.js
   (The Python test suite runs it too when node and jsdom are installed.) */
const { JSDOM, VirtualConsole } = require('jsdom');
const fs = require('fs');
const path = require('path');
const webDir = path.join(__dirname, '..', '..', 'web') + path.sep;
let html = fs.readFileSync(webDir + 'index.html', 'utf8').replace(/^\uFEFF/, '');
html = html.replace(/<link[^>]+fonts\.(googleapis|gstatic)[^>]*>/g, '');
const catalog = process.env.NC_CATALOG ? JSON.parse(fs.readFileSync(process.env.NC_CATALOG, 'utf8'))
  : { price_date: '2026-11-06', models: [
    { id: 'elevenlabs/eleven-v4', label: 'ElevenLabs v4', price: 9663, note: 'n',
      voices: [{ id: 'EXAVITQu4vr4xnSDxMaL', name: 'Sarah', hint: 'h' }, { id: 'JBFqnCBsd6RMkjVDRZzb', name: 'George', hint: 'h' }] },
    { id: 'microsoft/mai-voice-2-flash', label: 'MAI Flash', price: 1812, note: 'n',
      voices: [{ id: 'en-US-Harper:MAI-Voice-2', name: 'Harper', hint: 'h' }] }] };

const errors = [];
const vcon = new VirtualConsole();
vcon.on('jsdomError', (e) => errors.push('jsdomError: ' + (e.detail || e.message || e)));
const calls = [];
const MSGS = [
  { id: 1, role: 'user', text: 'Витамин C нужен для коллагена?' },
  { id: 2, role: 'assistant', kind: 'check', verdict: 'yes', explanation: 'Документ связывает витамин C с синтезом коллагена.', quote: 'Витамин C участвует в синтезе коллагена.', source_location: 'Стр. 12', document: 'vit.docx' },
  { id: 3, role: 'user', text: 'Расскажи про железо' },
  { id: 4, role: 'assistant', kind: 'explain', text: 'Железо входит в состав **гемоглобина**.', status: 'answer', cited: true, citations: [{ quote: 'Железо входит в состав гемоглобина.', source_location: 'Стр. 3' }] },
];
const extra = (voice) => [{ id: 'service', enabled: false, base_url: '', model_id: '', price_in: 0, price_out: 0, has_key: false, key_mask: '' },
  { id: 'voice', enabled: false, base_url: '', model_id: voice, price_in: 0, price_out: 0, has_key: false, key_mask: '' }];
const SETTINGS = { base_url: 'https://polza.ai/api/v1', model_id: 'x/y', model_label: 'y', theme: 'light', explain: true, memory_turns: 3, scale: 1,
  price_in: 0, price_out: 0, key_protected: false, has_key: true, key_mask: '****', tts_voice: '', tts_model: 'microsoft/mai-voice-2-flash',
  tts_price: 1812, tts_confirm: true, tts_daily_limit: 0, tts_read_quote: true, tts_ready: true, extra_keys: extra('microsoft/mai-voice-2-flash'), prompt_defaults: {}, name_files: true };
let est = {};
const baseEst = { cloud: true, chars: 1240, pieces: 2, chunks: ['Первый кусок.', 'Второй кусок.'], minutes: 1.4, model: 'microsoft/mai-voice-2-flash', voice: '',
  price: 1812, has_price: true, confirm: true, limit: 0, today: 0, cached_chars: 0, cached_pieces: 0, billable_chars: 1240, cost: 2.25, over_limit: false };
const MP3 = Buffer.from('ID3' + 'x'.repeat(200)).toString('base64');
const handlers = {
  bootstrap: () => ({ version: '1.3.65', settings: SETTINGS, sessions: [{ id: 's1', title: 'Тест', pinned: false }], documents: [], folders: [], features: {} }),
  get_messages: () => MSGS,
  tts_estimate: () => ({ ...baseEst, ...est }),
  tts_catalog: () => catalog,
  tts_chunk: () => ({ audio: MP3, mime: 'audio/mpeg', chars: 600, cost: 1.1, cached: false }),
  tts_test: () => ({ audio: MP3, mime: 'audio/mpeg', chars: 40, cost: 0.07 }),
  tts_download: () => ({ cancelled: false, path: 'C:\\out.mp3', cost: 2.25, chars: 1240 }),
  tts_stats: () => ({ total: { chars: 5000, rub: 9.06, calls: 4, hit: 2000, saved_rub: 3.6, hit_share: 29, per_1k: 1.8 }, today: 4.5, limit: 5, price: 1812, model: 'microsoft/mai-voice-2-flash',
    days: Array.from({ length: 14 }, (_, i) => ({ date: '2026-12-' + String(i + 1).padStart(2, '0'), chars: i * 100, rub: i * 0.2, hit: 0 })),
    models: [{ model: 'microsoft/mai-voice-2-flash', chars: 5000, rub: 9.06, calls: 4 }, { model: 'elevenlabs/eleven-v4', chars: 100, rub: 1, calls: 1 }] }),
  get_stats: () => ({ checks: 3, explain: 1, yes: 2, yes_share: 66, sessions: 1, timeline: Array.from({ length: 14 }, (_, i) => ({ date: '2026-12-' + String(i + 1).padStart(2, '0'), count: i % 3 })), review: [], places: [] }),
  usage_stats: () => ({}),
  changelog: () => new Promise((r) => setTimeout(() => r({ version: '1.3.68', notes: 'Что нового в этой версии:\n- Озвучка: файл `elevenlabs/eleven-v4` и **цена**.\n- Второй пункт.' }), 300)),
  save_settings: (v) => ({ ...SETTINGS, saved: v }),
};
const dom = new JSDOM(html, { url: 'http://localhost/', runScripts: 'outside-only', pretendToBeVisual: true, virtualConsole: vcon });
const w = dom.window;
w.matchMedia = w.matchMedia || (() => ({ matches: false, addEventListener() {}, removeEventListener() {} }));
w.HTMLElement.prototype.scrollTo = function () {}; w.Element.prototype.scrollTo = function () {}; w.Element.prototype.scrollIntoView = function () {};
w.URL.createObjectURL = () => 'blob:fake'; w.URL.revokeObjectURL = () => {};
const audios = [];
w.Audio = function (src) { const a = { src, paused: true, playbackRate: 1, duration: 10, currentTime: 0,
  play() { a.paused = false; audios.push(a); return Promise.resolve(); }, pause() { a.paused = true; }, removeAttribute() {}, load() {} };
  Object.defineProperty(a,'src',{set(value){src=value;setTimeout(()=>a.onloadedmetadata?.(),0);},get(){return src;}});
  return a; };
w.pywebview = { api: new Proxy({}, { get: (_, name) => async (...args) => { calls.push([name, ...args]); const h = handlers[name]; return { ok: true, data: h ? await h(...args) : null }; } }) };
const code = fs.readFileSync(webDir + 'app.js', 'utf8').replace(/^\uFEFF/, '');
try { w.eval(code); } catch (e) { errors.push('eval app.js: ' + e.stack); }
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const results = [];
const ok = (name, cond) => results.push((cond ? 'PASS ' : 'FAIL ') + name);
const count = (name) => calls.filter((c) => c[0] === name).length;

(async () => {
  await sleep(1500);
  const d = w.document;
  const groups = () => d.querySelectorAll('#thread .a-listen');
  const pop = () => d.querySelector('.tts-pop');
  const state = (i = 0) => groups()[i].dataset.state;
  const click = async (node, ms = 120) => { node.click(); await sleep(ms); };

  ok('listen group under each answer', groups().length === 2);
  ok('the download pill exists next to it', !!d.querySelector('.a-listen .a-dl') && d.documentElement.dataset.tts === '1');
  ok('the speaker icon carries its animated parts', !!d.querySelector('.a-listen-main .ic-speaker .sp-w1'));
  ok('the button label does not reuse the settings page\'s global .lbl class (it made the button tall)', !d.querySelector('.a-listen .lbl') && !!d.querySelector('.a-listen-main .al'));

  /* 1. paid reading asks first */
  await click(groups()[0].querySelector('.a-listen-main'));
  ok('the price window opens before anything is bought', !!pop() && count('tts_chunk') === 0);
  ok('it shows the characters and the minutes', /1\s?240/.test(pop().querySelector('.tp-chars').textContent) && pop().querySelector('.tp-mins').textContent.includes('1,4'));
  await sleep(1000);
  ok('it shows an approximate price', /≈/.test(pop().querySelector('.tp-rub').textContent) && /2,25/.test(pop().querySelector('.tp-rub').textContent));
  ok('the window offers play, download and cancel', [...pop().querySelectorAll('.tp-actions .btn')].map((b) => b.textContent.trim()).join('|') === 'Озвучить|Скачать MP3' && !!pop().querySelector('.tp-cancel'));
  ok('the model is named', pop().textContent.includes('microsoft/mai-voice-2-flash'));
  d.dispatchEvent(new w.KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true }));
  await sleep(400);
  ok('Esc cancels: nothing was bought', !pop() && count('tts_chunk') === 0 && state() === 'idle');

  /* 2. confirm */
  await click(groups()[0].querySelector('.a-listen-main'));
  await click(pop().querySelector('.tp-actions .btn-primary'), 250);
  ok('confirming starts the reading', state() === 'playing' && count('tts_chunk') >= 1);
  ok('the button says Пауза and the card is marked', groups()[0].querySelector('.al').textContent === 'Пауза' && groups()[0].closest('.msg').classList.contains('speaking'));
  ok('the download pill is replaced by speed and stop', groups()[0].querySelector('.a-rate') && groups()[0].querySelector('.a-stop'));
  await click(groups()[0].querySelector('.a-listen-main'), 30);
  ok('player with seeking and compact mode', !d.querySelector('.voice-bar').hidden && !!d.querySelector('.vp-track input'));
  d.querySelector('.vp-mini').click();
  ok('compact mode', d.querySelector('.voice-bar').classList.contains('compact'));
  d.querySelector('.vp-mini').click();
  ok('pause', state() === 'paused' && audios[0].paused);
  await click(groups()[0].querySelector('.a-listen-main'), 30);
  ok('resume', state() === 'playing' && !audios[0].paused);
  await click(groups()[0].querySelector('.a-rate'), 20);
  ok('speed 1,25×', groups()[0].querySelector('.a-rate').textContent === '1,25×' && audios[0].playbackRate === 1.25);
  const track = d.querySelector('.vp-track input');
  const chunksBefore = count('tts_chunk');
  track.value='400';
  track.dispatchEvent(new w.Event('input'));
  track.dispatchEvent(new w.Event('change'));
  await sleep(100);
  ok('seeking reuses the loaded audio', state()==='playing' && audios.at(-1).currentTime>0 && count('tts_chunk')===chunksBefore);
  await click(groups()[0].querySelector('.a-stop'), 60);
  ok('stop returns to idle', state() === 'idle');
  const chip = groups()[0].querySelector('.a-spent');
  ok('what was paid floats up after the reading', !!chip && /−/.test(chip.textContent) && /\d/.test(chip.textContent));

  /* 3. variants of the gate */
  est = { confirm: false };
  const before = count('tts_chunk');
  await click(groups()[1].querySelector('.a-listen-main'), 250);
  ok('confirmation switched off: reads at once, no window', !pop() && state(1) === 'playing' && count('tts_chunk') > before);
  await click(groups()[1].querySelector('.a-stop'), 40);
  est = { billable_chars: 0, cost: 0, cached_chars: 1240 };
  await click(groups()[1].querySelector('.a-listen-main'), 250);
  ok('everything already on disk: free, no window', !pop() && state(1) === 'playing');
  await click(groups()[1].querySelector('.a-stop'), 40);
  est = { over_limit: true, limit: 5, today: 4.9 };
  await click(groups()[0].querySelector('.a-listen-main'));
  ok('over the daily limit: the buttons are disabled and the limit is shown', !!pop() && [...pop().querySelectorAll('.tp-actions .btn')].every((b) => b.disabled) && !pop().querySelector('.tp-limit').hidden && pop().querySelector('.tp-limit').classList.contains('over'));
  d.dispatchEvent(new w.KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true })); await sleep(350);
  est = { has_price: false, price: 0, cost: 0 };
  await click(groups()[0].querySelector('.a-listen-main'));
  ok('no price set: the window says so instead of guessing', !!pop() && /не указана/.test(pop().querySelector('.tp-notes').textContent) && pop().querySelector('.tp-rub').textContent === '—');
  d.dispatchEvent(new w.KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true })); await sleep(350);
  est = { cached_chars: 300, billable_chars: 940, cost: 1.7 };
  await click(groups()[0].querySelector('.a-listen-main'));
  ok('part already on disk is shown as free', /Уже на диске/.test(pop().querySelector('.tp-notes').textContent));
  d.dispatchEvent(new w.KeyboardEvent('keydown', { key: 'Escape', bubbles: true, cancelable: true })); await sleep(350);
  est = { cloud: false, cost: 0, billable_chars: 0 };
  await click(groups()[0].querySelector('.a-listen-main'), 1500);
  ok('system voice: no window (free); no Russian voice here ends with a message, not a hang', !pop() && state() === 'idle');

  /* 4. download */
  est = {};
  await click(groups()[0].querySelector('.a-dl'));
  ok('download asks the price too, with download as the main button', !!pop() && pop().querySelector('.tp-actions .btn-primary').textContent.trim() === 'Скачать MP3' && count('tts_download') === 0);
  await click(pop().querySelector('.tp-actions .btn-primary'), 200);
  const dlCall = calls.find((c) => c[0] === 'tts_download');
  ok('the file is saved, named after the question', !!dlCall && dlCall[2].startsWith('Витамин C'));
  ok('the price of the file is shown', !!groups()[0].querySelector('.a-spent'));

  /* 5. settings */
  d.querySelector('#gear').click(); await sleep(500);
  ok('voice settings are built', !!d.querySelector('#vc-block') && !!d.querySelector('#vc-model-slot .dd'));
  const openList = async (slot) => { d.querySelector(slot + ' .dd-btn').click(); await sleep(60); return [...d.querySelectorAll('.vc-pop .vc-opt')]; };
  let list = await openList('#vc-model-slot');
  ok('the model list is a dropdown with the catalog', list.length === catalog.models.length + 2);
  ok('the list is its own layer on the page, not inside the settings panel (so it cannot be cut off)', d.querySelector('.vc-pop').parentElement === d.body && !d.querySelector('#settings .vc-pop'));
  ok('it opens the same way every time (no random flip)', !d.querySelector('.vc-pop').classList.contains('up'));
  d.querySelector('#vc-model-slot .dd-btn').click(); await sleep(300);
  ok('a second click closes it', !d.querySelector('.vc-pop'));
  list = await openList('#vc-model-slot');
  ok('and opens it again the same way', list.length === catalog.models.length + 2 && !d.querySelector('.vc-pop').classList.contains('up'));
  d.dispatchEvent(new w.KeyboardEvent('pointerdown', { bubbles: true })); await sleep(300);
  ok('current model is selected', /MAI/.test(d.querySelector('#vc-model-slot .dd-label').textContent));
  ok('the price field shows the saved price', d.querySelector('#vc-price').value === '1812');
  list = await openList('#vc-voice-slot');
  const mai = catalog.models.find((m) => m.id === 'microsoft/mai-voice-2-flash');
  ok('the current model\'s own voices are offered, plus standard and other', list.length === 2 + mai.voices.length);
  d.querySelector('#vc-voice-slot .dd-btn').click(); await sleep(300);
  list = await openList('#vc-model-slot');
  const eleven = list.find((li) => /ElevenLabs v4/.test(li.textContent));
  eleven.click(); await sleep(350);
  ok('choosing a model closes the list and fills its catalog price', !d.querySelector('.vc-pop') && d.querySelector('#vc-price').value === '9663');
  list = await openList('#vc-voice-slot');
  ok('and offers that model\'s voices to choose from', list.length === 2 + catalog.models.find((m) => m.id === 'elevenlabs/eleven-v4').voices.length);
  const firstVoice = catalog.models.find((m) => m.id === 'elevenlabs/eleven-v4').voices[0];
  list.find((li) => li.textContent.includes(firstVoice.name)).click(); await sleep(300);
  ok('the chosen voice is shown by name on the button', d.querySelector('#vc-voice-slot .dd-label').textContent === firstVoice.name);
  d.querySelector('#vc-limit').value = '20';
  d.querySelector('#vc-confirm').checked = false;
  d.querySelector('#vc-quote').checked = false;
  d.querySelector('#vc-preview').click(); await sleep(150);
  const tc = calls.find((c) => c[0] === 'tts_test');
  ok('the sample uses what is chosen on the page', !!tc && tc[1].model_id === 'elevenlabs/eleven-v4' && tc[1].voice === firstVoice.id);
  ok('the sample reports its price', /Образец стоил/.test(d.querySelector('#vc-result').textContent));
  d.querySelector('#save-settings').click(); await sleep(150);
  const sv = calls.filter((c) => c[0] === 'save_settings').pop();
  const slot = sv && sv[1].extra_keys.find((x) => x.id === 'voice');
  ok('save sends the model, voice, price, limit and switches', !!slot && slot.model_id === 'elevenlabs/eleven-v4' && sv[1].tts_voice === firstVoice.id
    && sv[1].tts_price === '9663' && sv[1].tts_daily_limit === '20' && sv[1].tts_confirm === false && sv[1].tts_read_quote === false);
  ok('the chat service slot is still sent', sv && sv[1].extra_keys.some((x) => x.id === 'service'));
  d.querySelector('#vc-clear').click(); await sleep(100);
  ok('the saved recordings can be deleted', count('tts_clear_cache') === 1);

  /* 6. «Что нового»: the loading line must not stay above the notes */
  if (d.querySelector('#whats-new')) { d.querySelector('#wn-close').click(); await sleep(450); }   // the one shown after an update
  d.querySelector('#gear').click(); await sleep(200);
  d.querySelector('#app-ver').click(); await sleep(60);
  ok('the dialog first says it is loading', /Загрузка/.test(d.querySelector('.wn-body').textContent));
  await sleep(600);
  ok('then the notes replace that line (no «Загрузка…» left over)', !/Загрузка/.test(d.querySelector('.wn-body').textContent) && /Озвучка/.test(d.querySelector('.wn-body').textContent));
  ok('`code` in the notes is shown as code, without backticks', d.querySelectorAll('.wn-body code').length === 1 && !d.querySelector('.wn-body').textContent.includes('`'));
  d.querySelector('#wn-close').click(); await sleep(450);

  /* 7. statistics */
  d.querySelector('#btn-stats').click(); await sleep(1800);
  const body = d.querySelector('#side-body') || d.body;
  ok('statistics has a speech section', !!d.querySelector('.vs-card') && d.querySelectorAll('.vs-card').length === 3);
  ok('with the models split by cost', d.querySelectorAll('.vs-rank li').length === 2);
  ok('today against the limit is drawn', !!d.querySelector('.vs-gauge'));
  ok('a combined total with a bar', !!d.querySelector('.vs-split .vs-sbar'));
  ok('the 14-day chart is there', d.querySelectorAll('.vs-spark div').length === 14);

  /* 8. adjustable widths */
  const hs = d.querySelector('#settings > .resizer'), hside = d.querySelector('#side > .resizer'), hbar = d.querySelector('#sidebar > .resizer');
  ok('the sidebar and both drawers have a handle', !!hs && !!hside && !!hbar && d.querySelectorAll('.resizer').length === 3);
  ok('the handle is a proper separator for keyboard and screen readers', hs.getAttribute('role') === 'separator' && hs.tabIndex === 0 && !!hs.getAttribute('aria-valuenow') && !!hs.getAttribute('aria-label'));
  const ptr = (node, type, x) => node.dispatchEvent(new w.MouseEvent(type, { clientX: x, bubbles: true, cancelable: true }));
  const key = (node, k, shift) => node.dispatchEvent(new w.KeyboardEvent('keydown', { key: k, shiftKey: !!shift, bubbles: true, cancelable: true }));
  const pw = () => d.querySelector('#settings').style.getPropertyValue('--pw');
  ptr(hs, 'pointerdown', 600); ptr(hs, 'pointermove', 500);
  ok('dragging the left edge of a drawer to the left makes it wider', pw() === '520px' && d.documentElement.classList.contains('resizing') && hs.classList.contains('drag'));
  ptr(hs, 'pointerup', 500);
  ok('letting go saves the width and ends the drag', w.localStorage.getItem('nc-w-settings') === '520' && !d.documentElement.classList.contains('resizing'));
  key(hs, 'ArrowRight');
  ok('arrow keys change it in steps (Right narrows)', pw() === '496px');
  key(hs, 'ArrowLeft', true);
  ok('Shift makes the step bigger (Left widens)', pw() === '592px');
  key(hs, 'Home');
  ok('Home = narrowest, never below the minimum', pw() === '340px');
  key(hs, 'End');
  ok('End = widest, never wider than the window leaves room for', parseInt(pw(), 10) <= w.innerWidth - 80 && parseInt(pw(), 10) > 800);
  hs.dispatchEvent(new w.MouseEvent('dblclick', { bubbles: true }));
  ok('double-click goes back to the usual width and forgets the saved one', pw() === '' && w.localStorage.getItem('nc-w-settings') === '');
  ptr(hs, 'pointerdown', 600); ptr(hs, 'pointermove', 100);
  ok('a drag cannot make a drawer wider than the window allows', parseInt(pw(), 10) <= w.innerWidth - 80);
  ptr(hs, 'pointerup', 100);
  ptr(hs, 'pointerdown', 600); ptr(hs, 'pointermove', 1500); ptr(hs, 'pointerup', 1500);
  ok('nor narrower than the minimum', pw() === '340px');
  ptr(hbar, 'pointerdown', 300); ptr(hbar, 'pointermove', 400); ptr(hbar, 'pointerup', 400);
  ok('the sidebar widens when its right edge is dragged to the right', d.querySelector('#app').style.getPropertyValue('--sb-w') === '390px' && w.localStorage.getItem('nc-w-sidebar') === '390');
  ptr(hside, 'pointerdown', 700); ptr(hside, 'pointermove', 600); ptr(hside, 'pointerup', 600);
  ok('the statistics panel keeps its own width', d.querySelector('#side').style.getPropertyValue('--pw') === '620px' && w.localStorage.getItem('nc-w-side') === '620');

  console.log(results.join('\n'));
  console.log(errors.length ? 'ERRORS:\n' + errors.slice(0, 8).join('\n') : 'no script errors');
  process.exit(results.some((r) => r.startsWith('FAIL')) || errors.length ? 1 : 0);
})();
