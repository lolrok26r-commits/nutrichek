(() => {
  'use strict';
  const root = document.documentElement;
  const selector = [
    'button','a','summary','[data-act]','[role=menuitemcheckbox]','[role=menuitemradio]','input[type=reset]','[role=button]','[role=menuitem]','[role=tab]','[role=option]',
    '[role=switch]','[role=checkbox]','[role=radio]','[role=combobox]','input[type=range]',
    'input[type=submit]','input[type=button]','select','label:has(input[type=checkbox],input[type=radio])',
    '.kb-file','.kb-empty','.kb-fhead','.session','.opt','.dd-item','.vc-opt','.lib-item',
    '.switch-row','.dl-only','.kb-link','.claim-chip','.quick-draft','.search-clear','.app-ver','.balance-chip','.dz','.pal-row','.trash-item','.flow-link'
  ].join(',');
  const owner = el => el?.closest?.(selector);
  const allow = el => root.dataset.motion === 'normal' && el &&
    !el.matches(':disabled,[aria-disabled=true],.busy,:has(input:disabled)');
  const running = new Map();
  const svgNS = 'http://www.w3.org/2000/svg';

  function decorate() {
    for (const id of ['kb-new','kb-disk']) {
      const icon = document.querySelector('#'+id+' svg');
      if (!icon) continue;
      icon.classList.remove('ic-plus');
      icon.classList.add('ic-folder');
      icon.innerHTML = '<path d="M3 17V6Q3 4 5 4H10L12 7H19Q21 7 21 9V17"/>' +
        (id === 'kb-disk' ? '<path class="nc-paper" opacity="0" d="M8 13V6H16V13M10 9H14"/>' : '') +
        '<path class="nc-flap" d="M2 11H22L20 20H4Z"/>' +
        (id === 'kb-new' ? '<path class="nc-add" d="M12 13v5M9.5 15.5h5"/>' : '');
    }
    for (const id of ['save-settings','test-conn']) {
      const button = document.getElementById(id);
      if (!button || button.querySelector('svg')) continue;
      const icon = document.createElementNS(svgNS,'svg');
      for (const [key,value] of Object.entries({viewBox:'0 0 24 24',fill:'none',stroke:'currentColor',
        'stroke-width':1.7,'stroke-linecap':'round','aria-hidden':true,class:'nc-form-icon'})) icon.setAttribute(key,value);
      icon.innerHTML = id === 'save-settings' ? '<path pathLength="1" d="M4 13l5 5L20 6"/>' :
        '<path d="M9 8H7a4 4 0 0 0 0 8h2"/><path d="M15 8h2a4 4 0 0 1 0 8h-2"/><path d="M8 12h8"/>';
      button.prepend(icon);
    }
  }
  decorate();
  // Each control owns one reversible timeline per moving detail. Held frames remain
  // filled without advancing the clock. Leaving reverses from the sampled position.
  function gesture(el) {
    const jobs = [];
    function play(node,frames,duration=320,delay=0) {
      if (!node) return;
      jobs.push(node.animate(frames,{duration,delay,fill:'both',
        easing:'cubic-bezier(.36,.06,.24,1)',id:'nc-feedback'}));
    }
    function motion(node,frames,duration,delay) {
      play(node,frames.map(transform=>({transform,composite:'add'})),duration,delay);
    }
    const icons = Array.from(el.querySelectorAll('svg')).filter(svg => owner(svg)===el);
    const icon = icons.find(s=>s.getClientRects().length && getComputedStyle(s).opacity!=='0');
    const parts = (sel,frames,duration=290,lag=45) =>
      icon.querySelectorAll(sel).forEach((part,i)=>motion(part,frames,duration,i*lag));
    const draw = path => play(path,{strokeDasharray:['1 0','0 1','1 0'],strokeDashoffset:[0,-1,-1],
      strokeWidth:[getComputedStyle(path).strokeWidth,'1.6px','2.3px']},370);
    // Add a light layer without replacing the button's existing shadow or fill.
    // The inside edge stays visible in clipped toolbars and scrolling containers.
    const light = (opacity,spread) => {
      const tint = 'color-mix(in srgb,var(--nc-light) '+opacity+'%,transparent)';
      return {boxShadow:'inset 0 0 '+spread+'px '+tint+', inset 0 0 0 1px '+tint+
        ', 0 0 '+(spread+3)+'px '+tint, composite:'add'};
    };
    play(el,[light(0,0),light(23,13)],325);
    if (el.matches('#theme-toggle,#think-toggle')) {
      // Their SVG motion runs independently in botanical.js.
    } else if (icon) {
      const kind = Array.from(icon.classList).find(s=>s.startsWith('ic-'))?.slice(3);
      if (el.id==='save-settings') draw(icon.firstElementChild);
      else if (el.id==='test-conn') {
        motion(icon.children[0],['none','translateX(-1px)','translateX(2px)']);
        motion(icon.children[1],['none','translateX(1px)','translateX(-2px)']);
        play(icon.children[2],{opacity:[1,.15,1]});
      } else if (icon.matches('.eye,.ic-eye,.ic-eyeOff')) {
        motion(icon,['none','scaleY(.12)','scaleY(.88) translateY(-1.5px)'],350);
      } else switch (kind) {
        case 'folder':
          if (icon.querySelector('.nc-flap')) {
            parts('.nc-flap',['none','scaleY(.64) skewX(-11deg)'],310);
            parts('.nc-add',['none','translateY(1px) rotate(90deg)'],330);
            play(icon.querySelector('.nc-paper'),{opacity:[0,1,1],translate:['0 -6px','0 -4px','0 0']},390);
          } else motion(icon,['none','rotate(-9deg) translateY(-2px)']);
          break;
        case 'search': motion(icon,['none','translate(-2px,-1px)','translate(2px,-2px) rotate(10deg)'],400);break;
        case 'star': {
          const path=icon.querySelector('path');
          const length=path.getTotalLength();
          play(path,{strokeDasharray:[length+' 0','0 '+length,length+' 0'],strokeDashoffset:[0,-length,-length]},390);
          // Keep the underlying bookmarked state live while the pointer stays over it.
          motion(icon,['none','rotate(-12deg) translateY(-1px)']);
          break;
        }
        case 'wave':case 'chart':
          icon.querySelectorAll('.ch-1,.ch-2,.ch-3,[class^=wv-]').forEach((bar,i)=>{
            const height = i%2 ? .72 : 1.24;
            motion(bar,['none','scaleY(.28)','scaleY('+height+')'],310,i*42);
          });
          break;
        case 'dots':icon.querySelectorAll('circle').forEach((dot,i)=>
          motion(dot,['none','translateY(-3.5px)',i===1?'translateY(-3px)':'translateY(1px)'],285,i*58));break;
        case 'globe':parts('.gl-m',['none','scaleX(.1)','scaleX(1.42)'],395);break;
        case 'download':parts('.dl-arrow',['none','translateY(-1px)','translateY(2.4px)'],320);break;
        case 'upload':parts('.up-arrow',['none','translateY(2px)','translateY(-2px)'],320);break;
        case 'pencil':case 'edit':motion(icon,['none','translate(-2px,1px)','translate(1px,-1px)','translate(2px,1px) rotate(-8deg)']);break;
        case 'check':draw(icon.firstElementChild);break;
        case 'speaker':icon.querySelectorAll('.sp-w1,.sp-w2').forEach((p,i)=>
          play(p,{opacity:[1,.1,1],translate:['0','0',1+i+'px']},310,i*70));break;
        case 'tag':motion(icon,['none','rotate(-19deg)','rotate(-11deg) translateY(-1px)'],360);break;
        case 'gear':case 'plus':case 'x':case 'copy':case 'trash':case 'send':
        case 'pin':case 'swap':case 'chevron':case 'list':
          // These also have reversible state transitions in fx.css.
          motion(icon,['none','translateY(-1.3px)'],240);break;
        default:motion(icon,['none','translateY(-1.7px) rotate(-6deg)'],295);
      }
    } else if (getComputedStyle(el).backgroundImage === 'none') {
      el.classList.add('nc-brush');
      play(el,{backgroundSize:['0% 1.5px,0% 100%','84% 1.5px,110% 100%']},275);
    }
    el.classList.add('nc-held');
    return {jobs,icon,inside:true};
  }

  let pointer, keyboard;
  function clear(el) {
    const state=running.get(el);
    if (!state) return;
    running.delete(el);
    state.jobs.forEach(a=>a.cancel());
    el.classList.remove('nc-brush','nc-held');
  }
  function reconcile(el) {
    if (!el) return;
    const inside=(el===pointer || el===keyboard) && allow(el) && el.isConnected;
    const state=running.get(el);
    if (!state) {
      if (inside) running.set(el,gesture(el));
      return;
    }
    if (state.inside===inside) return;
    if (!inside && state.jobs.every(a=>!a.currentTime)) { clear(el); return; }
    state.inside=inside;
    for (const a of state.jobs) {
      a.updatePlaybackRate(inside ? 1 : -1.65);
      a.play();
    }
    if (!inside) Promise.allSettled(state.jobs.map(a=>a.finished)).then(()=>{
      if (!state.inside && running.get(el)===state) clear(el);
    });
  }
  function activate(keyboardEvent,next) {
    const old=keyboardEvent ? keyboard : pointer;
    if (old===next) return;
    if (keyboardEvent) keyboard=next;
    else pointer=next;
    reconcile(old);
    reconcile(next);
  }
  document.addEventListener('pointerover',e=>{
    if (e.pointerType!=='touch') activate(false,owner(e.target));
  },true);
  document.addEventListener('pointerout',e=>{
    if (e.pointerType!=='touch') activate(false,owner(e.relatedTarget));
  },true);
  document.addEventListener('focusin',e=>activate(true,e.target.matches(':focus-visible')?owner(e.target):null),true);
  document.addEventListener('focusout',()=>activate(true,null),true);
  function release() {activate(false,null);activate(true,null);}
  window.addEventListener('blur',release);
  document.addEventListener('pointercancel',()=>activate(false,null),true);
  document.addEventListener('visibilitychange',()=>{if(document.hidden) release();});
  new MutationObserver(()=>{
    for (const el of running.keys()) clear(el);
    reconcile(pointer);reconcile(keyboard);
  }).observe(root,{attributes:true,attributeFilter:['data-motion']});
  // Dynamic menus, replaced action icons and removed controls need not emit leave.
  new MutationObserver(()=>{
    if (pointer && !pointer.isConnected) pointer=null;
    if (keyboard && !keyboard.isConnected) keyboard=null;
    for (const [el,state] of running) {
      if (!el.isConnected || el.closest('[hidden],[inert],[aria-hidden=true]')) {
        if (el===pointer) pointer=null;
        if (el===keyboard) keyboard=null;
        clear(el);
      } else if (state.icon && !el.contains(state.icon)) {
        clear(el); reconcile(el);
      } else if (!allow(el)) reconcile(el);
    }
  }).observe(document.body,{subtree:true,childList:true,attributes:true,
    attributeFilter:['hidden','inert','aria-hidden','disabled','aria-disabled']});
  document.addEventListener('pointerdown',e=>{
    const el=owner(e.target);
    if (!allow(el) || e.button!==0) return;
    if (keyboard && e.pointerType==='mouse') activate(true,null);
    el.animate({filter:['brightness(1)','brightness(.89)','brightness(1)']},
      {duration:180,easing:'ease-out',id:'nc-feedback'});
  },true);
})();
