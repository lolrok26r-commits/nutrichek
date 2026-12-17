const fs = require('node:fs'), path = require('node:path');
const assert = require('node:assert/strict');
const { JSDOM } = require('jsdom');
const root = path.resolve(__dirname, '../..');
const web = fs.existsSync(path.join(root,'app.js')) ? root : path.join(root,'web');
const read = name => fs.readFileSync(path.join(web,name),'utf8');
const w = new JSDOM(read('index.html'), {runScripts:'outside-only', pretendToBeVisual:true}).window;
try {
  const js = read('app.js');
  const $ = s => w.document.querySelector(s);
  w.innerWidth = 1400;
  // Exercise the production controls without booting the native bridge.
  w.eval(`
    const $ = (s,p=document) => p.querySelector(s);
    const el = (tag,className) => Object.assign(document.createElement(tag),{className});
    const store = new Map(), V = {};
    let viewRequest = 0;
    ${js.slice(js.indexOf('  const zoomK ='), js.indexOf('  }', js.indexOf('  function initResizers() {'))+3)}
    ${js.slice(js.indexOf('  function expandViewer('),js.indexOf('  }',js.indexOf('  function closeViewer()'))+3)}
    ${js.split('\n').filter(l=>/^    \$\('#viewer-(expand|close)'\).addEventListener/.test(l)).join('\n')}
    initResizers();
  `);
  const key = (h,key) => h.dispatchEvent(new w.KeyboardEvent('keydown',{key}));
  for (const [id,min,max] of [['sidebar',210,560],['settings',340,980],['side',360,1100]]) {
    const h = $('#'+id+' .resizer');
    const now = () => Number(h.getAttribute('aria-valuenow'));
    key(h,'Home'); assert.equal(now(),min);
    key(h,id==='sidebar'?'ArrowRight':'ArrowLeft'); assert.equal(now(),min+24);
    key(h,'End'); assert.equal(now(),max);
    key(h,'Enter'); assert.notEqual(now(),max);
  }
  const h = $('#sidebar .resizer');
  const pointer = (type,clientX) => h.dispatchEvent(new w.MouseEvent(type,{clientX,cancelable:true}));
  key(h,'Home');
  pointer('pointerdown',210); assert.equal(w.document.activeElement,h);
  pointer('pointermove',500); pointer('pointerup',500);
  const width = () => $('#app').style.getPropertyValue('--sb-w');
  assert.equal(width(),'500px');
  for (const [size,expected] of [[870,'250px'],[1400,'500px']]) {
    w.innerWidth=size; w.dispatchEvent(new w.Event('resize')); assert.equal(width(),expected);
  }
  pointer('dblclick',500); assert.equal(width(),'');
  $('#viewer-expand').click(); assert.ok($('#viewer.expanded'));
  $('#viewer-close').click(); assert.equal($('#viewer.expanded'),null);
  console.log('PASS layout controls');
} finally { w.close(); }
