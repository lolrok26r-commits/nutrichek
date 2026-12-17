const fs = require('fs'), path = require('path'), assert = require('node:assert/strict');
const { JSDOM } = require('jsdom');
const root = path.resolve(__dirname, '../..');
const read = file => fs.readFileSync(path.join(root, fs.existsSync(path.join(root,'app.js')) ? '' : 'web', file),'utf8');
const w = new JSDOM(read('index.html'), {url:'https://example.invalid/',runScripts:'outside-only',pretendToBeVisual:true}).window;
const d = w.document, $ = s => d.querySelector(s), wait = ms => new Promise(resolve => setTimeout(resolve,ms));
const media = { matches:false, listeners:[],addEventListener(_,fn){this.listeners.push(fn)} };
w.matchMedia = () => media;
w.Element.prototype.scrollTo = w.Element.prototype.scrollIntoView = () => {};
const effects = [];
w.Element.prototype.animate = function(frames, options) {
  const entry = {node:this,frames,options,cancel(){this.cancelled=true},finished:Promise.resolve()};
  effects.push(entry);
  return entry;
};
w.Element.prototype.getAnimations = () => [];
d.getAnimations = () => effects;
w.HTMLCanvasElement.prototype.getContext = () => null;
const answer = {id:2,role:'assistant',kind:'check',verdict:'yes',explanation:'Да.',quote:'Цитата',source_location:'Стр. 5',document_id:11};
const documents = [{id:11,name:'test.pdf',folder_id:1}];
const settings = {theme:'light',scale:1,has_key:true,model_id:'test',model_label:'test',extra_keys:[],prompt_defaults:{}};
const handlers = {
  bootstrap:()=>({version:'1.4.0',settings,sessions:[{id:'s1',title:'Тест',count:1}],
    documents,folders:[{id:1,name:'Курс',visible:true,documents}],features:{}}),
  get_messages:()=>[{id:1,role:'user',text:'Вопрос'},answer],
  set_mark:(_,bookmarked)=>({bookmarked})
};
w.pywebview={api:new Proxy({}, {get:(_,key)=>async (...args)=>({ok:true,data:await handlers[key]?.(...args)})})};
const feedback = () => effects.filter(e=>e.id==='nc-feedback');
async function run(){
  for (const file of ['motion.js','hyphen.js','app.js','fx.js']) {
    // Expose private renderers only inside the isolated test window.
    w.eval(read(file).replace(/\n  init\(\);\s*\}\)\(\);\s*$/, '\n  window.testUI={answerEl,explainEl,folderReceived}; init(); })();'));
  }
  for(let i=0;i<100 && !$('.cite .result-leaf');i++) await wait(20);
  assert($('.cite .result-leaf'));
  assert.equal(feedback().length,0,'history');
  const copy = $('.answer-copy'), original = copy.innerHTML;
  let resolveCopy;
  w.navigator.clipboard={writeText:()=>new Promise(resolve=>{resolveCopy=resolve})};
  copy.click();
  assert(!copy.classList.contains('done'));
  resolveCopy(); await wait(0);
  assert.equal(copy.textContent,'Скопировано');
  assert(copy.classList.contains('done'));
  assert.notEqual(copy.querySelector('path')?.getAttribute('d'), new w.DOMParser().parseFromString(original,'text/html').querySelector('path')?.getAttribute('d'));
  w.navigator.clipboard.writeText=async()=>{throw Error('denied')};
  d.execCommand=()=>false;
  copy.click(); await wait(0);
  assert.equal(copy.textContent,'Не удалось');
  assert(!copy.classList.contains('done'));
  const star=$('.answer-star');
  for(const on of [true,false]){
    star.click(); await wait(0);
    assert.equal(star.getAttribute('aria-pressed'),String(on));
  }
  async function render(extra={},fresh=true){
    const node=w.testUI.answerEl({...answer,...extra},0,null,fresh);
    $('#thread').append(node); await wait(10);
    return node.querySelector('.result-leaf');
  }
  assert(await render());
  assert.deepEqual(feedback().map(e=>e.options.duration),[500,500]);
  w.dispatchEvent(new w.Event('scroll'));
  await render({},false);
  for(const extra of [{verified:false},{source_location:null},{quote:''},{verdict:'no'}]) assert(!await render(extra));
  assert.equal(feedback().length,2);
  for(const status of ['clarify','answer']){
    const node=w.testUI.explainEl({kind:'explain',text:'Текст',status,cited:true,citations:[answer]},0,true);
    $('#thread').append(node); await wait(10);
    assert.equal(!!node.querySelector('.result-leaf'),status==='answer');
  }
  assert.equal(feedback().length,4);
  w.testUI.folderReceived(1);
  assert($('.kb-ficon .result-leaf'));
  const choose = mode => $('#motion-options input[value="'+mode+'"]').click();
  choose('calm');
  assert(feedback().every(e=>e.cancelled));
  await render();
  assert.equal(feedback().at(-1).options.duration,120);
  const count=feedback().length;
  media.matches=true; media.listeners.forEach(fn=>fn(media));
  assert.equal(d.documentElement.dataset.motion,'off');
  assert(await render());
  media.matches=false; media.listeners.forEach(fn=>fn(media));
  assert.equal(d.documentElement.dataset.motion,'calm');
  choose('off'); await render();
  assert.equal(feedback().length,count);
  await wait(1850);
  assert.equal(copy.innerHTML,original);
  console.log('PASS effects');
}
run().then(()=>process.exit(0),e=>{ console.error(e); process.exit(1); });
