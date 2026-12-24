// ---- the liquid glass lens that glides over words, from the user's own quran-liquid-glass-reader (same springs, same glass)
// host: a positioned box that holds the words. The lens has two layers, so the word shines between them.
function Lens(host,opt={}){
 const back=document.createElement('i'),rim=document.createElement('i');back.className='lg-back';rim.className='lg-rim';for(const e of[back,rim]){e.setAttribute('aria-hidden','true');e.hidden=true}host.classList.add('lg-host');host.append(back,rim)
 const POS=[340,26,.88],SIZE=[300,25,.9],SQ=[260,22,.6],s={x:[0,0,0],y:[0,0,0],w:[60,0,60],h:[60,0,60],sx:[1,0,1],sy:[1,0,1],rim:[1,0,1]};let raf=0,last=0,word=null,shown=false
 const step=(q,[k,c,m],dt)=>{q[1]+=((q[2]-q[0])*k-q[1]*c)/m*dt;q[0]+=q[1]*dt}
 const paint=()=>{for(const e of[back,rim]){e.style.width=s.w[0]+'px';e.style.height=s.h[0]+'px';e.style.transform=`translate(${s.x[0]}px,${s.y[0]}px) scale(${s.sx[0]},${s.sy[0]})`}rim.style.filter=`brightness(${s.rim[0]})`}
 const tick=now=>{let dt=Math.min(.05,(now-last)/1000);last=now;while(dt>0){const d=Math.min(dt,1/240);dt-=d;step(s.x,POS,d);step(s.y,POS,d);step(s.w,SIZE,d);step(s.h,SIZE,d)
   const vx=Math.min(Math.abs(s.x[1]),1800)/1800,vy=Math.min(Math.abs(s.y[1]),1800)/1800;s.sx[2]=1+vx*.085-vy*.045;s.sy[2]=1+vy*.075-vx*.055;s.rim[2]=1+Math.min(1,Math.hypot(vx,vy))*.35;step(s.sx,SQ,d);step(s.sy,SQ,d);step(s.rim,[200,24,1],d)}
  paint();raf=Object.values(s).some(q=>Math.abs(q[2]-q[0])>.002||Math.abs(q[1])>.02)&&host.isConnected?requestAnimationFrame(tick):0}
 const measure=()=>{if(!word?.isConnected)return false;const o=host.getBoundingClientRect(),r=word.getClientRects()[0];if(!r)return false;const h=opt.height||r.height*(opt.tall||1),w=Math.max(h,r.width+2*(opt.pad??11)),z=o.width/host.offsetWidth||1
  s.x[2]=(r.left+r.width/2-o.left)/z-w/2-host.clientLeft+host.scrollLeft;s.y[2]=(r.top+r.height/2-o.top)/z-h/2-host.clientTop+host.scrollTop+(opt.down||0);s.w[2]=w;s.h[2]=h;return true}
 const self={get word(){return word},to(el){if(el===word&&shown)return;word?.classList.remove('lg-on');word=el;if(!measure())return self.hide();el.classList.add('lg-on')
   for(const e of[back,rim])e.hidden=false;if(!shown||calm.matches){for(const q of Object.values(s)){q[0]=q[2];q[1]=0}shown=true;if(!calm.matches){s.w[0]*=.6;s.h[0]*=.6;s.x[0]+=s.w[2]*.2;s.y[0]+=s.h[2]*.2}paint()}
   if(!raf&&!calm.matches){last=performance.now();raf=requestAnimationFrame(tick)}},
  hide(){word?.classList.remove('lg-on');word=null;shown=false;cancelAnimationFrame(raf);raf=0;for(const e of[back,rim])e.hidden=true},again(){if(word&&measure()){for(const q of[s.x,s.y,s.w,s.h]){q[0]=q[2];q[1]=0}paint()}}}
 new ResizeObserver(()=>self.again()).observe(host);document.fonts?.ready.then(()=>self.again());return self}
// goes through the words at the pace of reading; every step can also move the photo
let WALK=null
function stopWalk(){if(!WALK)return;clearTimeout(WALK.t);const w=WALK;WALK=null;w.end?.()}
function walk(lens,els,{from=0,each,end}={}){stopWalk();const me=WALK={end};let i=from;const go=()=>{if(WALK!==me)return;const e=els[i];if(!e||!e.isConnected)return stopWalk();lens.to(e);each?.(e,i);const n=[...e.textContent].filter(c=>/\p{L}/u.test(c)).length;i++;me.t=setTimeout(go,300+85*n)};go()}
addEventListener('keydown',e=>{if(e.key==='Escape'&&WALK)stopWalk()});addEventListener('hashchange',()=>stopWalk())
// a verse on dark glass, as in the Quran reader: move over a word, or press play
function verseGlass(full){const box=E('div',{class:'mushaf',dir:'rtl'}),els=[];let lens
 for(const[n,x]of full){for(const w of x.split(' ')){const e=E('span',{class:'q'});e.append(document.createTextNode(w));els.push(e);box.append(e,' ')}box.append(E('span',{class:'ros',title:null},document.createTextNode((+n).toLocaleString('ar-EG',{useGrouping:false}))),' ')}
 const L=()=>lens??=Lens(box,{height:52,pad:13,down:1}),lit=k=>els.forEach((e,i)=>e.classList.toggle('past',i<k))
 const play=E('button',{class:'vplay','aria-label':'Follow the verse word by word'}),run=k=>{play.classList.add('on');walk(L(),els,{from:k,each:(e,i)=>{lit(i);const y=e.offsetTop-box.clientHeight/2+26;if(Math.abs(y-box.scrollTop)>40)box.scrollTo({top:y,behavior:calm.matches?'auto':'smooth'})},end:()=>play.classList.remove('on')})}
 play.onclick=e=>{e.stopPropagation();WALK&&play.classList.contains('on')?stopWalk():run(0)}
 els.forEach((e,i)=>{e.onmouseenter=()=>{if(!play.classList.contains('on'))L().to(e)};e.onclick=v=>{v.stopPropagation();run(i)}});box.append(play);return box}
