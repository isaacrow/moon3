// ---- the mind map of a manuscript: what it is tied to; press another manuscript and the map moves there
const BRANCH={author:['Author','#8b5cf6'],copyist:['Copyist','#0b84d8'],about:['Persons it is about','#8b5cf6'],other:['Others in the record','#64748b'],date:['Date','#64748b'],subject:['Subject','#12936a'],work:['Belongs with this work','#d97706'],person:['Named on its pages','#0b84d8'],verse:['Quran verses','#12936a'],hadith:['Hadith and sayings','#d97706'],meaning:['Close in meaning','#e5484d']}
let mindBack=[]
const mindShut=()=>{$('mind_')?.remove();mindBack=[];document.removeEventListener('keydown',mindKey)}
const mindKey=e=>{if(e.key==='Escape')mindShut()}
const mindOpen=guard(async(key,back)=>{let box=$('mind_')
 if(!box){box=E('div',{id:'mind_',role:'dialog','aria-modal':'true','aria-label':'Mind map'},E('div',{class:'mtop_'}),E('div',{class:'mview_'},E('div',{class:'mroom_'})),E('aside',{class:'mside_',hidden:''}));document.body.append(box);document.addEventListener('keydown',mindKey);mindPan(box.querySelector('.mview_'))}
 const room=box.querySelector('.mroom_'),side=box.querySelector('.mside_');room.classList.add('old_');side.hidden=true
 let d;try{d=await api('/api/links?key='+encodeURIComponent(key))}catch(x){if(!room.children.length)mindShut();throw x}
 if(!$('mind_'))return;if(!back)mindBack.push(key)
 box.querySelector('.mtop_').replaceChildren(...(mindBack.length>1?[E('button',{onclick:()=>{mindBack.pop();mindOpen(mindBack[mindBack.length-1],true)}},'Back')]:[]),E('button',{onclick:()=>{mindShut();location.hash=encodeURIComponent(d.key)}},'Open this manuscript'),E('span',{class:'grow_'}),E('button',{onclick:mindShut},'Close'))
 mindDraw(room,side,d);box.querySelector('.mtop_ button').focus({preventScroll:true})})
function mindDraw(room,side,d){const narrow=innerWidth<820,GAP=10,W=narrow?210:270,BW=narrow?120:170,CW=narrow?210:280,H=n=>n.offsetHeight
 room.replaceChildren();room.classList.remove('old_');const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');room.append(svg)
 const mid=E('div',{class:'mnode_ mid_',style:`width:${CW}px`},E('b',{dir:'auto'},raw_(d.title)),E('small',{dir:'auto'},raw_(d.sub)));room.append(mid)
 const B=d.branches.map(b=>{const[l,c]=BRANCH[b.kind],head=E('div',{class:'mnode_ mhead_',style:`width:${BW}px;--c:${c}`},l),kids=b.items.map(x=>{const act=x.key?()=>mindOpen(x.key):x.share?()=>mindSide(side,d,b,x):null
   return E(act?'button':'div',{class:'mnode_ mleaf_',style:`width:${W}px;--c:${c}`,...(act?{onclick:act}:{})},E('span',{dir:'auto'},raw_(x.name)),...(x.sub||x.n>0?[E('small',{dir:'auto'},raw_([x.sub,x.n>0?(LANG==='ar'?`في ${x.n} غيره`:`in ${x.n} more`):''].filter(Boolean).join(' · ')))]:[]))})
  room.append(head,...kids);return{c,head,kids,h:Math.max(H(head),kids.reduce((s,k)=>s+H(k)+GAP,-GAP))}})
 // the branches go to the side that is shorter; on a phone all stand on one side
 const S=[[],[]],tall=[0,0];for(const b of B){const i=narrow?0:+(tall[1]<tall[0]);S[i].push(b);tall[i]+=b.h+34}
 const full=Math.max(...tall,H(mid)+40),wide=narrow?CW+BW+W+110:CW+2*(BW+W+130),cx=narrow?CW/2+10:wide/2,cy=full/2,rtl=LANG==='ar',flip=x=>rtl?wide-x:x
 const put=(n,x,y)=>{n.style.left=(flip(x)-n.offsetWidth/2)+'px';n.style.top=(y-H(n)/2)+'px'},line=(x1,y1,x2,y2,c,w)=>{const p=document.createElementNS('http://www.w3.org/2000/svg','path');x1=flip(x1);x2=flip(x2);const m=(x1+x2)/2;p.setAttribute('d',`M${x1} ${y1}C${m} ${y1} ${m} ${y2} ${x2} ${y2}`);p.setAttribute('stroke',c);p.setAttribute('stroke-width',w);svg.append(p)}
 put(mid,cx,cy);room.style.width=wide+'px';room.style.height=full+'px';svg.setAttribute('width',wide);svg.setAttribute('height',full)
 S.forEach((L,i)=>{const s=i?-1:1;let y=(full-tall[i])/2+17;for(const b of L){const hy=y+b.h/2,hx=cx+s*(CW/2+60+BW/2);put(b.head,hx,hy);line(cx+s*CW/2,cy,hx-s*BW/2,hy,b.c,3)
   let ky=y+(b.h-b.kids.reduce((t,k)=>t+H(k)+GAP,-GAP))/2;for(const k of b.kids){const kx=hx+s*(BW/2+50+W/2),m=ky+H(k)/2;put(k,kx,m);line(hx+s*BW/2,hy,kx-s*W/2,m,b.c,1.6);ky+=H(k)+GAP}y+=b.h+34}})
 const v=room.parentNode;v.scrollLeft=flip(cx)-v.clientWidth/2+(narrow?(rtl?-1:1)*120:0);if(rtl&&v.scrollLeft===0&&wide>v.clientWidth)v.scrollLeft=-(wide-flip(cx)-v.clientWidth/2);v.scrollTop=cy-v.clientHeight/2}
const mindSide=guard(async(side,d,b,x)=>{side.hidden=false;side.replaceChildren(E('p',{class:'wait busy'},'Looking…'))
 const r=await api('/api/links/share?'+new URLSearchParams({kind:x.share[0],what:x.share[1],key:d.key}))
 side.replaceChildren(E('button',{class:'plain',onclick:()=>{side.hidden=true}},'Close'),E('small',{},BRANCH[b.kind][0]),E('h3',{dir:'auto'},raw_(x.name)),
  ...(x.page?[E('button',{onclick:()=>{mindShut();location.hash=encodeURIComponent(x.page)}},'See it on the page')]:[]),...(r.tafsir.length?tafsirOf(r.tafsir):[]),
  ...(r.all?[E('p',{class:'note'},raw_(LANG==='ar'?`مخطوطات أخرى مرتبطة به: ${r.all}`:`Other manuscripts tied to it: ${r.all}`)),...r.items.map(i=>E('button',{class:'mrow_',onclick:()=>mindOpen(i.key)},E('span',{dir:'auto'},raw_(i.title)),E('small',{dir:'auto'},raw_([i.call,i.author].filter(Boolean).join(' · ')))))]:[E('p',{class:'note'},'No other manuscript here is tied to it.')]))})
function mindPan(v){let a=null;v.onpointerdown=e=>{if(e.pointerType==='mouse'&&!e.target.closest('button')){a=[e.clientX,e.clientY,v.scrollLeft,v.scrollTop];v.setPointerCapture(e.pointerId)}};v.onpointermove=e=>{if(a){v.scrollLeft=a[2]-e.clientX+a[0];v.scrollTop=a[3]-e.clientY+a[1]}};v.onpointerup=v.onpointercancel=()=>{a=null}}
