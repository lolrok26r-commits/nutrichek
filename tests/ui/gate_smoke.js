/* Smoke test of the profile gate in a simulated window (jsdom): the login screen appears when nobody is
   signed in, the profile list fills, a short password is refused before any call, and changing a password
   from the settings panel works and closes the gate. Run: node gate_smoke.js */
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

const SETTINGS = { base_url: 'https://polza.ai/api/v1', model_id: 'x/y', model_label: 'y', theme: 'light', explain: true, memory_turns: 3, scale: 1, price_in: 0, price_out: 0,
  key_protected: false, has_key: true, key_mask: '****', tts_voice: '', tts_model: '', tts_price: 0, tts_confirm: true, tts_daily_limit: 0, tts_read_quote: true, tts_ready: false,
  extra_keys: [{ id: 'service' }, { id: 'voice' }], prompt_defaults: {}, name_files: true };

async function boot(handlers) {
  const errors = [];
  const calls = [];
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
  const table = Object.assign({ get_messages: () => [], change_password: () => true }, handlers);
  w.pywebview = { api: new Proxy({}, { get: (_, name) => async (...a) => {
    calls.push(name);
    const h = table[name];
    return { ok: true, data: h ? await h(...a) : null };
  } }) };
  try { w.eval(hyphenCode); w.eval(code); } catch (e) { errors.push('eval: ' + e.stack); }
  return { w, d: w.document, errors, calls };
}

(async () => {
  // nobody is signed in: the gate is the whole screen
  let t = await boot({ bootstrap: () => ({ version: 'x', settings: SETTINGS,
    accounts: { signed_in: false, implicit: false, email: '', profiles: [{ email: 'anna@example.com', name: 'Анна' }] } }) });
  await sleep(400);
  const d = t.d, gate = d.querySelector('#gate');
  ok('the gate is shown when nobody is signed in', gate && !gate.hidden);
  ok('the title is the login one', d.querySelector('#gate-title').textContent === 'Вход в профиль');
  ok('the known profile is in the list', d.querySelectorAll('.gate-profile').length === 1);
  ok('the app did not try to load chats', !t.calls.includes('get_messages'));
  ok('no script errors on the gate', t.errors.length === 0);

  d.querySelector('.gate-profile').click();
  await sleep(50);
  ok('picking a profile fills the e-mail', d.querySelector('#gate-email').value === 'anna@example.com');

  d.querySelector('#gate-switch').click();
  await sleep(50);
  ok('switching goes to registration', d.querySelector('#gate-title').textContent === 'Новый профиль');
  ok('the repeated password field appears', !d.querySelector('#gate-pass2-row').hidden);
  d.querySelector('#gate-pass').value = 'short';
  d.querySelector('#gate-pass2').value = 'short';
  d.querySelector('#gate-form').dispatchEvent(new t.w.Event('submit', { cancelable: true, bubbles: true }));
  await sleep(50);
  ok('a short password is refused before any call', !t.calls.includes('register') && /8/.test(d.querySelector('#gate-error').textContent));

  // changing a password while signed in: the gate opens over the app and closes on success
  let s = await boot({ bootstrap: () => ({ version: 'x', settings: SETTINGS,
    accounts: { signed_in: true, implicit: false, email: 'anna@example.com', profiles: [{ email: 'anna@example.com', name: 'Анна' }] },
    sessions: [{ id: 's1', title: 'Сессия', pinned: false }], documents: [], folders: [], features: {} }) });
  await sleep(400);
  const sd = s.d;
  ok('the app is normal when signed in', sd.querySelector('#gate').hidden);
  ok('the settings panel knows the profile', /anna@example\.com/.test(sd.querySelector('#profile-line').textContent));
  sd.querySelector('#profile-password').click();
  await sleep(80);
  ok('the password gate opens', sd.querySelector('#gate-title').textContent === 'Сменить пароль');
  sd.querySelector('#gate-old').value = 'secret123';
  sd.querySelector('#gate-pass').value = 'newsecret1';
  sd.querySelector('#gate-pass2').value = 'newsecret1';
  sd.querySelector('#gate-form').dispatchEvent(new s.w.Event('submit', { cancelable: true, bubbles: true }));
  await sleep(120);
  ok('the change went to the backend', s.calls.includes('change_password'));
  ok('the gate closed after the change', sd.querySelector('#gate').hidden);
  ok('a toast confirms it', /Пароль изменён/.test(sd.querySelector('#toast').textContent));
  ok('no script errors while signed in', s.errors.length === 0);

  console.log(results.join('\n'));
  if (results.some((r) => r.startsWith('FAIL'))) process.exitCode = 1;
})();
