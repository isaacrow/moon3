// ---- the text laid over the photo: the reading on every line, or the translation on every passage as it is written
let overOn=localStorage.getItem('over')==='1'
const NS_='http://www.w3.org/2000/svg'
function over(){const s=$('svg');s.querySelector('#over')?.remove();const b=$('zt');b.setAttribute('aria-pressed',String(overOn));if(!overOn||!page||page.book)return
 const g=document.createElementNS(NS_,'g');g.id='over';s.append(g);const paper=document.createElementNS(NS_,'g'),ink=document.createElementNS(NS_,'g');g.append(paper,ink);if(tab==='say')return overSay(g)
 for(const l of page.lines){const t=l.fixed||l.text;if(!t)continue
  let a=l.base[0],z=l.base.at(-1);if(a[0]<z[0])[a,z]=[z,a]                                     // from the right end to the left
  const w=Math.hypot(a[0]-z[0],a[1]-z[1]),ys=l.poly.map(p=>p[1]),h=Math.min(Math.max(...ys)-Math.min(...ys)-Math.abs(a[1]-z[1]),w/4)||30,turn=Math.atan2(a[1]-z[1],a[0]-z[0])*180/Math.PI
  const lay=`translate(${a[0]} ${a[1]}) rotate(${turn})`
  const box=document.createElementNS(NS_,'rect');for(const[k,v]of Object.entries({x:-w-h*.15,y:-h*.78,width:w+h*.3,height:h*1.08,rx:h*.2}))box.setAttribute(k,v)
  const x=document.createElementNS(NS_,'text');for(const[k,v]of Object.entries({x:0,y:0,'font-size':Math.max(12,h*.5),direction:'rtl','text-anchor':'start'}))x.setAttribute(k,v);x.textContent=t;box.setAttribute('transform',lay);x.setAttribute('transform',lay);paper.append(box);ink.append(x)
  const got=x.getComputedTextLength();if(got>w){x.setAttribute('textLength',w);x.setAttribute('lengthAdjust','spacingAndGlyphs')}}}
function overSay(g){const P=page.saying;if(!P)return
 P.forEach((q,i)=>{if(!q.text)return;const L=q.n.map(at).filter(Boolean);if(!L.length)return;const X=L.flatMap(l=>l.poly.map(p=>p[0])),Y=L.flatMap(l=>l.poly.map(p=>p[1])),a=Math.min(...X),b=Math.min(...Y),w=Math.max(...X)-a,h=Math.max(...Y)-b
  const f=document.createElementNS(NS_,'foreignObject');for(const[k,v]of Object.entries({x:a,y:b+h*.02,width:w,height:h*.96}))f.setAttribute(k,v)
  const d=document.createElement('div');d.className='oversay';d.dir='auto';d.textContent=q.text;f.append(d);g.append(f)
  let lo=8,hi=h/2;for(let k=0;k<9;k++){const m=(lo+hi)/2;d.style.fontSize=m+'px';d.scrollHeight>d.clientHeight+1?hi=m:lo=m}d.style.fontSize=lo+'px'})}
$('zt').onclick=()=>{overOn=!overOn;localStorage.setItem('over',overOn?'1':'0');over()}
