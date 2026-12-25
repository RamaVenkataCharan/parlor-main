// The MediaPipe canonical face is a generic anatomical reference. Each triangle
// carries its original coordinates so the smooth sculpture and mesh line up.
const clamp = (x, lo, hi) => Math.min(hi, Math.max(lo, x));
const unit = v => {
  const length = Math.hypot(...v) || 1;
  return v.map(n => n / length);
};
const difference = (a,b) => a.map((n,i) => n-b[i]);
const cross = (a,b) => [a[1]*b[2]-a[2]*b[1], a[2]*b[0]-a[0]*b[2], a[0]*b[1]-a[1]*b[0]];
const dot = (a,b) => a[0]*b[0]+a[1]*b[1]+a[2]*b[2];
const blend = (a,b) => a.map((n,i) => (n+b[i])*.5);

function geometry(model) {
  const normals = model.v.map(() => [0,0,0]);
  for (const [a,b,c] of model.f) {
    const n = unit(cross(difference(model.v[b],model.v[a]),difference(model.v[c],model.v[a])));
    for (const i of [a,b,c]) for (let j=0;j<3;j++) normals[i][j] += n[j];
  }
  return normals.map(unit);
}

// Tangent-plane subdivision preserves the location of every original landmark.
function subdivide(model, normals) {
  const packed = [];
  function midpoint(a,b) {
    const chord = difference(b.p,a.p);
    const da=dot(chord,a.n), db=dot(chord,b.n);
    const p = blend(a.p,b.p).map((x,i) => x + (db*b.n[i]-da*a.n[i])*.115);
    return {p,n:unit(blend(a.n,b.n)),bary:blend(a.bary,b.bary)};
  }
  function add(a,b,c,depth) {
    if (!depth) {
      for (const v of [a,b,c]) packed.push(...v.p,...v.n,...v.bary);
      return;
    }
    const ab=midpoint(a,b), bc=midpoint(b,c), ca=midpoint(c,a);
    add(a,ab,ca,depth-1);
    add(ab,b,bc,depth-1);
    add(ca,bc,c,depth-1);
    add(ab,bc,ca,depth-1);
  }
  for (const face of model.f) {
    const pts = face.map((key,i) => ({p:model.v[key],n:normals[key],bary:[0,1,2].map(j=>Number(i===j))}));
    add(...pts,2);
  }
  return new Float32Array(packed);
}

const vertexSource = `
attribute vec3 position, normal, bary;
uniform vec3 angles;
uniform vec2 scale;
uniform vec4 movement;
varying vec3 N, P, local, grid;
float bell(vec2 p) {return exp(-dot(p,p));}
void main() {
  vec3 v=position;
  float a=abs(v.x);
  float brow=bell(vec2((a-2.7)/1.85,(v.y-4.42)/.9))*movement.x;
  float lid=bell(vec2((a-3.1)/1.65,(v.y-2.62)/.76))*movement.y;
  float lip=bell(vec2((a-2.14)/1.26,(v.y+4.31)/.9));
  v.x+=sign(v.x)*(lip*.95*movement.w-brow*.34);
  v.y-=brow*.79+clamp(v.y-2.65,-.44,.44)*lid*.93+lip*.9*movement.z;
  v.z+=.25*brow+.18*lid;
  local=v; grid=bary;
  v+=vec3(0.,.54,-2.3);
  vec3 c=cos(angles),s=sin(angles);
  mat3 yaw=mat3(c.x,0.,-s.x,0.,1.,0.,s.x,0.,c.x);
  mat3 pitch=mat3(1.,0.,0.,0.,c.y,s.y,0.,-s.y,c.y);
  mat3 roll=mat3(c.z,s.z,0.,-s.z,c.z,0.,0.,0.,1.);
  mat3 view=roll*pitch*yaw;
  P=view*v; N=view*normal;
  float w=1.-P.z/63.;
  gl_Position=vec4(P.xy*scale,-P.z/24.,w);
}`;

const fragmentSource = `
#extension GL_OES_standard_derivatives : enable
precision highp float;
varying vec3 N, P, local, grid;
uniform float mode, pixelRatio, split, phase;
float saturate(float x) {return clamp(x,0.,1.);}
float shine(vec3 n,vec3 l,vec3 v,float e) {
  return pow(max(dot(n,normalize(l+v)),0.),e);
}
void main() {
  vec3 n=normalize(N);
  vec3 eye=normalize(vec3(-P.xy,63.-P.z));
  if(!gl_FrontFacing) n=-n;
  vec3 left=normalize(vec3(-.82,.77,.45));
  vec3 soft=normalize(vec3(-.22,.93,.68));
  vec3 edge=normalize(vec3(.85,.21,-.43));
  float diffuse=saturate(dot(n,soft)*.78+.19);
  float rim=pow(1.-saturate(dot(n,eye)),2.);
  float violet=saturate(dot(n,edge));
  // A softbox above the left orbit and a warm grazing strip at the right.
  float band=pow(1.-abs(dot(n, normalize(vec3(.84,.34,.1)))),9.);
  vec3 lacquer=mix(vec3(.041,.067,.091), vec3(.55,.63,.67),diffuse);
  lacquer+=vec3(.44,.36,.29)*pow(diffuse,4.);
  lacquer+=vec3(.73,.31,.135)*violet + vec3(.43,.69,.77)*rim;
  lacquer+=vec3(.43,.39,.33)*shine(n,left,eye,40.);
  lacquer+=vec3(.7,.46,.19)*shine(n,edge,eye,34.);
  lacquer+=vec3(.115,.11,.095)*band;
  lacquer+=vec3(.022,.052,.055)*saturate(-n.y);
  vec2 eyeUV=vec2((abs(local.x)-3.1)/1.75,local.y-2.62);
  float crease=exp(-pow(abs(eyeUV.y+.2*eyeUV.x*eyeUV.x-.07)*8.,2.))*max(0.,1.-eyeUV.x*eyeUV.x);
  float lips=exp(-pow(abs(local.y+4.19)*6.,2.))*max(0.,1.-local.x*local.x*.18);
  lacquer*=1.-.69*crease-.55*lips;
  // The triangular wire layer is integrated in the same depth-tested pass.
  vec3 distancePx=grid/max(fwidth(grid),vec3(.00001));
  float wire=1.-smoothstep(.04,.82*pixelRatio,min(distancePx.x,min(distancePx.y,distancePx.z)));
  vec3 corner=(1.-grid)/max(fwidth(grid),vec3(.00001));
  float point=1.-smoothstep(.55,1.86*pixelRatio,min(corner.x,min(corner.y,corner.z)));
  float seam=local.x+.16*local.y-split;
  float mesh=mode<.5?0.:mode>1.5?1.:smoothstep(-1.4,1.4,seam);
  vec3 dark=vec3(.017,.056,.08)+.18*lacquer+violet*vec3(.30,.105,.023)+rim*vec3(.31,.24,.2);
  vec3 color=mix(lacquer,dark,mesh);
  vec3 metal=mix(vec3(.37,.70,.76),vec3(1.,.51,.22),smoothstep(-.2,.69,violet+.24*diffuse+.17));
  color+=mesh*(metal*wire*(.56+.23*diffuse)+vec3(1.,.89,.70)*point);
  if (mode>2.5) {
    float lines=.5+.5*cos(local.y*49.+local.z*1.3);
    float scan=exp(-pow(abs(local.y-8.*sin(phase*.9))*1.52,2.));
    color=dark*.55+vec3(.48,.83,.94)*(pow(lines,4.)*.56+.64*point+.15*wire);
    color+=vec3(1.,.48,.19)*scan*(.26+.95*wire+.7*point);
  }
  color+=.013*(fract(sin(dot(gl_FragCoord.xy,vec2(12.9898,78.233)))*43758.5453)-.5);
  gl_FragColor=vec4(color,1.);
}`;

function webGLRenderer(gl, model, normals) {
  if (!gl.getExtension("OES_standard_derivatives")) throw Error("Missing derivatives");
  const program=gl.createProgram();
  for (const [type,source] of [[gl.VERTEX_SHADER,vertexSource],[gl.FRAGMENT_SHADER,fragmentSource]]) {
    const shader=gl.createShader(type);
    gl.shaderSource(shader,source);
    gl.compileShader(shader);
    if (!gl.getShaderParameter(shader,gl.COMPILE_STATUS)) throw Error(gl.getShaderInfoLog(shader));
    gl.attachShader(program,shader);
    gl.deleteShader(shader);
  }
  gl.linkProgram(program);
  if (!gl.getProgramParameter(program,gl.LINK_STATUS)) throw Error(gl.getProgramInfoLog(program));
  gl.useProgram(program);
  const mesh=subdivide(model,normals);
  const buffer=gl.createBuffer();
  gl.bindBuffer(gl.ARRAY_BUFFER,buffer);
  gl.bufferData(gl.ARRAY_BUFFER,mesh,gl.STATIC_DRAW);
  ["position","normal","bary"].forEach((name,index)=>{
    const loc=gl.getAttribLocation(program,name);
    gl.enableVertexAttribArray(loc);
    gl.vertexAttribPointer(loc,3,gl.FLOAT,false,36,index*12);
  });
  const uniforms = {};
  for (const name of ["scale","angles","movement","mode","pixelRatio","split","phase"]) uniforms[name]=gl.getUniformLocation(program,name);
  gl.enable(gl.DEPTH_TEST);
  return ({width,height,size,dpr,angles,actions,mode,split,phase}) => {
    gl.viewport(0,0,width,height);
    gl.clear(gl.COLOR_BUFFER_BIT|gl.DEPTH_BUFFER_BIT);
    gl.uniform2f(uniforms.scale,2*size/width,2*size/height);
    gl.uniform3fv(uniforms.angles,angles);
    gl.uniform4fv(uniforms.movement,actions);
    gl.uniform1f(uniforms.pixelRatio,dpr);
    gl.uniform1f(uniforms.mode,mode);
    gl.uniform1f(uniforms.split,split);
    gl.uniform1f(uniforms.phase,phase);
    gl.drawArrays(gl.TRIANGLES,0,mesh.length/9);
  };
}

function project([x,y,z],frame) {
  const [brow,lid,corner,stretch]=frame.actions;
  const a=Math.abs(x);
  const browWeight=Math.exp(-(((a-2.7)/1.85)**2+((y-4.42)/.9)**2))*brow;
  const lidWeight=Math.exp(-(((a-3.1)/1.65)**2+((y-2.62)/.76)**2))*lid;
  const lipWeight=Math.exp(-(((a-2.14)/1.26)**2+((y+4.31)/.9)**2));
  x+=Math.sign(x)*(lipWeight*.95*stretch-browWeight*.34);
  y+=.54-browWeight*.79-clamp(y-2.65,-.44,.44)*lidWeight*.93-lipWeight*.9*corner;
  z+=.25*browWeight+.18*lidWeight-2.3;
  const [cy,cp,cr]=frame.cos, [sy,sp,sr]=frame.sin;
  const a1=x*cy+z*sy,b1=z*cy-x*sy,y1=y*cp-b1*sp,z1=b1*cp+y*sp;
  const scale=frame.size/(1-z1/63);
  return [frame.width/2+(a1*cr-y1*sr)*scale,frame.height/2-(y1*cr+a1*sr)*scale,z1];
}

// Keep orbit, sample playback and annotations available on software-only systems.
function softwareRenderer(ctx,model) {
  const triangles=model.f.map(indices=>({indices,depth:0}));
  return frame=>{
    ctx.clearRect(0,0,frame.width,frame.height);
    const pts=model.v.map(p=>project(p,frame));
    for (const face of triangles) {
      const [a,b,c]=face.indices;
      face.depth=pts[a][2]+pts[b][2]+pts[c][2];
    }
    triangles.sort((a,b)=>a.depth-b.depth);
    for (const face of triangles) {
      const [a,b,c]=face.indices.map(i=>pts[i]);
      const u=difference(b,a),v=difference(c,a);
      u[2]*=frame.size;v[2]*=frame.size;
      const n=unit(cross(u,v));
      const light=clamp(.32+.48*n[0]+.52*n[1]-.65*n[2],0,1);
      const x=model.v[face.indices[0]][0];
      const mix=frame.mode===1?clamp((x-frame.split+1.6)/3.2,0,1):Math.min(1,frame.mode/2);
      const color=[42+206*light,55+182*light,62+167*light].map((v,i)=>Math.round(v*(1-mix*.92)+[8,23,32][i]*mix));
      ctx.fillStyle='rgb('+color.join(',')+')';
      ctx.strokeStyle=ctx.fillStyle;ctx.lineWidth=.9;
      ctx.beginPath();ctx.moveTo(a[0],a[1]);ctx.lineTo(b[0],b[1]);ctx.lineTo(c[0],c[1]);ctx.closePath();
      ctx.fill();ctx.stroke();
      if (mix>0) {
        ctx.lineWidth=.58*frame.dpr;ctx.strokeStyle=frame.mode===3?'rgba(94,207,228,.4)':'rgba(252,179,114,'+(.73*mix)+')';ctx.stroke();
        ctx.fillStyle=frame.mode===3 && Math.abs(model.v[face.indices[0]][1]-8*Math.sin(frame.phase*.9))<1 ? '#ff833c' : 'rgba(255,241,214,'+mix+')';ctx.beginPath();ctx.arc(a[0],a[1],frame.dpr,0,Math.PI*2);ctx.fill();
      }
    }
  };
}

export async function createFace(canvas) {
  const response=await fetch('/static/face-reference.json');
  if (!response.ok) throw Error('Face geometry unavailable');
  const model=await response.json();
  const normals=geometry(model);
  let render;
  const gl=canvas.getContext('webgl',{alpha:true,antialias:true,depth:true});
  if (gl) {
    try {
      render=webGLRenderer(gl,model,normals);
    } catch (error) {
      console.warn('Using CPU surface renderer',error.message);
      const fresh=canvas.cloneNode();
      canvas.replaceWith(fresh);
      canvas=fresh;
    }
  }
  const hardware=Boolean(render);
  if (!hardware) render=softwareRenderer(canvas.getContext('2d'),model);
  const frame={};
  return {
    canvas, hardware,
    draw(angles,actions,mode=1,zoom=1,split=1.2,phase=0) {
      const dpr=Math.min(window.devicePixelRatio||1,1.75);
      const width=Math.round(canvas.clientWidth*dpr),height=Math.round(canvas.clientHeight*dpr);
      if (!width || !height) return;
      if (canvas.width!==width || canvas.height!==height) {canvas.width=width; canvas.height=height;}
      const size=Math.min(width*.043,height*.044)*zoom;
      Object.assign(frame,{width,height,dpr,size,angles,actions,mode,split,phase,cos:angles.map(Math.cos),sin:angles.map(Math.sin)});
      render(frame);
    },
    landmark(index) {
      return project(model.v[index],frame).map(n=>n/frame.dpr);
    }
  };
}
