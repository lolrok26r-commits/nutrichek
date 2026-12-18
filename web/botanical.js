/* NutriChek botanical details. All geometry is in the local SVG coordinate system. */
(() => {
  'use strict';
  const root = document.documentElement;
  const theme = document.getElementById('theme-toggle');
  const think = document.getElementById('think-toggle');
  const thread = document.getElementById('thread');
  const full = () => !document.hidden && root.dataset.motion === 'normal';
  const mix = (a,b,t) => a + (b-a)*t;
  const clamp = x => Math.max(0, Math.min(1,x));
  const ease = t => t*t*(3-2*t);
  const draw = (count,fn) => Array.from({length:count},(_,i) => fn(i)).join('');

  // Keep the focusable button and its existing aria-pressed state intact.
  think.innerHTML = '<svg class="nc-spokes" aria-hidden="true" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round">' +
    draw(9,i => '<line x1="12" x2="12" y1="3.5" y2="7.6" transform="rotate('+40*i+' 12 12)"/>') + '</svg>';
  const spokes = [...think.querySelectorAll('line')];
  let waveFrame = 0, last = 0, phase = 0, amplitude = 0;
  function wave(now) {
    waveFrame = 0;
    const active = full() && think.matches(':is(:hover,:focus-visible):enabled');
    const dt = Math.min(48, now-last);
    last = now;
    amplitude = full() ? clamp(amplitude + dt/(active ? 145 : -235)) : 0;
    phase += dt/780 * Math.PI*2 * (active ? 1 : amplitude);
    spokes.forEach((line,i) => {
      const crest = Math.pow((1+Math.cos(phase-i*Math.PI*2/9))/2,4) * ease(amplitude);
      line.setAttribute('y1', 3.5-2.25*crest);
      line.setAttribute('y2', 7.6-1.08*crest);
    });
    if (active || amplitude) waveFrame = requestAnimationFrame(wave);
    else phase = 0;
  }
  function wake() {
    if (!waveFrame && full()) {
      last = performance.now();
      waveFrame = requestAnimationFrame(wave);
    }
  }
  think.addEventListener('pointerenter', wake);
  think.addEventListener('focus', wake);

  // The cutout follows a curved route into a flowing disk. Reverse from the
  // current phase, including when keyboard input interrupts a pointer action.
  const icon = theme.querySelector('svg');
  icon.classList.add('nc-liquid');
  icon.innerHTML = '<defs><mask id="tt-mask" maskUnits="userSpaceOnUse" x="0" y="0" width="24" height="24">' +
    '<rect width="24" height="24" fill="white"/><circle fill="black" r="7.1"/></mask></defs>' +
    '<g fill="currentColor" stroke="none"><path mask="url(#tt-mask)"/></g>' +
    '<g stroke="currentColor" stroke-linecap="round" stroke-width="1.6">'+
    draw(8,i=>'<line x1="12" x2="12" transform="rotate('+i*45+' 12 12)"/>')+'</g>';
  const disk = icon.querySelector('path');
  const bite = icon.querySelector('circle');
  const rays = [...icon.querySelectorAll('line')];
  // A small rolling tilt while hovered, with a damped return from any phase.
  const [core,halo] = icon.querySelectorAll('g');
  let hoverFrame=0, angle=0, strength=0, previous=0;
  function rock(now) {
    const hover = full() && theme.matches(':is(:hover,:focus-visible):enabled');
    const dt = Math.min(50,now-previous);
    previous = now;
    strength = full() ? clamp(strength + dt/(hover?250:-320)) : 0;
    angle += dt*.0047;
    const force = ease(strength);
    halo.style.transform = 'rotate('+force*(16+14*Math.sin(angle))+'deg)';
    core.style.transform = 'rotate('+force*(-11+9*Math.sin(angle))+'deg) translateY('+force*(-.45+.49*Math.cos(angle))+'px)';
    hoverFrame = hover || strength ? requestAnimationFrame(rock) : 0;
    if (!hoverFrame) angle=0;
  }
  function wakeTheme() {
    if (!hoverFrame && full()) {
      previous=performance.now();
      hoverFrame=requestAnimationFrame(rock);
    }
  }
  theme.addEventListener('pointerenter',wakeTheme);
  theme.addEventListener('focus',wakeTheme);
  const target = () => Number(root.dataset.theme === 'dark');
  let progress = target(), liquidFrame = 0, stamp = 0;
  function paint() {
    const p = progress, t = ease(p);
    const radius = mix(5,8.35,ease(clamp(p*1.55)));
    const ripple = Math.sin(Math.PI*p)**2;
    disk.setAttribute('d',draw(72,i=>{
      const a = i*Math.PI/36;
      const r = radius+ripple*(.73*Math.sin(3*a-8*p)+.37*Math.sin(5*a+11*p));
      return (i?'L':'M')+(12+r*Math.cos(a)).toFixed(2)+' '+(12+r*Math.sin(a)).toFixed(2);
    })+'Z');
    bite.setAttribute('cx',mix(30,16.2,t)-ripple*1.8);
    bite.setAttribute('cy',mix(12,8.4,t)+ripple*Math.sin(8*p)*1.6);
    rays.forEach((ray,i)=>{
      const f = ease(clamp((p-.025*i)*3.1));
      ray.setAttribute('y1',2+6*f);
      ray.setAttribute('y2',4.5+4*f);
      ray.setAttribute('opacity',1-f);
    });
  }
  function liquid(now) {
    liquidFrame = 0;
    const delta = Math.min(50, Math.max(0, now-stamp))/540;
    stamp = now;
    progress = full() ? clamp(progress + (target()?delta:-delta)) : target();
    paint();
    if (progress!==target()) liquidFrame = requestAnimationFrame(liquid);
  }
  paint();

  // Fourteen uneven sprays. Keep the centre clear for all daily illustrations.
  const buds = [];
  let twig = '<path stroke-width="1.45" opacity=".66" d="M62 99Q42 92 31 79T22 49Q24 36 18 24L20 13M85 95Q93 84 98 68C103 53 99 45 110 33L114 19"/>';
  // Base, tip, bend, and the relative vigour of this sprig.
  const sprays = [
    [41,88,13,91,-4,.79],[29,76,6,65,-3,1.08],[22,63,34,48,3,.68],
    [22,49,6,41,-2,.67],[22,36,35,22,3,1.04],[18,24,7,9,-3,.72],[20,13,32,5,-2,.76],
    [92,84,114,90,4,.78],[98,68,90,54,-3,.79],[99,64,122,56,4,1.03],
    [103,45,91,26,-4,.93],[109,34,124,27,-2,.63],[113,23,101,12,2,.81],[114,19,119,6,-2,.57]
  ];
  sprays.forEach(([x,y,u,v,b,g],i)=>{
    const a = Math.atan2(u-x,y-v);
    const cx=(x+u)/2+b*Math.cos(a), cy=(y+v)/2+b*Math.sin(a);
    twig += '<path stroke-width=".92" opacity=".66" d="M'+x+' '+y+'Q'+cx+' '+cy+' '+u+' '+v+'"/>';
    const side = i%2 ? 1 : -1;
    const sizes = i%3===0 ? [.49,1.25,.84,.38,1.06] : i%3===1 ? [1.32,.39,.66,1.04,.74] : [.58,.91,1.36,.41,.76];
    [.18,.29,.62,.75,1].forEach((t,j)=>{
      const s=1-t, px=s*s*x+2*s*t*cx+t*t*u, py=s*s*y+2*s*t*cy+t*t*v;
      let spread = [63,-43,48,-68,0][j]*side+8*Math.sin(i+j);
      // Turn the basal leaves away from the stem where branches fork tightly.
      if ((i===1 || i===5) && j===0) spread=-34;
      if (i===2 && j===0) spread=13;
      if (i===4 && j===0) spread=-24;
      const length=g*sizes[j];
      buds.push([px,py,a*180/Math.PI+spread,length,length*(.8+.3*Math.cos(i*j)),j%2?1:-1]);
    });
  });
  const settingsPanel = document.getElementById('settings');
  const scrim = document.getElementById('scrim');
  const covered = () => settingsPanel?.classList.contains('open') || scrim?.classList.contains('on');
  let bough, leaves = [], pointer = null, pending = 0;
  const states = new MutationObserver(refresh);
  function mount() {
    if (bough?.isConnected) return;
    const next = thread.querySelector(':scope > .empty-state .nc-seal .nc-bough');
    if (bough === next) return;
    states.disconnect();
    bough = next;
    leaves = [];
    if (!bough) return;
    const seal = bough.parentNode;
    states.observe(seal,{attributes:true,attributeFilter:['data-light']});
    if (!bough.querySelector('.nc-sprout')) {
      bough.querySelectorAll(':scope > path,:scope > circle').forEach(n=>n.remove());
      bough.insertAdjacentHTML('afterbegin',twig + draw(buds.length,i=>{
        const [x,y,a,length,width,curve] = buds[i];
        return '<g transform="translate('+x+' '+y+') rotate('+a+') scale('+width*curve+' '+length+')" opacity="'+(.69+.19*Math.cos(i*1.72))+'">' +
          '<g class="nc-sprout"><path stroke-width="1" d="M0 0Q0 -2 -.4 -4"/>' +
          '<path class="nc-blade" fill="currentColor" stroke="none" d="M-.3 -2C-5 -7 -.8 -11 1 -15C1 -12 6 -6 -.3 -2Z"/>' +
          '<path stroke="var(--bg)" opacity=".75" stroke-width=".66" d="M-.3 -2.3Q-.9 -6 .55 -10.8"/></g></g>';
      }));
      const page = seal.querySelector('.gi-sheets,.gi-scan');
      if (page?.classList.contains('gi-scan')) {
        const fold = page.querySelector('path:nth-child(2)');
        fold?.setAttribute('d','M44 12v8h8');
        page.insertAdjacentHTML('beforeend','<path opacity=".36" d="M31 32h14M31 40h14M31 48h9"/>');
      }
      if (page) page.insertAdjacentHTML('beforeend','<path class="nc-ink" pathLength="1" d="'+
        (page.classList.contains('gi-scan')?'M31 32h14M31 40h14M31 48h9':'M21 31h15M21 35h9')+'"/>');
    }
    leaves = [...bough.querySelectorAll('.nc-sprout')];
    refresh();
  }
  function refresh() {
    if (bough && !pending && !covered()) pending = requestAnimationFrame(grow);
  }
  function grow() {
    pending = 0;
    if (!bough || covered()) return;
    const seal = bough.parentNode;
    const matrix = full() && pointer && bough.getScreenCTM();
    const local = matrix && pointer.matrixTransform(matrix.inverse());
    seal.classList.toggle('nc-reading', !!local && Math.hypot(local.x-62,local.y-50)<27);
    // One screen transform read per frame. Far away, favour the facing side.
    // Nearby, blend in individual bud distance for a travelling wave of growth.
    const dx = local ? local.x-62 : 0, dy = local ? local.y-53 : 0;
    const distance = Math.sqrt(dx*dx+dy*dy+144);
    const proximity = 1/(1+distance/390);
    leaves.forEach((leaf,i)=>{
      const [x,y] = buds[i];
      const facing = clamp(.5 + ((x-62)*dx+(y-53)*dy)/(96*distance));
      const d = local ? Math.hypot(x-local.x,y-local.y) : Infinity;
      const scale = local ? .49 + .32*proximity*facing*facing + .22/(1+(d/33)**2) : .49;
      const value = scale.toFixed(2);
      if (leaf.style.getPropertyValue('--growth')===value) return;
      leaf.style.setProperty('--growth',value);
      leaf.classList.toggle('nc-open',scale>.68);
    });
  }
  function reset() { pointer = null; refresh(); }
  window.addEventListener('pointermove',e=>{
    if (!bough || covered() || !full() || e.pointerType==='touch') return;
    pointer = new DOMPoint(e.clientX,e.clientY);
    refresh();
  },{passive:true});
  document.documentElement.addEventListener('pointerleave',reset);
  window.addEventListener('blur',reset);
  window.addEventListener('resize',refresh);
  if (window.ResizeObserver) new ResizeObserver(refresh).observe(thread);
  new MutationObserver(mount).observe(thread,{childList:true,subtree:true});
  mount();

  function settings() {
    if (!full()) {
      cancelAnimationFrame(waveFrame);
      cancelAnimationFrame(hoverFrame);
      rock(performance.now());
      cancelAnimationFrame(liquidFrame);
      liquidFrame = 0;
      wave(performance.now());
      progress = target();
      paint();
      reset();
    } else {
      if (progress!==target() && !liquidFrame) {
        stamp = performance.now();
        liquidFrame = requestAnimationFrame(liquid);
      }
      if (think.matches(':hover,:focus-visible')) wake();
      if (theme.matches(':hover,:focus-visible')) wakeTheme();
    }
  }
  new MutationObserver(settings).observe(root,{attributes:true,attributeFilter:['data-theme','data-motion']});
  document.addEventListener('visibilitychange',settings);
})();
