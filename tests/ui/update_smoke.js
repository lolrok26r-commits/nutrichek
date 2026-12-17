/* Smoke test of how an update appears: the comet arrival, the «Что нового» dialog and the
   reduced-motion path, in a simulated window (jsdom) with a fake Python bridge. Run: npm install && node update_smoke.js */
const { JSDOM, VirtualConsole } = require('jsdom');
const fs = require('fs');
const path = require('path');
const webDir = path.join(__dirname, '..', '..', 'web') + path.sep;
const html0 = fs.readFileSync(webDir + 'index.html', 'utf8').replace(/^\uFEFF/, '').replace(/<link[^>]+fonts\.(googleapis|gstatic)[^>]*>/g, '');
const code = fs.readFileSync(webDir + 'app.js', 'utf8').replace(/^\uFEFF/, '');
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const results = [];
const ok = (name, cond) => results.push((cond ? 'PASS ' : 'FAIL ') + name);

const SETTINGS = { base_url: 'https://polza.ai/api/v1', model_id: 'x/y', model_label: 'y', theme: 'light', explain: true, memory_turns: 3, scale: 1, price_in: 0, price_out: 0,
  key_protected: false, has_key: true, key_mask: '****', tts_voice: '', tts_model: '', tts_price: 0, tts_confirm: true, tts_daily_limit: 0, tts_read_quote: true, tts_ready: false,
  extra_keys: [{ id: 'service' }, { id: 'voice' }], prompt_defaults: {}, name_files: true };
const UPDATE = { available: true, latest: '1.3.70', current: '1.3.68', install_url: 'https://example.com/NutriChek.exe', notes: 'Новое: быстрее и красивее.' };

/* mode: { reduced, classic, withAnimate } */
async function boot(mode) {
  const errors = [], animations = [];
  const vcon = new VirtualConsole();
  vcon.on('jsdomError', (e) => errors.push(String(e.detail || e.message || e)));
  const dom = new JSDOM(html0, { url: 'http://localhost/', runScripts: 'outside-only', pretendToBeVisual: true, virtualConsole: vcon });
  const w = dom.window;
  w.matchMedia = (q) => ({ matches: !!(mode.reduced && /reduce/.test(q)), addEventListener() {}, removeEventListener() {} });
  w.HTMLElement.prototype.scrollTo = function () {}; w.Element.prototype.scrollTo = function () {}; w.Element.prototype.scrollIntoView = function () {};
  if (mode.classic) w.localStorage.setItem('nc-upd-anim', 'classic');
  if (mode.withAnimate !== false) {
    w.Element.prototype.animate = function (frames, opts) { animations.push({ el: this, frames, opts }); const a = { onfinish: null, cancel() {}, finished: Promise.resolve() }; return a; };
  }
  const calls = [];
  const handlers = {
    bootstrap: () => ({ version: '1.3.68', settings: SETTINGS, sessions: [{ id: 's1', title: 'Тест', pinned: false }], documents: [], folders: [], features: {} }),
    get_messages: () => [],
    check_update: () => UPDATE,
    whats_new: () => ({ version: '1.3.68', notes: 'Первое.\n- пункт один\n- пункт два\n- пункт три' }),
    changelog: () => ({ version: '1.3.68', notes: 'Заметки.' }),
  };
  w.pywebview = { api: new Proxy({}, { get: (_, name) => async (...a) => { calls.push(name); const h = handlers[name]; return { ok: true, data: h ? await h(...a) : null }; } }) };
  try { w.eval(code); } catch (e) { errors.push('eval: ' + e.stack); }
  return { w, d: w.document, errors, animations, calls };
}

async function awaitUpdate(t) {
  const end = Date.now()+5000;
  while (!t.d.querySelector('#update-cta') && Date.now()<end) await sleep(30);
}
(async () => {
  /* 1. normal motion: the comet */
  let t = await boot({});
  await awaitUpdate(t); await sleep(160);                                                   // the app asks for updates after one second
  let cta = t.d.querySelector('#update-cta');
  ok('an update found at start puts the button in the top bar', !!cta && cta.parentElement.classList.contains('topbar-right'));
  ok('while the comet flies the button is hidden and takes no room', cta.classList.contains('pre'));
  ok('a layer with the comet and its tail is on the page', !!t.d.querySelector('.upd-fx .upd-orb') && t.d.querySelectorAll('.upd-orb.ghost').length === 9);
  ok('the comet follows a smooth arc (many steps, ends at the button)', (() => { const a = t.animations.find((x) => x.el.classList.contains('upd-orb') && !x.el.classList.contains('ghost')); return a && a.frames.length > 30 && a.opts.duration > 700; })());
  await sleep(1050);
  ok('the hit: two rings and a burst of sparks', t.d.querySelectorAll('.upd-ring').length === 2 && t.d.querySelectorAll('.upd-spark').length >= 18);
  const own = t.animations.filter((x) => x.el === cta);
  const layout = own.find((x) => x.frames.some((f) => f.maxWidth !== undefined));
  const spring = own.find((x) => /cubic-bezier\(\.34,1\.56/.test(String(x.opts.easing)));
  ok('the button is shown', !cta.classList.contains('pre'));
  ok('the room it takes grows from nothing (width, padding, margin, border) so neighbours glide aside', !!layout && ['paddingLeft', 'paddingRight', 'marginLeft', 'marginRight', 'maxWidth'].every((k) => layout.frames[0][k] === '0px'));
  ok('and that growth has no overshoot, so nothing is pushed back and forth', !!layout && /cubic-bezier\(\.22,1,\.36,1\)/.test(layout.opts.easing));
  ok('the spring (scale, blur) is only a look: it touches no layout property', !!spring && spring.frames.every((f) => !('maxWidth' in f) && !('paddingLeft' in f) && !('marginLeft' in f)));
  ok('its label and a sheen animate in', t.animations.some((x) => x.el.parentElement === cta && x.opts.delay === 300) && !!cta.querySelector('.upd-shine'));
  await sleep(1700);
  ok('afterwards the effect layer is gone and the button is clean', !t.d.querySelector('.upd-fx') && !cta.querySelector('.upd-shine') && !cta.classList.contains('pre') && !cta.style.maxWidth);
  ok('no script errors', t.errors.length === 0);

  /* 2. what's new after an update */
  await sleep(300);
  const wn = t.d.querySelector('#whats-new');
  ok('the «Что нового» dialog opened after the restart', !!wn);
  ok('its items appear one after another (staggered)', [...wn.querySelectorAll('.wn-body > *')].every((n, i) => n.style.getPropertyValue('--i') === String(i)) && wn.querySelectorAll('.wn-body > *').length >= 2);
  await sleep(400);
  ok('and the version number gets its own small burst (14 sparks on top of the comet\'s 20)', t.animations.filter((x) => x.el.classList.contains('upd-spark')).length >= 34);
  ok('no script errors in the dialog', t.errors.length === 0);
  t.w.close();

  /* 4. reduce motion: nothing flies, the button just fades in */
  t = await boot({ reduced: true });
  await awaitUpdate(t); await sleep(150);
  cta = t.d.querySelector('#update-cta');
  ok('reduce motion: the button is there at once, not hidden', !!cta && !cta.classList.contains('pre'));
  ok('reduce motion: no comet, no sparks', !t.d.querySelector('.upd-fx') && t.d.querySelectorAll('.upd-spark').length === 0);
  ok('reduce motion: nothing is animated by script', t.animations.length === 0);
  await sleep(400);
  ok('reduce motion: the dialog opens without sparks', !!t.d.querySelector('#whats-new') && t.d.querySelectorAll('.upd-spark').length === 0);
  t.w.close();

  /* 5. no animation support at all: the button must still appear */
  t = await boot({ withAnimate: false });
  await awaitUpdate(t); await sleep(150);
  cta = t.d.querySelector('#update-cta');
  ok('without the animation API the button still appears', !!cta && !cta.classList.contains('pre') && t.errors.length === 0);
  t.w.close();

  /* 6. the old stage-light version can still be chosen */
  t = await boot({ classic: true });
  await awaitUpdate(t); await sleep(180);
  ok('classic mode: the stage lights come on, not the comet', !!t.d.querySelector('.spots') && !t.d.querySelector('.upd-orb'));
  t.w.close();

  console.log(results.join('\n'));
  console.log(results.some((r) => r.startsWith('FAIL')) ? 'FAILED' : 'all passed');
  process.exit(results.some((r) => r.startsWith('FAIL')) ? 1 : 0);
})();
