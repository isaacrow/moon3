// ---- light that follows: the marked lines on the photo, and the word being spoken
const SVGN='http://www.w3.org/2000/svg',svgEl=(t,a,...k)=>{const e=document.createElementNS(SVGN,t);for(const[x,v]of Object.entries(a))e.setAttribute(x,v);e.append(...k);return e}
// the course and the height of a written line, so that the light is a stroke of a broad pen and not a ragged box
function band(l){const X=l.poly.map(p=>p[0]),Y=l.poly.map(p=>p[1]),a=Math.min(...X),b=Math.max(...X);let c=l.base;if(!c||c.length<2)c=[[b,(Math.min(...Y)+Math.max(...Y))/2],[a,(Math.min(...Y)+Math.max(...Y))/2]]
 const at_=[];for(let i=1;i<8;i++){const x=a+(b-a)*i/8,ys=[];l.poly.forEach((p,j)=>{const q=l.poly[(j+1)%l.poly.length];if((p[0]-x)*(q[0]-x)<=0&&p[0]!==q[0])ys.push(p[1]+(q[1]-p[1])*(x-p[0])/(q[0]-p[0]))});if(ys.length>1)at_.push([Math.min(...ys),Math.max(...ys)])}
 const mid=v=>v.sort((p,q)=>p-q)[v.length>>1],h=at_.length?mid(at_.map(p=>p[1]-p[0])):Math.max(...Y)-Math.min(...Y),up=at_.length&&l.base?mid(at_.map((p,i)=>along(c,c[0][0]>c.at(-1)[0]?1-(i+1)/8:(i+1)/8)[1]-(p[0]+p[1])/2)):0
 return{d:c.map(p=>p[0]+','+(p[1]-up)).join(' '),h:Math.max(8,h*.86)}}
// lights lines on a picture: the page steps back, the lines stay bright. strong: the ones that matter most
let lights=0
function shine(svg,lines,strong){const old=svg.querySelector('g.lit');if(!lines.length){if(old){old.classList.add('off');setTimeout(()=>old.classList.contains('off')&&old.remove(),350)}return}
 const v=svg.viewBox.baseVal,id='hole'+(++lights),B=lines.map(l=>({...band(l),s:!strong||strong.has(l.n)})),line=(b,a)=>svgEl('polyline',{points:b.d,'stroke-width':b.h,...a})
 const g=svgEl('g',{class:'lit'+(old&&!old.classList.contains('off')?' on':'')},svgEl('mask',{id,maskUnits:'userSpaceOnUse',x:0,y:0,width:v.width,height:v.height},svgEl('rect',{width:v.width,height:v.height,fill:'#fff'}),...B.map(b=>line({...b,h:b.h*1.12},{class:'hole',stroke:b.s?'#000':'#555'}))),svgEl('rect',{class:'shade',width:v.width,height:v.height,mask:`url(#${id})`}),...B.flatMap(b=>[line(b,{class:'pen'+(b.s?'':' weak'),pathLength:1})]))
 old?.remove();svg.prepend(g);requestAnimationFrame(()=>g.classList.add('on'))}
// whatever marks a line anywhere in the app (class "on") is lit this way
{const svg=$('svg');let due=0,was='';const look_=()=>{due=0;const ns=[...svg.querySelectorAll('polygon.on')].map(e=>+e.dataset.n),key=(page?.key||page?.doc+'/'+page?.p)+':'+ns.join();if(key===was&&svg.querySelector('g.lit'))return;was=key;const L=(page?.lines||[]).filter(l=>l.poly&&ns.includes(l.n));shine(svg,L.length>14?[]:L)}
 new MutationObserver(m=>{if(!due&&m.some(x=>x.type==='childList'?[...x.addedNodes].some(n=>n.nodeName==='polygon'):x.target.nodeName==='polygon'))due=requestAnimationFrame(look_)}).observe(svg,{subtree:true,childList:true,attributes:true,attributeFilter:['class']})}
const plainText=t=>t.replace(/\s*\[[\d,،\s]+\]/g,'')
// ---- words that can be followed. Wraps every word of a text once
const bare=t=>t.normalize('NFKD').replace(/[\u0300-\u036f\u064b-\u065f\u0670\u0640]/g,'').replace(/[أإآٱ]/g,'ا').replace(/[^\p{L}\p{N}]/gu,'').toLowerCase()
function wordsIn(el){if(!el)return[];if(!el._w){const W=document.createTreeWalker(el,NodeFilter.SHOW_TEXT,{acceptNode:n=>n.parentElement.closest('.cite,small,button:not(.turn),.wd')?NodeFilter.FILTER_REJECT:NodeFilter.FILTER_ACCEPT}),T_=[];while(W.nextNode())T_.push(W.currentNode)
  for(const n of T_){const f=document.createDocumentFragment();for(const x of n.data.split(/(\s+)/))f.append(!x||/^\s+$/.test(x)?x:E('span',{class:'wd'},document.createTextNode(x)));n.replaceWith(f)}el._w=[...el.querySelectorAll('.wd')]}return el._w}
// which word on the screen belongs to each spoken one; what is not read (numbers of manuscripts) is stepped over
function pair(spoken,els){const N=els.map(e=>bare(e.textContent)),out=[];let j=0;for(const s of spoken){const t=bare(s);let hit=-1;for(let k=j;k<Math.min(N.length,j+14);k++)if(t&&N[k]&&(N[k]===t||(t.length>2&&N[k].length>2&&(N[k].startsWith(t)||t.startsWith(N[k])||N[k].endsWith(t))))){hit=k;break}if(hit>=0)j=hit+1;out.push(hit>=0?hit:Math.max(0,j-1))}return out}
