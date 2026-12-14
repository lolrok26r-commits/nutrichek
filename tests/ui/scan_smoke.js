/* Smoke test of the «eye reads the files» scene, in a simulated window (jsdom) with a fake Python bridge and a fake canvas:
   the files are thumbed through as sheets inside the folder (no names, no types), the eye is to the right of the folder,
   the laser is drawn as light (soft gradients, no ellipses or circles) and runs along the papers, marks land on the real
   files, everything is cleaned up, and with «reduce motion» there is no show at all. Run: npm install && node scan_smoke.js */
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

const DOCS = [{ id: 11, name: 'Конспект Сера.pdf' }, { id: 12, name: 'Физика 8 класс.pdf' }, { id: 13, name: 'Заметки.txt' }];
const SETTINGS = { base_url: 'https://polza.ai/api/v1', model_id: 'x/y', model_label: 'y', theme: 'light', explain: true, memory_turns: 3, scale: 1, price_in: 0, price_out: 0,
  key_protected: false, has_key: true, key_mask: '****', tts_voice: '', tts_model: '', tts_price: 0, tts_confirm: true, tts_daily_limit: 0, tts_read_quote: true, tts_ready: false,
  extra_keys: [{ id: 'service' }, { id: 'voice' }], prompt_defaults: {}, name_files: true };

async function boot(reduced) {
  const errors = [], animations = [], canvasCalls = [];
  const vcon = new VirtualConsole();
  vcon.on('jsdomError', (e) => errors.push(String(e.detail || e.message || e)));
  const dom = new JSDOM(html0, { url: 'http://localhost/', runScripts: 'outside-only', pretendToBeVisual: true, virtualConsole: vcon });
  const w = dom.window;
  w.matchMedia = (q) => ({ matches: !!(reduced && /reduce/.test(q)), addEventListener() {}, removeEventListener() {} });
  /* Track animation frames so the test can stop them before closing the simulated window: jsdom does not
     cancel a pending requestAnimationFrame on close(), and it then fires on a dead window. */
  const rafPending = new Set();
  const origRaf = w.requestAnimationFrame.bind(w), origCancel = w.cancelAnimationFrame.bind(w);
  w.requestAnimationFrame = (cb) => { let id; id = origRaf((ts) => { rafPending.delete(id); cb(ts); }); rafPending.add(id); return id; };
  w.cancelAnimationFrame = (id) => { rafPending.delete(id); origCancel(id); };
  const stop = () => { rafPending.forEach((id) => origCancel(id)); rafPending.clear(); };
  w.HTMLElement.prototype.scrollTo = function () {}; w.Element.prototype.scrollTo = function () {}; w.Element.prototype.scrollIntoView = function () {};
  w.Element.prototype.animate = function (frames, opts) { animations.push({ el: this, frames, opts }); return { onfinish: null, cancel() {}, finished: Promise.resolve() }; };
  w.Element.prototype.getAnimations = function () { return []; };
  const ctx = new Proxy({}, { get: (_, k) => (k === 'canvas' ? null : (...a) => { canvasCalls.push([String(k), ...a]); return /^create.*Gradient$/.test(String(k)) ? { addColorStop() {} } : undefined; }), set: (_, k, v) => { canvasCalls.push(['set:' + String(k), v]); return true; } });
  w.HTMLCanvasElement.prototype.getContext = () => ctx;
  const handlers = {
    bootstrap: () => ({ version: '1.3.68', settings: SETTINGS, sessions: [{ id: 's1', title: 'Тест', pinned: false }], documents: DOCS,
      folders: [{ id: 1, name: 'Нутрициология', visible: true, documents: DOCS }], features: {} }),
    get_messages: () => [],
  };
  w.pywebview = { api: new Proxy({}, { get: (_, name) => async (...a) => { const h = handlers[name]; return { ok: true, data: h ? await h(...a) : null }; } }) };
  try { w.eval(hyphenCode); w.eval(code); } catch (e) { errors.push('eval: ' + e.stack); }
  return { w, d: w.document, errors, animations, canvasCalls, stop };
}
const rect = (l, t, wd, h) => ({ left: l, top: t, width: wd, height: h, right: l + wd, bottom: t + h, x: l, y: t });

(async () => {
  let t = await boot(false);
  await sleep(1300);
  const d = t.d;
  const icon = d.querySelector('.kb-folder .kb-ficon'), eyeBtn = d.querySelector('.kb-folder .kb-eye');
  ok('the folder with its three files is in the list', !!icon && d.querySelectorAll('.kb-file').length === 3);
  icon.getBoundingClientRect = () => rect(40, 300, 24, 24);
  eyeBtn.getBoundingClientRect = () => rect(250, 296, 28, 28);
  d.querySelector('#kb-list').getBoundingClientRect = () => rect(0, 200, 300, 500);
  d.querySelector('.kb-folder .kb-fhead').getBoundingClientRect = () => rect(0, 296, 300, 32);

  t.w.NutriChek.onEvent({ event: 'scan', session_id: 's1', seen: [11, 12, 13], hit: [12], weak: [13] });
  await sleep(250);
  const run = d.querySelector('.scan-run');
  ok('the scene starts', !!run && d.querySelector('.kb-folder').classList.contains('peeking') && eyeBtn.classList.contains('away'));
  ok('there are no flying file cards with names and types any more', !d.querySelector('.peek-card') && !/pdf|txt|Конспект|Физика/i.test(run.textContent));
  const sheets = [...run.querySelectorAll('.sheet-stack .sheet')];
  ok('the files are a stack of sheets in the folder (at least three)', sheets.length >= 3);
  const stack = run.querySelector('.sheet-stack');
  ok('the sheets come out of the folder: the stack is cut off at the folder\'s mouth and sits on the icon', parseFloat(stack.style.left) < 52 && parseFloat(stack.style.left) + parseFloat(stack.style.width) > 52 && parseFloat(stack.style.top) + parseFloat(stack.style.height) <= 300 + 24 * 0.46 + 3);

  // the eye: to the right of the folder and a little above it, not straight above
  const fly = t.animations.find((a) => a.el.classList.contains('fly-eye') && a.frames.length === 4);
  const last = fly.frames[3].transform.match(/translate\(([-\d.]+)px,([-\d.]+)px\)/);
  const ex = parseFloat(last[1]), ey = parseFloat(last[2]), fx = 52;
  ok('the eye settles to the right of the folder (not above it)', ex - fx >= 60 && ex - fx <= 100);
  ok('and a little above it, looking down', ey < 300 && ey > 220);

  await sleep(2600);                                                  // the eye is in place, the lens is out, the laser is on
  ok('the laser is a canvas (light), not a drawing of shapes', !!run.querySelector('canvas.laser') && !run.querySelector('svg.sb'));
  await sleep(1200);
  const calls = t.canvasCalls;
  const ends = calls.filter((c) => c[0] === 'quadraticCurveTo').map((c) => ({ x: c[3], y: c[4] }));
  ok('it is drawn every frame', ends.length > 20);
  const xs = ends.map((p) => p.x);
  const flips = (() => { let n = 0, dir = 0, last = xs[0]; xs.forEach((x) => { const dx = x - last; if (Math.abs(dx) > 0.05) { const d2 = Math.sign(dx); if (dir && d2 !== dir) n++; dir = d2; last = x; } }); return n; })();
  ok('and the point where it lands runs along the paper: it keeps going left and right, not only from sheet to sheet', Math.max(...xs) - Math.min(...xs) >= 8 && flips >= 4);
  ok('it is not made of ovals or circles', !calls.some((c) => c[0] === 'ellipse' || c[0] === 'arc'));
  ok('its landing point and sparks are soft gradients that fade to nothing', calls.some((c) => c[0] === 'createRadialGradient') && calls.some((c) => c[0] === 'createLinearGradient'));
  ok('the picture is faded, not cleared, so the point leaves a trail', calls.some((c) => c[0] === 'fillRect') && calls.some((c) => c[0] === 'set:globalCompositeOperation' && c[1] === 'destination-out'));
  const widths = calls.filter((c) => c[0] === 'set:lineWidth').map((c) => c[1]);
  ok('the bright core of the beam is thin', widths.some((v) => v <= 1.5));

  // the sheets are thumbed through, one after another
  const risen = t.animations.filter((a) => a.el.classList.contains('sheet') && a.frames.length === 3 && a.frames[2].transform !== a.frames[0].transform).map((a) => sheets.indexOf(a.el));
  ok('sheets rise one after another (0, 1, 2 ...) and sink back', risen.length >= 3 && risen[0] === 0 && risen[1] === 1 && risen[2] === 2 && t.animations.some((a) => a.el.classList.contains('sheet') && a.frames.length === 2));
  const yUp = (a) => parseFloat(a.frames[2].transform.match(/translate\([-\d.]+px,([-\d.]+)px\)/)[1]), yRest = (a) => parseFloat(a.frames[0].transform.match(/translate\([-\d.]+px,([-\d.]+)px\)/)[1]);
  const first = t.animations.find((a) => a.el === sheets[0] && a.frames.length === 3);
  ok('a sheet rises by moving up out of the folder', yUp(first) < yRest(first));
  ok('the pupil follows the laser', run.querySelector('.fly-eye').style.getPropertyValue('--lx') !== '');

  await sleep(5200);
  ok('the marks land on the real files in the list', d.querySelector('.kb-file[data-doc="12"]').dataset.mark === 'hit' && d.querySelector('.kb-file[data-doc="13"]').dataset.mark === 'weak');
  ok('when it is over, everything is cleaned up', !d.querySelector('.scan-run') && !d.querySelector('canvas.laser') && !eyeBtn.classList.contains('away') && !d.querySelector('.kb-folder').classList.contains('peeking'));
  ok('no script errors', t.errors.length === 0);
  t.stop();                     // jsdom does not cancel animation frames on close(); leave the window to process.exit

  // a second scan started at once replaces the first (one scene at a time)
  t = await boot(false);
  await sleep(1300);
  t.w.NutriChek.onEvent({ event: 'scan', session_id: 's1', seen: [11], hit: [11] });
  await sleep(300);
  t.w.NutriChek.onEvent({ event: 'scan', session_id: 's1', seen: [12], hit: [12] });
  await sleep(300);
  ok('a new scan replaces a running one (only one scene, no leftovers)', t.d.querySelectorAll('.scan-run').length === 1 && t.d.querySelectorAll('canvas.laser').length <= 1);
  t.stop();                     // jsdom does not cancel animation frames on close(); leave the window to process.exit

  // reduce motion: no show, the marks just appear
  t = await boot(true);
  await sleep(1300);
  t.w.NutriChek.onEvent({ event: 'scan', session_id: 's1', seen: [11, 12, 13], hit: [12], weak: [13] });
  await sleep(300);
  ok('reduce motion: no scene at all', !t.d.querySelector('.scan-run') && t.animations.length === 0);
  ok('reduce motion: the marks are shown at once', t.d.querySelector('.kb-file[data-doc="12"]').dataset.mark === 'hit');
  t.stop();                     // jsdom does not cancel animation frames on close(); leave the window to process.exit

  console.log(results.join('\n'));
  console.log(results.some((r) => r.startsWith('FAIL')) ? 'FAILED' : 'all passed');
  process.exit(results.some((r) => r.startsWith('FAIL')) ? 1 : 0);
})();
