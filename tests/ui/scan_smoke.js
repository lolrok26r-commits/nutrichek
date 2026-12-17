/* Offline source marks and transient folder feedback. Run with node scan_smoke.js. */
const {JSDOM, VirtualConsole} = require('jsdom');
const fs = require('fs'), path = require('path');
const read = file => fs.readFileSync(path.join(__dirname,'../../web',file),'utf8');
const sleep = ms => new Promise(resolve=>setTimeout(resolve,ms));
async function exercise(reduced) {
  const errors = [];
  const virtualConsole = new VirtualConsole().on('jsdomError', e => errors.push(e.stack));
  const w = new JSDOM(read('index.html'),{url:'http://localhost/',runScripts:'outside-only',
    pretendToBeVisual:true,virtualConsole}).window;
  const d = w.document, $ = s=>d.querySelector(s);
  function check(name, value) {
    if (!value) throw new Error(name+' '+errors.join('\n'));
    console.log('PASS',reduced?'reduced':'normal',name);
  }
  w.matchMedia = q=>({matches:reduced && q.includes('reduced-motion'),addEventListener(){}});
  w.Element.prototype.scrollTo = w.Element.prototype.scrollIntoView = ()=>{};
  w.Element.prototype.animate = ()=>({cancel(){},finished:Promise.resolve()});
  w.Element.prototype.getAnimations = ()=>[];
  const documents = [11,12,13,14].map(id=>({id,name:id+'.pdf',folder_id:id===14?2:1}));
  const folders = [1,2].map(id=>({id,name:'Folder '+id,visible:true,documents:documents.filter(doc=>doc.folder_id===id)}));
  const settings = {theme:'light',scale:1,has_key:true,model_id:'test',model_label:'test',extra_keys:[],prompt_defaults:{}};
  const handlers = {
    bootstrap:()=>({version:'1.4.0',settings,sessions:[{id:'s1',title:'Тест'}],documents,folders,features:{}}),
    get_messages:()=>[]
  };
  w.pywebview={api:new Proxy({}, {get:(_,key)=>async()=>({ok:true,data:handlers[key]?.()})})};
  for (const file of ['motion.js','hyphen.js','app.js']) w.eval(read(file));
  await sleep(1200);
  check('four files ready without an active question',d.querySelectorAll('.kb-file').length===4 && !$('.waiting'));
  const folder = id => $('.kb-folder[data-fid="'+id+'"]');
  const head = id => folder(id).querySelector('.kb-fhead');
  for(const id of [1,2]) if(folder(id).classList.contains('open')) head(id).click();
  const marked = (id,kind) => {
    const row = $('.kb-file[data-doc="'+id+'"]');
    return row.dataset.mark===kind && (kind ? row.querySelector('.kb-mk .mk-'+kind+'[aria-label]') : !row.querySelector('.kb-mk .mk'));
  };
  const flash = id=>folder(id).classList.contains('scan-found');
  const scan = (seen,hit,weak=[],session_id='s1')=>w.NutriChek.onEvent({event:'scan',session_id,seen,hit,weak});
  let canvases = 0;
  const create = d.createElement.bind(d);
  d.createElement = (tag,...args)=>{if(tag==='canvas') canvases++; return create(tag,...args);};
  scan([11,12,13,14],[12],[13,14]);
  check('immediate no-match mark',marked(11,'none'));
  check('immediate hit mark',marked(12,'hit'));
  check('immediate weak mark',marked(13,'weak'));
  check('folded folder shows strongest mark',head(1).dataset.mark==='hit' && head(1).querySelector('.mk-hit'));
  check('weak folder summary',head(2).dataset.mark==='weak');
  check('hit feedback follows motion preference',flash(1)===!reduced);
  check('weak folder stays quiet',!flash(2));
  check('no scan overlay',!$('.scan-run'));
  scan([11],[11],[],'other');
  check('inactive session cannot replace marks',marked(11,'none') && marked(12,'hit'));
  await sleep(150);
  scan([13,14],[14]);
  check('repeat clears obsolete marks',marked(11,'') && marked(12,''));
  check('repeat replaces marks',marked(13,'none') && marked(14,'hit'));
  check('repeat updates folder summaries',head(1).dataset.mark==='none' && head(2).dataset.mark==='hit');
  check('repeat moves feedback to new match',!flash(1) && flash(2)===!reduced);
  await sleep(1300);
  check('transient feedback cleaned up',!$('.scan-found,.scan-run'));
  check('marks survive cleanup',marked(14,'hit') && head(2).dataset.mark==='hit');
  check('no canvas created by either scan',canvases===0 && !$('#kb-list canvas'));
  check('no script errors',!errors.length);
}
(async()=>{ await exercise(false); await exercise(true); process.exit(0); })()
  .catch(e=>{ console.error('FAIL',e); process.exit(1); });
