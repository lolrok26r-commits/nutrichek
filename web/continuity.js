(() => {
  'use strict';
  const root = document.documentElement;
  const full = () => root.dataset.motion === 'normal' && !document.hidden;
  const panel = document.querySelector('#settings');
  const body = panel.querySelector('.panel-body');
  const nav = panel.querySelector('.flow-actions');
  const links = [...nav.querySelectorAll('[data-jump]')];
  const mark = document.createElement('i');
  mark.className = 'section-track';
  mark.setAttribute('aria-hidden','true');
  nav.append(mark);
  let frame = 0;
  function select(index) {
    const link = links[index];
    links.forEach(b => b.toggleAttribute('data-current', b === link));
    mark.style.width = link.offsetWidth + 'px';
    mark.style.transform = 'translate('+link.offsetLeft+'px,'+(link.offsetTop+link.offsetHeight+3)+'px)';
  }
  function stop() {
    cancelAnimationFrame(frame);
    frame = 0;
  }
  function sync() {
    if (frame || !panel.classList.contains('open')) return;
    const second = document.getElementById(links[1].dataset.jump);
    select(second.getBoundingClientRect().top <= body.getBoundingClientRect().top + 36 ||
      (body.scrollTop > 0 && body.scrollTop + body.clientHeight >= body.scrollHeight - 2) ? 1 : 0);
  }
  function reset() {
    stop();
    body.dispatchEvent(new Event('nc-stop-wheel'));
    select(0);
  }
  function jump(heading) {
    reset();
    select(links.findIndex(b => b.dataset.jump === heading.id));
    const from = body.scrollTop;
    const box = body.getBoundingClientRect();
    const y = (heading.getBoundingClientRect().top-box.top) * body.offsetHeight/box.height;
    const to = Math.max(0, Math.min(body.scrollHeight-body.clientHeight, from+y-8));
    const start = performance.now();
    function step(now) {
      const t = full() ? Math.min(1, Math.max(0,(now-start)/395)) : 1;
      body.scrollTop = from + (to-from)*t*t*(3-2*t);
      frame = t < 1 ? requestAnimationFrame(step) : 0;
    }
    step(start);
  }
  for (const event of ['pointerdown','wheel','keydown','touchstart'])
    panel.addEventListener(event,stop,{capture:true, passive:true});
  body.addEventListener('scroll',sync,{passive:true});
  new ResizeObserver(sync).observe(nav);
  window.addEventListener('nc-scale-end',sync);

  // The backend delivers a complete answer. Preserve its inline formatting and exact whitespace.
  function words(article) {
    if (!full()) return;
    let group = 0;
    for (const part of article.querySelectorAll('.x-text, .a-expl, .a-text')) {
      const walker = document.createTreeWalker(part,NodeFilter.SHOW_TEXT);
      const nodes = [];
      while (walker.nextNode()) nodes.push(walker.currentNode);
      for (const text of nodes) {
        if (!text.data.trim() || text.parentElement.closest('button,pre,code,svg,.nc-phrase')) continue;
        const pieces = text.data.match(/(?:\s*\S+){1,4}\s*/gu);
        if (!pieces) continue;
        const frag = document.createDocumentFragment();
        for (const piece of pieces) {
          const span = document.createElement('span');
          span.className = 'nc-phrase';
          span.style.animationDelay = Math.min(320,group++*32)+'ms';
          span.textContent = piece;
          frag.append(span);
        }
        text.replaceWith(frag);
      }
    }
  }
  // Compare matching rows across a reorder, even when a new folder tree replaces the DOM.
  const shifts = new WeakMap();
  function beforeList(list, key) {
    if (!full() || !list.children.length) return;
    const rects = () => {
      const area = list.getBoundingClientRect();
      const map = new Map();
      for (const row of list.children) {
        if (!row.dataset[key] || row.matches('.removing,.dragging')) continue;
        const box = row.getBoundingClientRect();
        if (box.bottom >= area.top && box.top <= area.bottom)
          map.set(row.dataset[key], {row,y:box.top-area.top});
      }
      return map;
    };
    const previous = rects();
    return () => {
      const zoom = parseFloat(stage.style.getPropertyValue('--s')) || 1;
      for (const [id,{row,y}] of rects()) {
        const old = previous.get(id);
        if (!old) continue;
        const anim = shifts.get(row);
        const offset = anim && anim.playState==='running' ? parseFloat(getComputedStyle(row).translate.split(' ')[1]) || 0 : 0;
        const dy = (old.y-y)/zoom + offset;
        if (Math.abs(dy-offset)<.75 || Math.abs(dy)>list.clientHeight*1.5) continue;
        anim?.cancel();
        shifts.set(row,row.animate([{translate:'0 '+dy+'px'},{translate:'0 0'}],
          {duration:290,easing:'cubic-bezier(.22,.7,.25,1)',id:'nc-feedback'}));
      }
    };
  }
  // The settings pane stays edge-aligned. Map each section from its last
  // visible box, avoiding a document-wide relayout on every zoom frame.
  let resizing = [];
  function resize(zoom, slider, commit, duration) {
    const sections = [...panel.querySelectorAll(':scope > :is(.panel-head,nav,.panel-body,.panel-foot)')];
    const background = [...document.querySelectorAll('#sidebar,.topbar,#thread-wrap,#dock')];
    const targets = [panel,...sections,...background];
    const measure = () => targets.map(el => el.getBoundingClientRect());
    const before = measure();
    const oldCenter = slider.getBoundingClientRect();
    for (const a of resizing) a.cancel();
    resizing = [];
    stage.setAttribute('data-sizing','');
    commit();
    const after = measure();
    const current = slider.getBoundingClientRect();
    const dy = oldCenter.top+oldCenter.height/2-current.top-current.height/2;
    const ratio = before[0].width/after[0].width;
    const options = {duration,easing:'cubic-bezier(.2,.65,.25,1)',id:'nc-feedback'};
    targets.forEach((el,i) => {
      const first=before[i], last=after[i];
      if (!last.height || !last.width) return;
      let sx=first.width/last.width,sy=first.height/last.height;
      let dx=(first.left-last.left)/zoom, y=(first.top-last.top)/zoom;
      if (el===panel) { sy=1; y=0; }
      if (sections.includes(el)) {
        sx=1; dx=0;
        if(el===body) {
          sy=ratio;
          y=(dy+(current.top+current.height/2-last.top)*(1-sy))/zoom;
        }
      }
      const a=el.animate([{transform:'translate('+dx+'px,'+y+'px) scale('+sx+','+(sy||1)+')'},
        {transform:'none'}],options);
      resizing.push(a);
    });
    const batch=resizing;
    Promise.allSettled(batch.map(a=>a.finished)).then(()=>{
      if(batch!==resizing)return;
      resizing=[];
      stage.removeAttribute('data-sizing');
      sync();
    });
  }
  window.ncMotion = {jump,stop,reset,words,beforeList,resize};

  // Animate only newly inserted content, never the existing history or editable text.
  const textBlocks = '.msg,.s-title,.kb-fname,.kb-fn,.v-chunk,.hit,.mark,.b-row,.a-note,.empty-note,.hint,.lbl,.result,.viewer-title,.lib-name,.dd-label,.update-text,.undo-text,.tip-text,.flow-link,.wn-body,.xk-head,.palette-item,.a-spent,.batch-item,h1,h2,h3,h4,p,li,summary';
  const ignore = 'svg,button,textarea,input,script,style,[contenteditable=true],.fresh-answer,.nc-phrase,.nc-seal,.nc-daylight,.resizer,.range-wrap';
  const entries = new WeakMap();
  function reveal(el) {
    if (!el?.animate || el.closest(ignore) || !el.isConnected || entries.has(el)) return;
    const anim = el.animate([{opacity:0,translate:'0 4px'},{}],
      {duration:230,easing:'cubic-bezier(.2,.65,.3,1)'});
    anim.id = 'nc-feedback';
    entries.set(el,anim);
    anim.finished.catch(()=>{}).finally(()=>entries.delete(el));
  }
  const stage = document.querySelector('#stage');
  new MutationObserver(records => {
    if (!full() || stage.hasAttribute('data-zooming')) return;
    const fresh = new Set();
    for (const r of records) {
      if (r.type === 'attributes') {
        if (!r.target.hidden) fresh.add(r.target);
        continue;
      }
      for (const n of r.addedNodes) {
        if (n.nodeType === 3 && n.data.trim() && r.target.matches(textBlocks)) fresh.add(r.target);
        if (n.nodeType !== 1 || n.matches(ignore)) continue;
        if (n.matches(textBlocks)) fresh.add(n);
        else if (n.childElementCount) {
          for (const el of n.querySelectorAll(textBlocks)) {
            fresh.add(el);
            if (fresh.size >= 48) break;
          }
        }
        if (fresh.size >= 48) break;
      }
      if (fresh.size >= 48) break;
    }
    for (const el of fresh) {
      if (!el.parentElement?.closest(textBlocks) || !fresh.has(el.parentElement.closest(textBlocks))) reveal(el);
    }
  }).observe(stage,{subtree:true,childList:true,attributes:true,attributeFilter:['hidden']});
})();
