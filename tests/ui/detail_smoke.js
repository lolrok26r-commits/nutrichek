/* Offline interaction checks. Run with node tests/ui/detail_smoke.js. */
const {JSDOM, VirtualConsole} = require('jsdom');
const fs = require('fs'), path = require('path');
const read = file => fs.readFileSync(path.join(__dirname,'../../web',file),'utf8');
const errors = [];
const consoleUI = new VirtualConsole().on('jsdomError', e => errors.push(e.stack));
const w = new JSDOM(read('index.html'), {url:'http://localhost/',runScripts:'outside-only',
  pretendToBeVisual:true,virtualConsole:consoleUI}).window;
const d = w.document, $ = s => d.querySelector(s);
const sleep = ms => new Promise(resolve => setTimeout(resolve,ms));
const check = (name, value) => {
  if (!value) throw new Error(name);
  console.log('PASS', name);
};
async function until(fn) {
  const end = Date.now()+4000;
  while (!fn() && Date.now()<end) await sleep(30);
  if (!fn()) throw new Error('Timeout: '+fn);
}
const media = { matches:false, listeners:[],addEventListener(_,fn){this.listeners.push(fn)} };
w.matchMedia = () => media;
w.Element.prototype.scrollTo = w.Element.prototype.scrollIntoView = () => {};
w.Element.prototype.animate = () => ({cancel(){},finished:Promise.resolve()});
w.Element.prototype.getAnimations = () => [];
w.HTMLCanvasElement.prototype.getContext = () => null;
const docs = [{id:11,name:'Конспект.pdf',folder_id:1}];
const settings = {theme:'light',scale:1,has_key:true,model_id:'test',model_label:'test',extra_keys:[],prompt_defaults:{}};
let ask, cancel, release;
const timeline=Array.from({length:180},(_,i)=>({date:new Date(2026,0,i+1,12).toISOString().slice(0,10),count:i>=150?2:1}));
const handlers = {
  get_stats:n=>({checks:210,sessions:2,timeline:timeline.slice(-n),review:[],places:[]}),
  usage_stats:()=>Object.fromEntries(timeline.map(d=>[d.date,{total:5,rub:0.25,inn:5,out:0,unsplit:0}])),
  list_bookmarks:()=>[
    {session_title:'Урок',question:'Первый',note:'Мёд',answer:{kind:'check',verdict:'yes'}},
    {session_title:'Урок',question:'Второй',answer:{kind:'explain',text:'Источник кальция'}}
  ],
  document_view:()=>({name:docs[0].name,start:0,end:2,total:2,
    chunks:[{i:0,label:'С. 1',text:'Начало.'},{i:1,label:'С. 2',text:'Цитата в тексте.'}],
    highlight:{chunk:1,ranges:[[0,6]]}}),
  bootstrap:()=>({version:'1.4.0',settings,sessions:[{id:'s1',title:'Тест',count:1}],
    documents:docs,folders:[{id:1,name:'Курс',visible:true,documents:docs}],features:{}}),
  get_messages:()=>[{id:1,role:'user',text:'Вопрос'},{id:2,role:'assistant',kind:'check',verdict:'yes',
    explanation:'Да.',quote:'Цитата',source_location:'Стр. 5',document:docs[0].name,document_id:11}],
  ask:(...args)=>{ ask=args; return new Promise(resolve=>{ release=resolve; }); },
  cancel_question:(...args)=>{ cancel=args; return {cancelled:true}; }
};
w.pywebview={api:new Proxy({}, {get:(_,key)=>async (...args)=>({ok:true,data:await handlers[key]?.(...args)})})};
for (const file of ['motion.js','hyphen.js','app.js','fx.js']) w.eval(read(file));
(async()=>{
  await until(()=>$('.cite') && $('#compose-info') && $('.kb-file'));
  const motion = () => d.documentElement.dataset.motion;
  const choose = mode => $('#motion-options input[value="'+mode+'"]').click();
  choose('calm');
  check('motion choice persists',motion()==='calm' && w.localStorage.getItem('nc-motion')==='calm');
  for(const on of [true,false]){
    media.matches=on; media.listeners.forEach(fn=>fn(media));
    check('system motion override '+on,motion()===(on?'off':'calm') && $('#motion-options input').disabled===on);
  }
  choose('off');
  await sleep(30);
  const cite=$('.cite');
  // jsdom cannot move a physical pointer, emulate its CSS hover state.
  let hover=true;
  const matches=cite.matches.bind(cite);
  cite.matches=s=>s.includes(':hover') ? hover : matches(s);
  cite.dispatchEvent(new w.Event('pointerenter'));
  check('citation highlights source and folder',$('.kb-file.proof-source[data-doc="11"]') && $('.kb-folder.proof-parent'));
  hover=false;
  cite.dispatchEvent(new w.Event('pointerleave'));
  check('leaving citation clears highlight',!$('.proof-source,.proof-parent'));
  const q=$('#q'), info=$('#compose-info');
  function type(value){q.value=value;q.dispatchEvent(new w.Event('input',{bubbles:true}));}
  type('Черновик');
  $('.quick-answers .quick-draft').click();
  check('quick action appends without submitting',q.value.startsWith('Черновик\nОбъясни') && !ask);
  type('');
  $('#btn-marks').click();
  await until(()=>$('#side-body .search-field input'));
  const search=$('#side-body .search-field input');
  search.value='мед';
  search.dispatchEvent(new w.Event('input',{bubbles:true}));
  check('bookmark filter includes notes and normalizes ё',d.querySelectorAll('.mark-item:not([hidden])').length===1 && !$('.mark-item').hidden);
  $('#side-body .search-clear').click();
  check('clearing filter restores bookmarks',!search.value && d.querySelectorAll('.mark-item:not([hidden])').length===2);
  $('#side-close').click();
  $('.cite-open').click();
  await until(()=>$('#viewer.open .v-chunk.target mark'));
  const target=$('.v-chunk.target mark');
  let jumped=false;
  target.scrollIntoView=()=>{jumped=true;};
  await sleep(180);
  jumped=false;
  $('#reading-nav button').click();
  check('return to quote scrolls to the highlight',jumped);
  const range=d.createRange();
  range.selectNodeContents(target);
  w.getSelection().removeAllRanges();
  w.getSelection().addRange(range);
  d.dispatchEvent(new w.Event('selectionchange'));
  check('selection opens reading actions',!$('.reading-actions').hidden);
  $('.reading-actions button:nth-child(2)').click();
  check('selection moved into draft without submitting',q.value==='Цитата' && !ask && !$('.reading-resume').hidden);
  $('.reading-resume button').click();
  check('return to document keeps draft',$('#viewer.open') && q.value==='Цитата');
  $('#viewer-close').click();
  type('а'.repeat(300));
  check('character counter appears',!info.hidden && info.lastElementChild.textContent==='300 / 2000');
  type('Первое утверждение.\nВторое утверждение.');
  check('list suggested',!info.hidden && !info.firstElementChild.hidden);
  info.firstElementChild.click();
  check('list keeps both lines',$('#batch-text').value===q.value && !$('#batch-collapse').classList.contains('collapsed'));
  $('#batch-close').click();
  await sleep(150);
  choose('normal'); await sleep(30);
  const question='Как витамин D связан с кальцием?';
  type(question);
  check('short question hides counter',info.hidden && $('#composer').classList.contains('has-text'));
  $('#ask').click();
  await until(()=>ask && $('.proof-step'));
  check('request has a unique identifier',ask[0]==='s1' && ask[1]===question && typeof ask[2].request_id==='string' && ask[2].request_id.length);
  check('waiting for scan',$('.proof-step').textContent==='Ищу в материалах' && !q.value);
  w.NutriChek.onEvent({event:'scan',session_id:'s1',seen:[11],hit:[11],weak:[]});
  await until(()=>$('.proof-count')?.textContent.includes('файлов: 1'));
  check('scan reports hits and next step',$('.proof-count').textContent.includes('совпадениями: 1') && $('.proof-step').textContent==='Готовлю ответ');
  await sleep(720);
  const x=$('.beam circle').getAttribute('transform'), gaze=$('.gaze').getAttribute('transform');
  await sleep(250);
  check('reader follows the ray',x!==$('.beam circle').getAttribute('transform') && gaze!==$('.gaze').getAttribute('transform'));
  check('file button uses actual hit name',$('.proof-files button').textContent===docs[0].name);
  $('.waiting .a-tool').click();
  await until(()=>cancel && !$('.waiting') && q.value===question);
  check('cancel targets the same request',cancel[0]===ask[0] && cancel[1]===ask[2].request_id);
  check('draft restored',!$('#composer-collapse').classList.contains('collapsed') && q.value===question);
  type('Новый черновик');
  release({status:'cancelled'});
  await sleep(550);
  check('late completion preserves new draft',q.value==='Новый черновик' && !$('.waiting') && d.querySelectorAll('.msg.a').length===1);
  $('#btn-stats').click();
  await until(()=>$('.market-toggle'));
  check('chart initially collapsed',$('#market').hidden);
  $('.market-toggle').click();
  const total=()=>$('.market-total strong').textContent;
  check('30 days and change',total()==='60' && $('.market-total span').textContent.includes('+100%'));
  $('.periods button:last-child').click();
  check('90 days',total()==='120');
  $('.metrics button:nth-child(2)').click();
  check('token totals',total()==='450');
  $('.periods button:first-child').click();
  $('.metrics button:last-child').click();
  check('cost totals',total().includes('1,75'));
  $('.mode-chart button:last-child').click();
  const plot=$('.market-plot');
  check('cumulative end',plot.getAttribute('aria-valuetext').includes('1,75'));
  plot.dispatchEvent(new w.KeyboardEvent('keydown',{key:'Home'}));
  check('crosshair start',plot.getAttribute('aria-valuetext').includes('0,25') && plot.classList.contains('inspect'));
  $('.market-toggle').click();
  check('collapse restores sidebar',$('#market').hidden && !$('#side').classList.contains('chart-wide'));
  check('no script errors',!errors.length);
  process.exit(0);
})().catch(e=>{ console.error('FAIL',e,errors); process.exit(1); });
