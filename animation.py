"""2.5D neon replay of a simulation result (HTML canvas)."""
import json

_TEMPLATE = r"""
<style>
 body{margin:0;background:transparent;color:#d1fae5;font-family:Inter,Segoe UI,system-ui,sans-serif}
 .wrap{border:1px solid #14532d;border-radius:18px;overflow:hidden;background:#010402;box-shadow:inset 0 0 60px #22ff881f}
 .bar{display:flex;gap:8px;align-items:center;flex-wrap:wrap;padding:10px 12px;background:#04100a;border-bottom:1px solid #14532d}
 button,select{background:#072114;color:#d1fae5;border:1px solid #166534;border-radius:9px;padding:6px 12px;cursor:pointer}
 button.on{background:#15803d;border-color:#22ff88;box-shadow:0 0 12px #22ff8888}
 input[type=range]{flex:1;min-width:120px;accent-color:#22ff88}
 canvas{width:100%;display:block}
 .hud{display:grid;grid-template-columns:repeat(4,1fr);gap:1px;background:#14532d}
 .hud div{background:#04100a;padding:8px 14px;font-size:11px;letter-spacing:.08em;color:#4ade80;text-transform:uppercase}
 .hud b{display:block;font-size:22px;color:#fff;text-shadow:0 0 12px #22ff88}
 .fleet{display:flex;gap:8px;flex-wrap:wrap;padding:10px 12px;background:#04100a}
 #feed{position:absolute;right:10px;top:10px;width:215px;font:12px Consolas,monospace;pointer-events:none}
 #feed div{background:#02140acc;border-left:3px solid #22ff88;margin-bottom:4px;padding:4px 8px;border-radius:4px}
 .chip{cursor:pointer;font-size:12px;border:1px solid #166534;border-radius:20px;padding:3px 10px}
</style>
<div class="wrap">
 <div class="bar">
  <button id="play">⏸ Pause</button><button id="reset">↺</button>
  <select id="speed"><option value="1">1x</option><option value="3" selected>3x</option><option value="8">8x</option><option value="20">20x</option></select>
  <button id="b3d" class="on">3D</button><button id="bpath" class="on">Paths</button><button id="bheat">Heatmap</button><button id="bfx" class="on">VFX</button><button id="snd">🔇 Sound</button><button id="snap">📸</button><button id="home">🎯 Reset view</button>
  <input id="seek" type="range" min="0" value="0"><span id="clock"></span>
 </div>
 <div class="hud"><div>Delivered<b id="hd"></b></div><div>Open orders<b id="ho"></b></div><div>Active robots<b id="ha"></b></div><div>Orders / hour<b id="hr"></b></div></div>
 <div style="position:relative"><canvas id="cv" style="cursor:grab"></canvas><div id="feed"></div></div>
 <div class="fleet" id="fleet"></div>
</div>
<script>
const D=__DATA__, cv=document.getElementById('cv'), g=cv.getContext('2d'), $=id=>document.getElementById(id);
const W=1200,H=700; cv.width=W; cv.height=H;
const N=D.pos[0].length, R=D.pos.length;
const COL=['#22ff88','#bef264','#2dd4bf','#f0fdf4','#4ade80','#a3e635','#5eead4','#86efac','#d9f99d','#10b981','#99f6e4','#84cc16'];
const STATE=['Idle','To shelf','Picking','Delivering','Dropping','Returning','⚡ Charging'];
const opt={b3d:true,bpath:true,bheat:false,bfx:true};
let t=0,playing=true,last=null,prevTick=0,parts=[],texts=[],rings=[],trails=D.pos.map(()=>[]),clock=0,view={};
$('seek').max=N-1;
D.pos.forEach((_,r)=>{const c=document.createElement('span');c.className='chip';c.id='c'+r;c.title='Click to follow';c.onclick=()=>{follow=follow===r?-1:r;if(follow<0)cam={z:1,x:0,y:0};else cam.z=2;};$('fleet').appendChild(c);});
const express=new Set(D.express);
let cam={z:1,x:0,y:0},follow=-1,sound=false,audio=null,feedAt=-1;
const heatMax=Math.max(1,...D.heat.flat());
function project(){
 if(opt.b3d){const tw=Math.min((W-80)/(D.w+D.h)*2,(H-130)/(D.w+D.h)*4);
  view={tw,th:tw/2,ox:W/2-(D.w-D.h)*tw/4,oy:80};}
 else{const s=Math.min((W-40)/D.w,(H-30)/D.h);view={s,ox:(W-s*D.w)/2,oy:(H-s*D.h)/2};}
}
function P(x,y,z=0){                         // grid coordinates -> screen
 if(opt.b3d)return [view.ox+(x-y)*view.tw/2, view.oy+(x+y)*view.th/2 - z*view.tw/2];
 return [view.ox+x*view.s, view.oy+y*view.s - z*view.s*0.15];
}
function poly(pts,fill,stroke){g.beginPath();pts.forEach((p,i)=>i?g.lineTo(...p):g.moveTo(...p));g.closePath();
 if(fill){g.fillStyle=fill;g.fill();} if(stroke){g.strokeStyle=stroke;g.stroke();}}
function tile(x,y,fill,stroke,pad=0,z=0){poly([P(x+pad,y+pad,z),P(x+1-pad,y+pad,z),P(x+1-pad,y+1-pad,z),P(x+pad,y+1-pad,z)],fill,stroke);}
function prism(x,y,h,pad,top,left,right,edge){
 const a=x+pad,b=x+1-pad,c=y+pad,d=y+1-pad;g.lineWidth=1;
 poly([P(a,d),P(b,d),P(b,d,h),P(a,d,h)],left,edge);
 poly([P(b,c),P(b,d),P(b,d,h),P(b,c,h)],right,edge);
 poly([P(a,c,h),P(b,c,h),P(b,d,h),P(a,d,h)],top,edge);
}
function glow(c,b){g.shadowColor=c;g.shadowBlur=opt.bfx?b:0;}
function robotAt(r,time){
 const i=Math.floor(time),f=time-i,j=Math.min(i+1,N-1),a=D.pos[r][i],b=D.pos[r][j];
 return [a[0]+(b[0]-a[0])*f, a[1]+(b[1]-a[1])*f];
}
function burst(x,y,color,n,label){
 for(let k=0;k<n;k++){const a=Math.random()*6.283,s=.4+Math.random()*2.2;
  parts.push({x:x+.5,y:y+.5,z:.5,vx:Math.cos(a)*s,vy:Math.sin(a)*s,vz:1+Math.random()*3,life:1,color});}
 rings.push({x,y,color,life:1}); texts.push({x,y,color,label,life:1});
}
function floor(){
 const bg=g.createRadialGradient(W/2,H/2,50,W/2,H/2,W*.7);bg.addColorStop(0,'#06200f');bg.addColorStop(1,'#000000');
 g.fillStyle=bg;g.fillRect(-W,-H,3*W,3*H);g.lineWidth=1;
 for(let y=0;y<D.h;y++)for(let x=0;x<D.w;x++){
  tile(x,y,(x+y)%2?'#030b06':'#06140b','#11402a');
  if(opt.bheat&&D.heat[y][x]){const v=D.heat[y][x]/heatMax;tile(x,y,`hsla(${140-v*80},100%,${30+v*40}%,${.25+.65*v})`);}
 }
 D.stations.forEach(([x,y],i)=>{const p=.5+.5*Math.sin(clock*3+i);
  glow('#22c55e',18);g.lineWidth=2.5;tile(x,y,`rgba(34,197,94,${.18+.2*p})`,'#4ade80',.06);g.shadowBlur=0;
  });
 D.docks.forEach(([x,y],r)=>{g.lineWidth=2;tile(x,y,'#06180d',COL[r],.1);});
}
function shelf(x,y,hot){
 const seed=(x*7+y*13)%5;
 prism(x,y,.28,.04,'#14532d','#052e16','#0a3d20','#22c55e');
 const box=['#166534','#14532d','#15803d','#115e36','#1a6b3a'][seed];
 prism(x,y,opt.b3d?.62+seed*.07:.3,.18,hot?hot:box,'#062b15','#0b3d1f',hot?'#fff':'#22c55e55');
}
function robot(r,time){
 const [x,y]=robotAt(r,time),i=Math.floor(time),s=D.state[r][i],c=COL[r];
 const bob=s===2||s===4?.06*Math.sin(clock*14):0;
 g.fillStyle='rgba(0,0,0,.45)';tile(x,y,'rgba(0,0,0,.45)',null,.16);
 glow(c,20);g.lineWidth=1.5;
 prism(x,y,.34+bob,.17,c,'#02130a','#0a3d20',c);g.shadowBlur=0;
 prism(x,y,.40+bob,.37,'#f8fafc','#94a3b8','#cbd5e1',null);
 if(s===3||s===4){prism(x,y,.78+bob,.27,'#d9f99d','#4d7c0f','#65a30d','#1a2e05');}
 const [sx,sy]=P(x+.5,y+.5,1.25);
 g.font='bold 12px sans-serif';g.textAlign='center';g.fillStyle='#fff';glow(c,8);g.fillText('R'+(r+1),sx,sy);g.shadowBlur=0;
 const b=D.battery[r][i];g.fillStyle='#000a';g.fillRect(sx-16,sy+4,32,5);g.fillStyle=b<35?'#ef4444':b<60?'#facc15':'#22ff88';g.fillRect(sx-16,sy+4,32*b/100,5);
 if(s===6){glow('#d9f99d',18);g.strokeStyle='#d9f99d';g.lineWidth=2;
  for(let k=0;k<3;k++){let a=clock*5+k*2.1;g.beginPath();g.moveTo(...P(x+.5+.55*Math.cos(a),y+.5+.55*Math.sin(a),0));
   g.lineTo(...P(x+.5+.2*Math.cos(a+.8),y+.5+.2*Math.sin(a+.8),.45));g.lineTo(...P(x+.5,y+.5,.75));g.stroke();}
  g.font='18px sans-serif';g.fillText('⚡',sx,sy-14-3*Math.sin(clock*8));g.shadowBlur=0;}
 if(s>=1&&s<=3&&express.has(D.target[r][i])){g.fillStyle='#fef08a';g.font='bold 12px sans-serif';g.fillText('★ EXPRESS',sx,sy-13);}
 if(opt.bfx&&s===2){g.strokeStyle=c;g.lineWidth=2;glow(c,15);const sh=D.shelfOf[D.target[r][i]];
  if(sh){g.beginPath();g.moveTo(...P(x+.5,y+.5,.4));g.lineTo(...P(sh[0]+.5,sh[1]+.5,.6));g.stroke();}g.shadowBlur=0;}
}
function paths(i){
 for(let r=0;r<R;r++){const s=D.state[r][i];if(!s||s===6)continue;
  g.beginPath();g.moveTo(...P(...robotAt(r,t).map(v=>v+.5),.05));
  for(let k=i+1;k<Math.min(N,i+60);k++){if(D.state[r][k]!==s&&D.state[r][k]!==s+1)break;g.lineTo(...P(D.pos[r][k][0]+.5,D.pos[r][k][1]+.5,.05));}
  g.strokeStyle=COL[r];g.lineWidth=2.5;g.setLineDash([7,7]);g.lineDashOffset=-clock*28;glow(COL[r],10);g.stroke();g.setLineDash([]);g.shadowBlur=0;}
}
function render(dt){
 project(); const i=Math.floor(t);
 g.setTransform(1,0,0,1,0,0);g.fillStyle='#000';g.fillRect(0,0,W,H);
 if(follow>=0){const [fx,fy]=robotAt(follow,t),[sx,sy]=P(fx+.5,fy+.5);
  cam.x+=((W/2-sx)*cam.z-cam.x)*.08;cam.y+=((H/2-sy)*cam.z-cam.y)*.08;}
 g.setTransform(cam.z,0,0,cam.z,W/2*(1-cam.z)+cam.x,H/2*(1-cam.z)+cam.y);
 floor();
 if(opt.bfx){const sweep=(clock*5)%(D.w+4)-2;for(let y=0;y<D.h;y++)for(let x=0;x<D.w;x++){const d=sweep-x;if(d>=0&&d<2.5)tile(x,y,`rgba(34,255,136,${.12*(1-d/2.5)})`);}}
 if(opt.bpath)paths(i);
 if(opt.bfx){g.globalCompositeOperation='lighter';
  trails.forEach((tr,r)=>tr.forEach((p,k)=>{g.globalAlpha=(k/tr.length)*.35;tile(p[0],p[1],COL[r],null,.34-.1*k/tr.length);}));
  g.globalAlpha=1;g.globalCompositeOperation='source-over';}
 const hot={};
 for(let r=0;r<R;r++){const s=D.state[r][i];if(s===1||s===2){const sh=D.shelfOf[D.target[r][i]];if(sh)hot[sh.join()]=COL[r];}}
 // painter's algorithm: draw from back to front
 const items=D.shelves.map(([x,y])=>({d:x+y,draw:()=>shelf(x,y,hot[x+','+y])}));
 for(let r=0;r<R;r++){const [x,y]=robotAt(r,t);items.push({d:x+y+.1,draw:()=>robot(r,t)});}
 items.sort((a,b)=>a.d-b.d).forEach(o=>o.draw());
 D.stations.forEach(([x,y],i)=>{const [sx,sy]=P(x+.5,y+1.15,0);g.font='bold 13px sans-serif';g.textAlign='center';g.fillStyle='#bbf7d0';glow('#22c55e',10);g.fillText('PACK '+(i+1),sx,sy);g.shadowBlur=0;});
 rings.forEach(o=>{o.life-=dt*1.4;const k=(1-o.life)*1.4;g.globalAlpha=Math.max(o.life,0);g.strokeStyle=o.color;g.lineWidth=3;glow(o.color,20);
  tile(o.x,o.y,null,o.color,-k,.05);});
 g.globalCompositeOperation='lighter';
 parts.forEach(p=>{p.life-=dt*1.2;p.x+=p.vx*dt;p.y+=p.vy*dt;p.z+=p.vz*dt;p.vz-=6*dt;
  g.globalAlpha=Math.max(p.life,0);glow(p.color,12);g.fillStyle=p.color;g.beginPath();g.arc(...P(p.x,p.y,Math.max(p.z,0)),3,0,7);g.fill();});
 g.globalCompositeOperation='source-over';
 texts.forEach(o=>{o.life-=dt*.8;g.globalAlpha=Math.max(o.life,0);g.fillStyle=o.color;g.font='bold 18px sans-serif';g.textAlign='center';glow(o.color,10);
  g.fillText(o.label,...P(o.x+.5,o.y+.5,1.4+(1-o.life)*1.5));});
 g.globalAlpha=1;g.shadowBlur=0;
 parts=parts.filter(p=>p.life>0);rings=rings.filter(o=>o.life>0);texts=texts.filter(o=>o.life>0);
 $('hd').textContent=D.delivered[i];$('ho').textContent=D.backlog[i];
 let active=0;for(let r=0;r<R;r++){const s=D.state[r][i];if(s&&s!==6)active++;$('c'+r).innerHTML=`<b style="color:${COL[r]}">● R${r+1}</b> ${STATE[s]} · 🔋${D.battery[r][i]}%`;$('c'+r).style.borderColor=follow===r?'#22ff88':'#166534';}
 $('ha').textContent=active+' / '+R;$('hr').textContent=i?Math.round(D.delivered[i]*3600/i):0;
 $('clock').textContent=`t = ${i}s / ${N-1}s`;
}
function beep(f,len){if(!sound)return;const o=audio.createOscillator(),v=audio.createGain();o.frequency.value=f;
 v.gain.setValueAtTime(.05,audio.currentTime);v.gain.exponentialRampToValueAtTime(.001,audio.currentTime+len);
 o.connect(v);v.connect(audio.destination);o.start();o.stop(audio.currentTime+len);}
function feed(i){if(i===feedAt)return;feedAt=i;
 $('feed').innerHTML=D.events.filter(e=>e[0]<=i).slice(-6).reverse().map(e=>
  `<div>${e[0]}s · R${e[4]+1} ${['picked','delivered','charging'][e[1]]}${e[1]<2?' #'+e[5]+(express.has(e[5])?' ★':''):''}</div>`).join('');}
function clearFx(){parts=[];rings=[];texts=[];trails=D.pos.map(()=>[]);}
function loop(ts){
 const dt=last===null?0:Math.min((ts-last)/1000,.05);last=ts;clock+=dt;
 if(playing)t=Math.min(t+dt*+$('speed').value,N-1);
 const i=Math.floor(t);
 if(opt.bfx&&i>prevTick&&i-prevTick<5)D.events.forEach(e=>{if(e[0]>prevTick&&e[0]<=i)burst(e[2],e[3],['#bef264','#22ff88','#fef08a'][e[1]],[18,45,25][e[1]],['▲ PICKED','✔ DELIVERED','⚡ CHARGE'][e[1]]);beep([520,880,260][e[1]],.18);});
 feed(i);
 prevTick=i;
 if(playing)trails.forEach((tr,r)=>{if(D.state[r][i]&&D.state[r][i]!==6){tr.push(robotAt(r,t));}else tr.shift();if(tr.length>16)tr.shift();});
 render(dt);$('seek').value=i;requestAnimationFrame(loop);
}
$('snd').onclick=()=>{sound=!sound;if(sound){audio=audio||new AudioContext();audio.resume();}$('snd').textContent=sound?'🔊 Sound':'🔇 Sound';$('snd').classList.toggle('on',sound);};
$('snap').onclick=()=>{const a=document.createElement('a');a.href=cv.toDataURL('image/png');a.download='warehouse.png';a.click();};
$('home').onclick=()=>{cam={z:1,x:0,y:0};follow=-1;};
cv.addEventListener('wheel',e=>{e.preventDefault();cam.z=Math.min(3.5,Math.max(.6,cam.z*(e.deltaY<0?1.12:.89)));},{passive:false});
let drag=null;
cv.onpointerdown=e=>{drag=[e.clientX,e.clientY];follow=-1;cv.setPointerCapture(e.pointerId);};
cv.onpointermove=e=>{if(!drag)return;const k=W/cv.clientWidth;cam.x+=(e.clientX-drag[0])*k;cam.y+=(e.clientY-drag[1])*k;drag=[e.clientX,e.clientY];};
cv.onpointerup=()=>drag=null;
$('play').onclick=()=>{playing=!playing;$('play').textContent=playing?'⏸ Pause':'▶ Play';};
$('reset').onclick=()=>{t=0;prevTick=0;clearFx();};
$('seek').oninput=()=>{t=+$('seek').value;prevTick=Math.floor(t);clearFx();};
Object.keys(opt).forEach(k=>$(k).onclick=()=>{opt[k]=!opt[k];$(k).classList.toggle('on',opt[k]);clearFx();});
requestAnimationFrame(loop);
</script>
"""


def build_animation(result: dict) -> str:
    layout, tl = result["layout"], result["timeline"]
    data = {"w": layout.width, "h": layout.height, "shelves": layout.shelves,
            "stations": layout.stations, "docks": layout.docks,
            "pos": result["pos"], "state": result["state"], "target": result["target"],
            "events": result["events"], "battery": result["battery"], "express": result["express"], "shelfOf": result["shelf_of"],
            "heat": result["heat"].astype(int).tolist(),
            "delivered": tl["delivered"].tolist(), "backlog": tl["backlog"].tolist()}
    return _TEMPLATE.replace("__DATA__", json.dumps(data, separators=(",", ":")))
