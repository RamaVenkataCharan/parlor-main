import {createFace} from './face-renderer.js';

const viewport=document.getElementById('viewportWrap');
const stage=document.getElementById('avatarStage');
const caption=document.getElementById('avatarCaption');
const camera=document.getElementById('cameraView');
const model=document.getElementById('modelView');
const overlay=document.getElementById('faceMeshToggle');
const reduced=matchMedia('(prefers-reduced-motion: reduce)');
const radians=Math.PI/180;
let face, useModel=false, tracking=null, frame=0, previous=0;
const neutral=[-.34,-.05,0,0,0,0,0];
const pose=neutral.slice();
const limit=(value,range)=>Math.min(range,Math.max(-range,Number(value)||0));

function schedule() {
  if (face && !stage.hidden && !document.hidden && !frame) frame=requestAnimationFrame(draw);
}
function syncView() {
  const live=viewport.dataset.camera==='live';
  const placeholder=!live && !useModel;
  if (!live) tracking=null;
  stage.hidden=model.disabled || (live && !useModel);
  viewport.classList.toggle('model-view',useModel);
  viewport.classList.toggle('model-fallback',placeholder);
  model.setAttribute('aria-pressed',String(useModel));
  camera.setAttribute('aria-pressed',String(!useModel));
  const label=tracking && live ? (tracking.simulated?'Simulated movements':'Live movements') : 'Reference model';
  if (caption.textContent!==label) caption.textContent=label;
  schedule();
}
function draw(now) {
  frame=0;
  if (stage.hidden || document.hidden || !face) return;
  if (!tracking && !reduced.matches && useModel && now-previous < 1000/30) {schedule();return;}
  const live=viewport.dataset.camera==='live';
  const driving=live && tracking && !window.studySessionActive;
  const target=driving ? tracking.values : neutral;
  const ease=reduced.matches ? 1 : 1-Math.exp(-Math.min(100,now-previous)/72);
  previous=now;
  let moving=false;
  for (let i=0;i<target.length;i++) {
    pose[i]+=(target[i]-pose[i])*ease;
    if (Math.abs(pose[i]-target[i])>.001) moving=true;
  }
  const angles=pose.slice(0,3);
  const animated=!driving && !reduced.matches && useModel && !window.studySessionActive;
  if (animated) angles[0]+=.28*Math.sin(now*.00055);
  face.draw(angles,pose.slice(3),overlay.checked?1:0,.94);
  if(moving || animated) schedule();
}
window.addEventListener('parlor:tracking',event=>{
  if(window.studySessionActive || viewport.dataset.camera!=='live') return;
  const {face:f,simulated}=event.detail;
  // Only seven scalars are needed for this rig. The camera overlay handles the actual landmarks.
  tracking={simulated,values:[
    -limit(f.head_yaw,65)*radians,limit(f.head_pitch,50)*radians,-limit(f.head_roll,60)*radians,
    ...[f.au04_brow_furrow,f.au07_lid_tightener,f.au15_lip_depressor,f.au20_lip_stretcher].map(v=>Math.max(0,limit(v,1)))
  ]};
  if (useModel) {
    const label=simulated?'Simulated movements':'Live movements';
    if (caption.textContent!==label) caption.textContent=label;
    schedule();
  }
});
window.addEventListener('parlor:ended',()=>{useModel=false;tracking=null;syncView();});
window.addEventListener('parlor:tracking-lost',()=>{
  tracking=null;
  pose.splice(0,pose.length,...neutral);
  syncView();
});
new MutationObserver(syncView).observe(viewport,{attributes:true,attributeFilter:['data-camera']});
new ResizeObserver(schedule).observe(stage);
overlay.addEventListener('change',schedule);
document.addEventListener('visibilitychange',schedule);
model.onclick=()=>{useModel=true;syncView();};
camera.onclick=()=>{useModel=false;syncView();};
syncView();
try {
  face=await createFace(document.getElementById('liveAvatar'));
  schedule();
} catch {
  model.disabled=true;
  model.title='3D model unavailable';
  camera.click();
  stage.hidden=true;
  viewport.classList.add('model-unavailable');
}
