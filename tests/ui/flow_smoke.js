/* Offline flow checks with synthetic data. */
const {JSDOM, VirtualConsole} = require('jsdom');
const fs = require('fs'), path = require('path');
const root = fs.existsSync(path.resolve(__dirname,'../../app.js')) ? '../..' : '../../web';
const read = file => fs.readFileSync(path.resolve(__dirname,root,file),'utf8');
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
  w.requestAnimationFrame = fn => w.setTimeout(()=>fn(w.performance.now()),16);
  w.cancelAnimationFrame = id => w.clearTimeout(id);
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
  for (const file of ['motion.js','hyphen.js','app.js']) {
    w.eval(read(file)
      .replace('function updateGreeting(', 'window.flowTest={S,refreshEmptyText,importFeedback,recordImport,answerEl}; function updateGreeting('));
  }
  await sleep(1200);
  const {S,refreshEmptyText,importFeedback,recordImport} = w.flowTest;
  const actions = () => $('.empty-state .flow-actions').textContent;
  S.folders = [{id:1,name:'Test',visible:true,documents:[]}];
  refreshEmptyText();
  check('empty folder',actions().includes('Добавить файл') && actions().includes('Спросить без файлов'));
  S.folders[0].visible=false;
  S.folders[0].documents=documents;
  refreshEmptyText();
  check('hidden folder',actions().includes('Включить папку'));
  S.settings.has_key=false;
  S.folders[0].visible=true;
  refreshEmptyText();
  check('model help',actions().includes('Подключить модель') && actions().includes('Где взять ключ?'));
  const report={added:0,failed:[],duplicates:[],warnings:[]};
  recordImport({ok:true,data:{folders,documents,duplicate:true}},'test.txt',report);
  importFeedback(report);
  check('duplicate',!report.added && $('#doc-banner-text').textContent.includes('Файл уже есть'));
  recordImport({ok:true,data:{folders,documents,document:{warnings:['page 2']}}},'new.pdf',report);
  recordImport({ok:false,error:'<img>'.repeat(500)},'bad.pdf',report);
  importFeedback(report);
  check('short summary',report.added===1 && $('#doc-banner-text').textContent.length<60);
  const pre=$('#import-info pre');
  check('details',pre.textContent.includes('page 2') && pre.textContent.includes('test.txt') && !pre.querySelector('img'));
  const answer=w.flowTest.answerEl({id:42,document_id:11,verdict:'yes',quote:'sample'},0);
  check('one quote link',[...answer.querySelectorAll('button')].filter(b=>b.textContent.includes('В документе')).length===1);
  check('trash warning',$('.s-confirm').textContent.includes('закрытии'));
  check('appearance',$('[data-jump="appearance-heading"]') && $('#appearance-heading'));
  check('no runtime errors',!errors.length);

  w.close();
}
exercise(true).catch(error=>{console.error(error);process.exitCode=1;});
