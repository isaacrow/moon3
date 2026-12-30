// The smart cursor: it glides over a page, points at what matters and says why. One file for the reader and for Moon.
// new MoonGuide({view, size, camera:()=>({x,y,k}), move:(x,y,k)=>void, ar, ask:async q=>step, onStep, onClose, onNear}).start(steps)
// steps come from reader/guide.py: {kind, lines, boxes:[[x0,y0,x1,y1]] on the photo, ar, en}
{const CSS=`.mg_{position:absolute;inset:0;overflow:hidden;pointer-events:none;z-index:6;--mg:#0b84d8;font-family:inherit}
.mg_ svg.ink_{position:absolute;inset:0;width:100%;height:100%;fill:none}.mg_ .ink_ rect{fill:var(--mg);fill-opacity:.13;stroke:var(--mg);stroke-width:2.5;stroke-linecap:round}
.mg_ .cur_{position:absolute;left:0;top:0;width:30px;height:34px;will-change:transform;filter:drop-shadow(0 4px 7px rgba(0,0,0,.35))}.mg_ .cur_ svg{display:block;width:100%;height:100%;transform-origin:3px 3px}
.mg_ .ring_{position:absolute;left:0;top:0;width:54px;height:54px;margin:-27px;border-radius:50%;border:3px solid var(--mg);opacity:0}
.mg_ .tell_{position:absolute;left:0;top:0;box-sizing:border-box;width:min(340px,calc(100% - 24px));padding:13px 16px 11px;border-radius:20px;background:#fff;color:#111;box-shadow:0 14px 44px rgba(0,0,0,.28);pointer-events:auto;will-change:transform;line-height:1.75;font-size:15.5px;text-align:start}
.mg_ .tell_ p{margin:0;min-height:1.75em;max-height:210px;padding-bottom:8px;overflow:hidden auto;scrollbar-width:thin}.mg_ .tell_ p span{display:inline-block;white-space:pre}.mg_ .bar_{display:flex;gap:6px;align-items:center;margin-top:9px}.mg_ .bar_ button{flex:none;min-width:36px;height:36px;padding:0 9px;border:0;border-radius:12px;background:#eef0f3;color:#111;font:inherit;font-size:13.5px;line-height:1;cursor:pointer}.mg_ .bar_ button:hover{background:#dfe3e8}.mg_ .bar_ button:focus-visible,.mg_ input:focus-visible{outline:2px solid var(--mg);outline-offset:2px}.mg_ .bar_ button:disabled{opacity:.4;cursor:default}
.mg_ form{flex:1;min-width:0;margin:0}.mg_ input{box-sizing:border-box;width:100%;height:36px;padding:0 12px;border:1px solid #d5d9df;border-radius:12px;background:#fff;color:#111;font:inherit;font-size:14px}.mg_ .way_{height:3px;margin-top:9px;border-radius:3px;background:#e7eaee;overflow:hidden}.mg_ .way_ i{display:block;height:100%;background:var(--mg);transform-origin:0 0;transform:scaleX(0);transition:transform .5s cubic-bezier(.2,.8,.2,1)}.mg_ [dir=rtl] .way_ i{transform-origin:100% 0}
.mg_.think_ .cur_ svg{animation:mgthink 1s ease-in-out infinite}@keyframes mgthink{50%{transform:rotate(-14deg) scale(1.08)}}@media(prefers-reduced-motion:reduce){.mg_ *{animation:none!important;transition:none!important}}`
const HUE={verse:'#12936a',hadith:'#c96a04',person:'#0b84d8',date:'#64748b',stamp:'#8b5cf6',decoration:'#8b5cf6',red:'#d6333a',margin:'#64748b',unsure:'#d6333a',near:'#0b84d8',answer:'#0b84d8',start:'#0b84d8'}
const W_={ar:{back:'السابق',next:'التالي',stop:'توقف',go:'تابع',close:'إغلاق',ask:'اسألني عن الصفحة',think:'دعني أبحث في الصفحة…',end:'هذا كل شيء. اضغط أي سطر أو اسألني.',open:'افتحه'},en:{back:'Back',next:'Next',stop:'Pause',go:'Play',close:'Close',ask:'Ask me about this page',think:'Let me look on the page…',end:'That is all. Press any line, or ask me.',open:'Open it'}}
const mk=(t,a={},...k)=>{const e=document.createElement(t);for(const[n,v]of Object.entries(a))n==='onclick'?e.onclick=v:e.setAttribute(n,v);e.append(...k);return e}
globalThis.MoonGuide=class{
 constructor(o){Object.assign(this,o);this.w=W_[o.ar?'ar':'en'];this.calm=matchMedia('(prefers-reduced-motion:reduce)').matches
  if(!document.getElementById('mgcss')){const s=mk('style',{id:'mgcss'});s.textContent=CSS;document.head.append(s)}
  const S='http://www.w3.org/2000/svg';this.ink=document.createElementNS(S,'svg');this.ink.setAttribute('class','ink_')
  this.cur=mk('div',{class:'cur_'});this.cur.innerHTML='<svg viewBox="0 0 30 34" aria-hidden="true"><path d="M3 3l22 11.6-9.6 2.6-4.9 9.3z" fill="#111" stroke="#fff" stroke-width="2.4" stroke-linejoin="round"/></svg>'
  this.ring=mk('div',{class:'ring_'});this.p=mk('p',{'aria-live':'polite'});this.fill=mk('i')
  const b=(l,f)=>mk('button',{type:'button',onclick:f},l);this.bb=b(this.w.back,()=>this.to(this.i-1,1));this.bn=b(this.w.next,()=>this.to(this.i+1,1));this.bp=b(this.w.stop,()=>this.play(!this.on));this.bo=b(this.w.open,()=>this.onNear?.(this.step.key));this.bo.hidden=true
  const q=mk('input',{type:'text','aria-label':this.w.ask,placeholder:this.w.ask,dir:'auto',maxlength:'400'}),f=mk('form',{},q);f.onsubmit=e=>{e.preventDefault();const t=q.value.trim();if(t){q.value='';this.asked(t)}};q.onfocus=()=>this.play(false)
  this.box=mk('div',{class:'tell_',role:'dialog','aria-label':'Moon',dir:o.ar?'rtl':'ltr'},this.p,mk('div',{class:'bar_'},this.bb,this.bp,this.bn,this.bo,mk('span',{style:'flex:1'}),b(this.w.close,()=>this.stop())),...(o.ask?[mk('div',{class:'bar_'},f)]:[]),mk('div',{class:'way_'},this.fill))
  for(const ev of['pointerdown','wheel'])this.box.addEventListener(ev,e=>e.stopPropagation())
  this.root=mk('div',{class:'mg_'},this.ink,this.ring,this.cur,this.box);o.view.append(this.root)
  const r=o.view.getBoundingClientRect();this.c={x:r.width/2,y:r.height+40,vx:0,vy:0};this.b={x:r.width/2,y:r.height+60,vx:0,vy:0};this.cam=null;this.aim=null
  // the page moved by hand: the camera is the reader's again
  this.grab=()=>{this.cam=null};o.view.addEventListener('pointerdown',this.grab);o.view.addEventListener('wheel',this.grab,{passive:true})
  this.key=e=>{if(/INPUT|TEXTAREA/.test(e.target.tagName))return;if(e.key==='Escape')this.stop();else if(e.key==='ArrowRight')this.to(this.i+(o.ar?-1:1),1);else if(e.key==='ArrowLeft')this.to(this.i+(o.ar?1:-1),1)};addEventListener('keydown',this.key)
  this.last=performance.now();const tick=t=>{if(this.dead)return;this.frame(t);this.raf=requestAnimationFrame(tick)};this.raf=requestAnimationFrame(tick)}
 start(steps){this.steps=steps;this.on=true;this.to(0);return this}
 stop(){if(this.dead)return;this.dead=true;cancelAnimationFrame(this.raf);clearTimeout(this.next);removeEventListener('keydown',this.key);this.view.removeEventListener('pointerdown',this.grab);this.view.removeEventListener('wheel',this.grab);const end=()=>this.root.remove();if(this.calm)end();else{const a=this.root.animate([{opacity:1},{opacity:0}],{duration:220,fill:'both'});a.onfinish=end;setTimeout(end,400)}this.onClose?.()}
 play(on){this.on=on;this.bp.textContent=on?this.w.stop:this.w.go;clearTimeout(this.next);if(on&&this.step&&!this.saying)this.later()}
 later(){clearTimeout(this.next);const s=this.step;if(!this.on||s.kind==='answer')return;this.next=setTimeout(()=>this.i<this.steps.length-1?this.to(this.i+1):this.finish(),1500+(this.ar?s.ar:s.en).split(' ').length*190)}
 finish(){this.play(false);this.write(this.w.end)}
 to(i,hand){if(i<0||i>=this.steps.length)return;if(hand)this.play(false);this.i=i;this.show(this.steps[i])}
 // where to look: near enough to read, far enough to see what stands around it
 show(s){clearTimeout(this.next);this.step=s;this.root.classList.remove('think_');this.root.style.setProperty('--mg',HUE[s.kind]||HUE.start);const n=this.steps.length;this.bb.disabled=!(this.i>0);this.bn.disabled=this.i>=n-1;this.bo.hidden=!(s.key&&this.onNear);this.fill.style.transform=`scaleX(${(this.i+1)/n})`
  const v=this.view.getBoundingClientRect(),B=s.boxes;this.ink.replaceChildren();this.rects=[]
  if(B.length){const x0=Math.min(...B.map(b=>b[0])),y0=Math.min(...B.map(b=>b[1])),x1=Math.max(...B.map(b=>b[2])),y1=Math.max(...B.map(b=>b[3])),fit=Math.min(v.width/this.size[0],v.height/this.size[1])
   const wide=s.kind==='start'||s.kind==='near',k=wide?fit:Math.max(fit,Math.min(fit*3.2,v.width*.82/(x1-x0),v.height*.4/(y1-y0),1.6)),cx=(x0+x1)/2,cy=(y0+y1)/2
   const hold=(at,size,room)=>size*k<=room?(room-size*k)/2:Math.min(0,Math.max(room-size*k,at)),c=this.camera(),goal={x:wide?hold(0,this.size[0],v.width):hold(v.width/2-cx*k,this.size[0],v.width),y:wide?hold(0,this.size[1],v.height):hold(v.height*.36-cy*k,this.size[1],v.height),k}
   this.cam={from:{...c},goal,t:0,d:this.calm?1:Math.min(1500,650+Math.hypot(goal.x-c.x,goal.y-c.y)*.5)}
   // the cursor stops at the start of the writing: its right end, for Arabic
   const f=B[0];this.aim=wide?{x:cx,y:y0+(y1-y0)*.3}:{x:f[2]-Math.min((f[2]-f[0])*.12,60),y:f[1]+(f[3]-f[1])*.72};this.low=wide?null:{x:cx,top:y0,bottom:y1}
   if(!wide)B.forEach((b,i)=>{const r=document.createElementNS('http://www.w3.org/2000/svg','rect');r.setAttribute('pathLength','1');r.setAttribute('rx','9');this.ink.append(r);this.rects.push({r,b});if(!this.calm){r.style.strokeDasharray='1';r.animate([{strokeDashoffset:1,fillOpacity:0},{strokeDashoffset:0,fillOpacity:0,offset:.75},{strokeDashoffset:0,fillOpacity:.13}],{duration:950,delay:this.cam.d*.62+i*170,fill:'both',easing:'cubic-bezier(.5,0,.2,1)'})}})
   if(!this.calm&&!wide)this.ring.animate([{opacity:.9,scale:.25},{opacity:0,scale:1.5}],{duration:700,delay:this.cam.d*.8,easing:'ease-out'})}
  this.write(this.ar?s.ar:s.en,()=>this.later(),this.calm?0:(this.cam?.d||0)*.45);this.onStep?.(s)}
 // the words come in one after another, as if they were spoken
 write(t,then,wait=0){clearTimeout(this.sp);this.saying=true;const W=t.split(' ').map((w,i,a)=>mk('span',{},w+(i<a.length-1?' ':'')));this.p.setAttribute('aria-label',t);this.p.replaceChildren(...W);this.p.scrollTop=0
  if(!this.calm)W.forEach((s,i)=>s.animate([{opacity:0,transform:'translateY(7px)',filter:'blur(3px)'},{opacity:1,transform:'none',filter:'none'}],{duration:320,delay:wait+i*46,fill:'both',easing:'cubic-bezier(.2,.8,.2,1)'}))
  this.sp=setTimeout(()=>{this.saying=false;then?.()},this.calm?0:wait+W.length*46+320)}
 async asked(q){this.play(false);const id=this.wait=(this.wait||0)+1;this.root.classList.add('think_');this.write(this.w.think);try{const s=await this.ask(q);if(id===this.wait&&!this.dead)this.show(s)}catch(e){if(id===this.wait&&!this.dead){this.root.classList.remove('think_');this.write(e.message)}}}
 // a line the person pressed: what is known of it, or how it was read
 line(l,box){this.play(false);const i=this.steps.findIndex(s=>s.kind!=='start'&&s.lines.includes(l.n));if(i>=0)return this.to(i,1);const t=l.fixed||l.text||'',c=l.fixed?1:l.conf;this.show({kind:'answer',lines:[l.n],boxes:[box],ar:`قرأت هنا: «${t}». ${l.fixed?'راجعه إنسان.':c>.9?'أنا واثق من هذه القراءة.':c>.75?'قد يكون فيها حرف خاطئ.':'لست واثقاً منها، فراجعها.'}`,en:`I read: “${t}”. ${l.fixed?'A person has checked it.':c>.9?'I am sure of this reading.':c>.75?'A letter may be wrong.':'I am not sure of it, so please check.'}`})}
 frame(t){const dt=Math.min(.25,(t-this.last)/1000);this.last=t;const v=this.view.getBoundingClientRect();if(!v.width)return
  if(this.cam){const m=this.cam;m.t=Math.min(1,m.t+dt*1000/m.d);const e=m.t<.5?4*m.t**3:1-(-2*m.t+2)**3/2,k=m.from.k*(m.goal.k/m.from.k)**e
   // while zooming, x and y follow the zoom, so the page does not swing
   const q=Math.abs(m.goal.k-m.from.k)<1e-4?e:(k-m.from.k)/(m.goal.k-m.from.k);this.move(m.from.x+(m.goal.x-m.from.x)*q,m.from.y+(m.goal.y-m.from.y)*q,k);if(m.t>=1)this.cam=null}
  const c=this.camera(),at=p=>({x:c.x+p.x*c.k,y:c.y+p.y*c.k})
  for(const{r,b}of this.rects||[]){const P=5;for(const[a,n]of[['x',c.x+b[0]*c.k-P],['y',c.y+b[1]*c.k-P],['width',(b[2]-b[0])*c.k+2*P],['height',(b[3]-b[1])*c.k+2*P]])r.setAttribute(a,n)}
  if(!this.aim)return;const g=at(this.aim);g.x=Math.max(8,Math.min(v.width-30,g.x));g.y=Math.max(8,Math.min(v.height-30,g.y));this.spring(this.c,g,dt,95,15)
  const bob=this.calm?0:Math.sin(t/620)*2.2,sp=Math.hypot(this.c.vx,this.c.vy),lean=this.calm?0:Math.max(-16,Math.min(16,this.c.vx*.018));this.cur.style.transform=`translate(${this.c.x-3}px,${this.c.y-3+bob}px) rotate(${lean}deg) scale(${1+Math.min(.12,sp*.00012)})`;this.ring.style.left=g.x+'px';this.ring.style.top=g.y+'px'
  const bw=this.box.offsetWidth,bh=this.box.offsetHeight,M=12;let x,y;if(this.low){const top=c.y+this.low.top*c.k,bot=c.y+this.low.bottom*c.k;x=g.x-bw*.72;y=bot+30;if(y+bh>v.height-M)y=top-bh-24;if(y<M)y=v.height-bh-M}else{x=g.x-bw/2;y=g.y+40}
  this.spring(this.b,{x:Math.max(M,Math.min(v.width-bw-M,x)),y:Math.max(M,Math.min(v.height-bh-M,y))},dt,70,15);const inside=(a,to)=>Math.max(4,Math.min(to-4,a));this.b.x=inside(this.b.x,v.width-bw);this.b.y=inside(this.b.y,v.height-bh);this.box.style.transform=`translate(${this.b.x}px,${this.b.y}px)`}
 spring(o,g,dt,k,d){if(this.calm){o.x=g.x;o.y=g.y;return}const N=Math.max(2,Math.ceil(dt/.017)),h=dt/N;for(let i=0;i<N;i++){o.vx+=((g.x-o.x)*k-o.vx*d)*h;o.vy+=((g.y-o.y)*k-o.vy*d)*h;o.x+=o.vx*h;o.y+=o.vy*h}}
}}
