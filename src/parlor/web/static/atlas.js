import { createFace } from './face-renderer.js';

const byId=id=>document.getElementById(id);
const clamp=(n,min,max)=>Math.min(max,Math.max(min,n));
const reduced=matchMedia('(prefers-reduced-motion: reduce)');
const icons={
  split:'M12 3v18M9 6H4v12h5m6-12h5v12h-5',
  compare:'M14 12a6 6 0 1 1-12 0 6 6 0 0 1 12 0M22 12a6 6 0 1 1-12 0 6 6 0 0 1 12 0',
  cube:'M12 2 3 7v10l9 5 9-5V7z M3 7l9 5 9-5 M12 12v10 M7.5 4.5l9 5',
  pulse:'M2 12h5l3-8 4 16 3-8h5',
  leaf:'M5 18C-1 6 12 6 21 3c0 14-6 20-16 15Zm-2 3L15 10',
  shield:'M12 2c3 2 6 3 9 3 0 9-1 13-9 17-8-4-9-8-9-17 3 0 6-1 9-3Zm-4 10 3 3 5-6',
  down:'m6 9 6 6 6-6',
  camera:'M4 5h10q2 0 2 2v10q0 2-2 2H4q-2 0-2-2V7q0-2 2-2Zm12 5 6-4v12l-6-4',
  move:'M3 12h18M12 3v18M6 9l-3 3 3 3M18 9l3 3-3 3M9 6l3-3 3 3M9 18l3 3 3-3',
  orbit:'M9 14a4 4 0 1 1 6-4M3 18C-3 9 22 4 22 11c0 4-7 7-16 6m2-4-4 4 5 3',
  plus:'M5 12h14M12 5v14',minus:'M5 12h14',
  reset:'M4 11a8.5 8.5 0 1 1 1.8 7M4 4v7h7',
  refresh:'M4 11a8.5 8.5 0 0 1 15-5l2 3M21 4v5h-5M20 13a8.5 8.5 0 0 1-15 5l-2-3M3 20v-5h5',
  expand:'M4 10V4h6m4 0h6v6m0 4v6h-6m-4 0H4v-6',
  shrink:'M3 9h6V3m6 0v6h6m0 6h-6v6m-6 0v-6H3',
  info:'M22 12a10 10 0 1 1-20 0 10 10 0 0 1 20 0M12 11v5m0-9v.4',
  target:'M20 12a8 8 0 1 1-16 0 8 8 0 0 1 16 0M12 2v4m0 12v4M2 12h4m12 0h4M14 12a2 2 0 1 1-4 0 2 2 0 0 1 4 0',
  play:'M7 4v16l13-8Z',pause:'M6 5h4v14H6zm8 0h4v14h-4z',
  loop:'M4 11V9a4 4 0 0 1 4-4h12m-3-3 3 3-3 3M20 13v2a4 4 0 0 1-4 4H4m3 3-3-3 3-3',
  lock:'M6 10h12q2 0 2 2v7q0 2-2 2H6q-2 0-2-2v-7q0-2 2-2ZM8 10V7a4 4 0 0 1 8 0v3m-4 4v3'
};
function icon(key) {
  const filled=key==='play'||key==='pause';
  return '<svg aria-hidden="true" viewBox="0 0 24 24" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round" fill="'+(filled?'currentColor':'none')+'"><path d="'+icons[key]+'"/></svg>';
}
document.querySelectorAll('[data-icon]').forEach(e=>e.innerHTML=icon(e.dataset.icon));
const actions=[
  {code:'AU04',name:'Brow lowerer',index:336,peak:3,
    text:'The eyebrows draw down and inward, creating a small crease above the nose.',
    drawing:'M4 19Q13 9 26 21M34 21Q47 9 56 19M7 27Q14 22 22 28M38 28Q46 22 53 27M27 9l1 6m5-6-1 6',
    focus:'M5 15Q15 8 25 18M35 18Q45 8 55 15'},
  {code:'AU07',name:'Lid tightener',index:386,peak:9,
    text:'The lower eyelids lift, narrowing the eye opening on both sides.',
    drawing:'M7 20Q27 1 53 20Q31 36 7 20M12 13Q28 3 47 12M23 15a8 8 0 1 0 14 0M28 19a2 2 0 1 0 4 0 2 2 0 1 0-4 0',
    focus:'M14 28Q30 38 46 28'},
  {code:'AU15',name:'Lip corner depressor',index:291,peak:15,
    text:'Both corners of the mouth move downward while the center stays relatively still.',
    drawing:'M8 27Q21 12 30 16Q39 12 52 27Q30 18 8 27M15 26Q30 32 45 26M17 15Q12 16 9 20M43 15Q48 16 51 20',
    focus:'M6 23l-2 7 7-1M54 23l2 7-7-1'},
  {code:'AU20',name:'Lip stretcher',index:409,peak:21,
    text:'The lips stretch horizontally as the corners of the mouth move apart.',
    drawing:'M7 21Q20 13 30 17Q40 13 53 21Q30 34 7 21M8 21Q30 23 52 21',
    focus:'M9 15l-6 6 6 6M51 15l6 6-6 6'}
];
const hues=['#ffa167','#80d4d3','#bec4fb','#f5cf78'];
let custom=null, channel=0, comparing=false;
const rows=actions.map((action,i)=>{
  const button=document.createElement('button');
  button.type='button';
  button.dataset.au=action.code;
  button.title='Jump to '+action.name;
  const row=document.createElement('div');
  row.className='channel';
  row.style.setProperty('--hue',hues[i]);
  button.innerHTML='<span class="anatomy"><svg viewBox="0 0 60 42" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round" stroke-linecap="round" aria-hidden="true"><path d="'+action.drawing+'"/><path d="'+action.focus+'" stroke="var(--hue)" stroke-width="2.2"/></svg></span>'+
    '<span class="au">'+action.code+'</span><strong>'+action.name+'</strong><span class="reading"></span>';
  const slider=document.createElement('input');
  slider.type='range';
  slider.min=0;slider.max=100;slider.step=1;
  slider.setAttribute('aria-label',action.name+' strength');
  slider.oninput=()=>{
    if(!custom) custom=sample(currentTime);
    play(false);channel=i;
    custom[i]=Number(slider.value)/100;
    schedule();
  };
  row.append(button,slider);
  byId('channels').append(row);
  button.addEventListener('click',()=>{
    play(false);
    seek(actions[i].peak);
  });
  return {button,slider,value:button.querySelector('.reading')};
});

let face, currentTime=2.5, selected=-1, playing=!reduced.matches, looping=true;
let yaw=-.38,pitch=-.055,zoom=1,orbit=false,phase=0,mode=1;
let visible=true,request=0,previous=0,lastReadout=0,trackDirty=true;
const scrub=byId('scrub');
const needle=document.querySelector('.needle');
const pin=byId('pin');
const container=byId('plate');
const bell=x=>Math.exp(-x*x);
// A six-second envelope per action. The same sample drives the model, the
// meters and the timeline, with a small secondary movement for context.
function sample(t) {
  return actions.map(({peak},i)=>{
    const d=Math.min(Math.abs(t-peak),24-Math.abs(t-peak));
    const second=Math.cos(t*Math.PI/3+i*2.4);
    return Math.min(1,.08+.12*(.5+.5*second)+.65*bell(d/1.47)+.14*bell((d-1.9)/.37));
  });
}
function setMode(next) {
  mode=next;
  document.querySelector('.blend').hidden=next!==1;
  document.querySelectorAll('[data-mode]').forEach((el,i)=>el.setAttribute('aria-pressed',String(i===next)));
  schedule();
}
function play(run) {
  if(run) custom=null;
  playing=run;
  lastReadout=0;
  if (playing && currentTime>=24) currentTime=0;
  byId('play').setAttribute('aria-label',run?'Pause animation':'Play animation');
  byId('play').innerHTML='<i>'+icon(run?'pause':'play')+'</i>';
  previous=0;
  schedule();
}
function seek(t) {custom=null;currentTime=t;lastReadout=0;schedule();}
function setOrbit(enabled) {
  if(!enabled && orbit) {yaw=clamp(yaw+Math.sin(phase)*.64,-1.35,1.35);phase=0;}
  orbit=enabled;
  byId('auto').setAttribute('aria-pressed',String(orbit));
  previous=0;
  schedule();
}
function reset() {yaw=-.38;pitch=-.055;zoom=1;phase=0;byId('seam').value=1.2;setZoom(0);setOrbit(false);}
function setZoom(delta) {
  zoom=clamp(zoom+delta,.65,1.65);
  byId('plus').disabled=zoom>=1.65;
  byId('minus').disabled=zoom<=.65;
  schedule();
}
function expand(on) {
  container.classList.toggle('expanded',on);
  const b=byId('expand');
  b.setAttribute('aria-pressed',String(on));
  b.title=on?'Exit expanded viewer':'Expand viewer';
  b.setAttribute('aria-label',b.title);
  b.innerHTML='<i>'+icon(on?'shrink':'expand')+'</i>';
  face?.canvas.focus({preventScroll:true});
}
function fitCanvas(canvas) {
  const w=canvas.clientWidth,h=canvas.clientHeight;
  const dpr=Math.min(devicePixelRatio||1,2);
  if(canvas.width!==Math.round(w*dpr)) canvas.width=Math.round(w*dpr);
  if(canvas.height!==Math.round(h*dpr)) canvas.height=Math.round(h*dpr);
  const ctx=canvas.getContext('2d');
  ctx.setTransform(dpr,0,0,dpr,0,0);
  ctx.clearRect(0,0,w,h);
  return {ctx,w,h};
}
// The instrument guides are static, so rasterize them only on resize.
function paintGuides() {
  const {ctx,w,h}=fitCanvas(byId('stars'));
  const cx=w*.5,cy=h*.5,r=Math.min(w*.35,h*.43);
  let seed=4825;
  function random() {seed=(seed*16807)%2147483647;return seed/2147483647;}
  // Orthographic reference grid, graduated reticle and projected orbital guides.
  const line=(x,y,u,v)=>{ctx.beginPath();ctx.moveTo(x,y);ctx.lineTo(u,v);ctx.stroke();};
  ctx.fillStyle='#b1cdd530';
  for(let x=cx%22;x<w;x+=22) for(let y=cy%22;y<h;y+=22)ctx.fillRect(x,y,1,1);
  ctx.lineWidth=.7;
  ctx.strokeStyle='#bed7e124';
  ctx.setLineDash([3,5]);
  line(w*.06,cy,w*.94,cy);line(cx,h*.04,cx,h*.96);
  ctx.setLineDash([]);
  for(let i=0;i<580;i++) {
    const x=random()*w,y=random()*h;
    const cloud=Math.exp(-(((y-cy+(x-cx)*.32)/(r*.38))**2));
    const size=random()*1.9;
    ctx.fillStyle='rgba(222,231,239,'+(random()*.5*cloud)+')';
    ctx.fillRect(x,y,size,size);
  }
  for(const [rx,ry,angle,alpha] of [[1.025,1.025,0,.28],[1.12,1.12,0,.12],[1.68,.47,-.31,.3],[1.44,.68,.53,.16]]) {
    ctx.strokeStyle='rgba(172,210,225,'+alpha+')';
    ctx.beginPath();ctx.ellipse(cx,cy,r*rx,r*ry,angle,0,2*Math.PI);ctx.stroke();
    const t=angle<0 ? .49 : 2.95;
    const x=r*rx*Math.cos(t),y=r*ry*Math.sin(t);
    ctx.fillStyle=angle<0?'#ffa568':'#b9d9e3';
    ctx.beginPath();ctx.arc(cx+x*Math.cos(angle)-y*Math.sin(angle),cy+x*Math.sin(angle)+y*Math.cos(angle),2.3,0,Math.PI*2);ctx.fill();
  }
  for(let i=0;i<180;i++) {
    const a=i*Math.PI/90,c=Math.cos(a),s=Math.sin(a);
    const tip=i%5===0?1.108:1.076;
    ctx.strokeStyle=i%15===0?'#ffad7ab3':'#b8d3dc4c';
    line(cx+r*1.05*c,cy+r*1.05*s,cx+r*tip*c,cy+r*tip*s);
  }
  for(const x of [.076,.924]) for(const y of [.245,.755]) {
    ctx.strokeStyle='#c7dce488'; line(w*x-4,h*y,w*x+4,h*y);line(w*x,h*y-4,w*x,h*y+4);
  }
}
// Each curve is the exact envelope used to animate that action. Only the
// playhead moves between frames. The paths are rebuilt on resize only.
function timeline() {
  const {ctx,w,h}=fitCanvas(byId('trace'));
  const steps=Math.max(72,Math.floor(w/2));
  ctx.lineWidth=1;
  for(let i=0;i<=48;i++) {
    const x=Math.round(w*i/48)+.5;
    ctx.strokeStyle=i%12===0?'#d7e8e831':'#bbcdd41b';
    ctx.beginPath();ctx.moveTo(x,0);ctx.lineTo(x,i%12===0?h:i%2===0?8:4);ctx.stroke();
  }
  const values=Array.from({length:steps+1},(_,k)=>sample(k*24/steps));
  const lane=(h-10)/4;
  for (let i=0;i<4;i++) {
    const y=10+(i+1)*lane-2;
    ctx.beginPath();
    for(let j=0;j<=steps;j++) {
      const x=w*j/steps, v=y-lane*values[j][i]*1.11;
      if(j===0) ctx.moveTo(x,v); else ctx.lineTo(x,v);
    }
    ctx.strokeStyle=hues[i];ctx.lineWidth=1.6;ctx.stroke();
    ctx.lineTo(w,y);ctx.lineTo(0,y);ctx.closePath();ctx.fillStyle=hues[i]+'29';ctx.fill();
  }
  trackDirty=false;
}
const axisColors=['#ff9962','#84dfc6','#acd1fb'];
byId('axes').innerHTML=axisColors.map((color,i)=>'<g stroke="'+color+'"><path/><text font-size="10" stroke="none" fill="'+color+'" text-anchor="middle" dominant-baseline="middle">'+'XYZ'[i]+'</text></g>').join('');
let lastAngles='';
function guide(angle) {
  const c=Math.cos(angle),s=Math.sin(angle),a=Math.cos(pitch),b=Math.sin(pitch);
  const text=Math.round(angle*180/Math.PI)+'° / '+Math.round(pitch*180/Math.PI)+'°';
  if(lastAngles===text) return;
  lastAngles=text;
  byId('angles').textContent=text;
  [[c,-s*b],[0,-a],[s,c*b]].forEach(([x,y],i)=>{
    const group=byId('axes').children[i];
    group.firstChild.setAttribute('d','M0 0L'+x*22+' '+y*22);
    group.lastChild.setAttribute('transform','translate('+x*32+' '+y*32+')');
  });
}

function schedule() {
  if (face && visible && !document.hidden && !request) request=requestAnimationFrame(render);
}
function render(now) {
  request=0;
  if (!visible || document.hidden) return;
  const interval=face.hardware?1000/45:1000/24;
  if ((playing||orbit) && previous && now-previous<interval) {schedule();return;}
  const dt=previous?Math.min(.15,(now-previous)/1000):0;
  previous=now;
  if (playing && !comparing) {
    currentTime+=dt*Number(byId('speed').value);
    if(currentTime>=24) {
      if (looping) currentTime%=24;
      else { currentTime=24;lastReadout=0;play(false); }
    }
  }
  if(orbit) phase+=dt*.9;
  const values=comparing?[0,0,0,0]:custom||sample(currentTime);
  const at=custom?channel:Math.min(3,Math.floor(currentTime/6));
  if (at!==selected) {
    selected=at;
    rows.forEach((row,i)=>row.button.setAttribute('aria-pressed',String(i===selected)));
    document.querySelector('.scene-label span').textContent='0'+(at+1);
    container.style.setProperty('--pin-color',hues[at]);
    byId('region').textContent=actions[at].name;
    byId('description').textContent=actions[at].text;
    byId('pinTitle').textContent=actions[at].code;
  }
  const drift=playing && !reduced.matches ? .085*Math.sin(currentTime*Math.PI/6) : 0;
  const angle=yaw+Math.sin(phase)*.64+drift;
  guide(angle);
  face.draw([angle,pitch,0],values,mode,zoom*(container.clientWidth < 550 ? .83 : 1.01),Number(byId('seam').value),currentTime);
  const [x,y,z]=face.landmark(actions[at].index);
  const width=container.clientWidth;
  pin.hidden=z<0 || Math.abs(angle)>1.15 || y<78 || y>container.clientHeight-74 || x>width-68;
  if(!pin.hidden) {
    const dx=Math.min(width-x-59,width*.245);
    pin.style.left=(x+dx)+'px';pin.style.top=y+'px';pin.style.setProperty('--length',dx+'px');
  }
  needle.style.left=(currentTime/24*100)+'%';
  if(!lastReadout || (playing && now-lastReadout>70) || trackDirty) {
    rows.forEach(({slider,value},i)=>{
      const percent=Math.round(values[i]*100);
      if(Number(slider.value)!==percent) slider.value=percent;
      slider.style.setProperty("--pct",percent+"%");
      if(value.textContent!==percent+"%") value.textContent=percent+"%";
    });
    scrub.value=currentTime;
    byId('current').textContent='00:'+String(Math.floor(currentTime)).padStart(2,'0');
    if(trackDirty) timeline();
    const title=comparing?'Neutral pose':custom?'Custom pose':'Motion sequence';
    const label=document.querySelector('.clip h2');
    if(label.textContent!==title) label.textContent=title;
    lastReadout=now;
  }
  if((playing && !comparing)||orbit) schedule();
}
function attachModel(canvas) {
  let drag;
  canvas.addEventListener('pointerdown',event=>{
    if (!event.isPrimary || event.button!==0) return;
    yaw+=Math.sin(phase)*.64;phase=0;setOrbit(false);
    canvas.setPointerCapture(event.pointerId);
    drag=[event.clientX,event.clientY];
  });
  canvas.addEventListener('pointermove',event=>{
    if (!drag || !canvas.hasPointerCapture(event.pointerId)) return;
    yaw=clamp(yaw+(event.clientX-drag[0])*.009,-1.35,1.35);
    pitch=clamp(pitch+(event.clientY-drag[1])*.007,-.7,.7);
    drag=[event.clientX,event.clientY];
    schedule();
  });
  canvas.addEventListener('lostpointercapture',()=>{drag=null;});
  canvas.addEventListener('keydown',e=>{
    if(!['ArrowLeft','ArrowRight','ArrowUp','ArrowDown','Home','+','=','-'].includes(e.key)) return;
    e.preventDefault();
    if(e.key==='Home') {reset();setZoom(0);}
    if(e.key==='ArrowLeft') yaw=clamp(yaw-.12,-1.35,1.35);
    if(e.key==='ArrowRight') yaw=clamp(yaw+.12,-1.35,1.35);
    if(e.key==='ArrowUp') pitch=clamp(pitch-.1,-.7,.7);
    if(e.key==='ArrowDown') pitch=clamp(pitch+.1,-.7,.7);
    if(e.key==='+'||e.key==='=') setZoom(.12);
    if(e.key==='-') setZoom(-.12);
    schedule();
  });
  canvas.addEventListener('webglcontextlost',()=>{play(false);setOrbit(false);byId('modelError').hidden=false;});
}
document.querySelectorAll('[data-mode]').forEach((b,i)=>b.addEventListener('click',()=>setMode(i)));
byId('seam').oninput=schedule;
byId('neutral').onclick=()=>{channel=Math.max(0,selected);custom=[0,0,0,0];play(false);};
const compare=byId('compare');
function showNeutral(on) {
  comparing=on;
  previous=0;
  compare.setAttribute('aria-pressed',String(on));
  lastReadout=0;
  schedule();
}
compare.addEventListener('pointerdown',e=>{
  if(e.button!==0)return;
  compare.setPointerCapture(e.pointerId);
  showNeutral(true);
});
for(const type of ['pointerup','lostpointercapture','pointercancel','blur']) compare.addEventListener(type,()=>showNeutral(false));
compare.onkeydown=e=>{if(e.code==='Space'||e.code==='Enter'){e.preventDefault();showNeutral(true);}};
compare.onkeyup=e=>{if(e.code==='Space'||e.code==='Enter')showNeutral(false);};
byId('play').onclick=()=>play(!playing);
byId('loop').onclick=()=>{looping=!looping;byId('loop').setAttribute('aria-pressed',String(looping));};
scrub.oninput=()=>{play(false);seek(Number(scrub.value));};
byId('auto').onclick=()=>setOrbit(!orbit);
byId('reset').onclick=()=>{reset();setZoom(0);};
byId('plus').onclick=()=>setZoom(.14);
byId('minus').onclick=()=>setZoom(-.14);
byId('expand').onclick=()=>expand(!container.classList.contains('expanded'));
for(const [id,panelId] of [['runtimeToggle','runtimePanel'],['info','about']]) {
  const button=byId(id), panel=byId(panelId);
  function toggle(open) {
    button.setAttribute('aria-expanded',String(open));panel.hidden=!open;
  }
  button.onclick=()=>toggle(panel.hidden);
  document.addEventListener('click',e=>{if(!button.contains(e.target)&&!panel.contains(e.target)) toggle(false);});
  document.addEventListener('keydown',e=>{if(e.key==='Escape'&&!panel.hidden){toggle(false);button.focus();}});
}
document.addEventListener('keydown',e=>{
  if(e.key==='Escape' && container.classList.contains('expanded')) expand(false);
});
const observer=new ResizeObserver(()=>{paintGuides();trackDirty=true;schedule();});
observer.observe(container);observer.observe(byId('trace'));
new IntersectionObserver(([entry])=>{visible=entry.isIntersecting;previous=0;schedule();}).observe(byId('workspace'));
document.addEventListener('visibilitychange',()=>{previous=0;schedule();});
reduced.addEventListener('change',()=>{play(false);setOrbit(false);});

async function refreshStatus() {
  const button=byId('refresh');button.disabled=true;
  const fields=['modelState','faceState','speechState','privacyState'];
  try {
    const response=await fetch('/api/studio/status',{cache:'no-store',signal:AbortSignal.timeout(4500)});
    if (!response.ok) throw Error('Server unavailable');
    const data=await response.json();
    const states=[
      [data.model_ready?'Ready':'Unavailable',data.model_ready],
      [data.face_ready?'Available':'Unavailable',data.face_ready],
      [data.speech_ready?'Available':'Unavailable',data.speech_ready],
      [data.strict_local?'Strict local':data.research_configured?'Opt-in available':'Unconfigured',data.strict_local]
    ];
    byId('policy').textContent=data.strict_local?'On device':'System status';
    byId('runtimeToggle').classList.remove('offline');
    const context=Number.isInteger(data.context_tokens) && data.engine_profile!=='external' ? ' · '+data.context_tokens.toLocaleString()+' token context' : '';
    byId('modelName').textContent=data.model_label+context;
    byId('engineName').textContent=({configured:'Configured',fast:'Fast',quality:'Quality',external:'External'})[data.engine_profile]||'Unknown';
    fields.forEach((id,i)=>{byId(id).textContent=states[i][0];byId(id).dataset.ok=states[i][1];});
  } catch {
    byId('runtimeToggle').classList.add('offline');
    byId('policy').textContent='Offline studio';
    fields.forEach(id=>{byId(id).textContent='Unknown';delete byId(id).dataset.ok;});
    byId('engineName').textContent='Unknown';
    byId('modelName').textContent='Connect to Parlor to check the local engines.';
  } finally {button.disabled=false;}
}
byId('refresh').onclick=refreshStatus;
refreshStatus();
try {
  face=await createFace(byId('atlasCanvas'));
  attachModel(face.canvas);
  play(playing);
  schedule();
} catch (error) {
  byId('modelError').hidden=false;
  document.querySelectorAll('.plate button,.timeline button,#channels button,#channels input,#compare,#neutral,#seam,#speed,#scrub').forEach(b=>b.disabled=true);
}
