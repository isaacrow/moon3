const $=i=>document.getElementById(i),E=(t,a={},...k)=>{const e=document.createElement(t);for(const[x,v]of Object.entries(a))x.startsWith('on')?e[x]=v:v!=null&&e.setAttribute(x,SAID.has(x)?T(v):v);e.append(...k.map(x=>typeof x==='string'?T(x):x));return e}
const SAID=new Set(['title','placeholder','aria-label','alt'])
let page=null,sel=-1,z={k:1,x:0,y:0},tick,ctx=null,tab='text'
async function api(u,b){const r=await fetch(u,b?{method:'POST',body:JSON.stringify(b)}:{});const j=await r.json().catch(()=>({error:'The reader stopped. Start it again and reload.'}));if(!r.ok)throw Error(j.error);return j}
let st;function say(t){$('say').textContent=T(t);$('say').hidden=false;clearTimeout(st);st=setTimeout(()=>$('say').hidden=true,4500)}
const guard=f=>async(...a)=>{try{await f(...a)}catch(e){say(e.message)}}
const link=(k,n)=>'#'+encodeURIComponent(k)+(n!=null?'/'+n:'')
const open_=(k,n)=>{const h=link(k,n);location.hash===h?route():location.hash=h}
const calm=matchMedia('(prefers-reduced-motion:reduce)')
let shown=null
const only=w=>{const k=w+'|'+location.hash.split('/').slice(0,2).join('/');for(const i of['find','work','sheet'])$(i).hidden=i!==w;if(k!==shown){shown=k;const e=$(w);e.classList.remove('enter');void e.offsetWidth;e.classList.add('enter');if(w!=='work')e.scrollTop=0}$('s').classList.toggle('away',w==='find'&&!$('q').value.trim())}
$('find').addEventListener('animationend',e=>e.target===$('find')&&e.target.classList.remove('enter'));for(const i of['sheet','work'])$(i).addEventListener('animationend',e=>e.target===$(i)&&e.target.classList.remove('enter'))
const rise=(box,sel)=>{box.classList.add('rise');[...box.children].forEach((c,i)=>c.style.setProperty('--i',i));setTimeout(()=>box.classList.remove('rise'),1300);return box}
// a manuscript grows out of its card
function leaf(img,go){if(!document.startViewTransition||calm.matches||!img)return go();img.style.viewTransitionName='leaf';const t=document.startViewTransition(()=>{img.style.viewTransitionName='';go();$('view').style.viewTransitionName='leaf'});t.finished.catch(()=>{}).finally(()=>$('view').style.viewTransitionName='')}
// one light follows the pointer over the black keys
addEventListener('pointermove',e=>{const b=e.target.closest?.('.main');if(b){const r=b.getBoundingClientRect();b.style.setProperty('--mx',e.clientX-r.left+'px');b.style.setProperty('--my',e.clientY-r.top+'px')}},{passive:true})
const at=n=>page?.lines.find(l=>l.n===n),after=n=>{const i=page.lines.findIndex(l=>l.n===n);return page.lines[Math.min(i+1,page.lines.length-1)].n}
const SCRIPTS=[['','Any script'],['naskh','Naskh'],['nastaliq','Nastaliq'],['ruqah','Ruqah'],['thuluth','Thuluth']]
const HAS=[['','Everything'],['stamp','With a stamp'],['red','With red ink'],['decoration','With decoration'],['book','Printed text known'],['corrected','With corrections'],['verse','With a Quran verse'],['saying','With a hadith'],['date','With a date'],['note','With notes by copyists or owners']]
const jump=k=>{if(location.hash!==link(k))history.pushState(null,'',link(k));route()}
let sift={script:'',has:''},asked=0
const choose=(o,k,label)=>{const s=E('select',{'aria-label':label,onchange:e=>{sift[k]=e.target.value;find()}},...o.map(([v,t])=>E('option',{value:v},t)));s.value=sift[k];return s}
const card=(b,extra)=>E('button',{class:'book',onclick:e=>leaf(e.currentTarget.querySelector('img'),()=>jump(b.key))},E('img',{src:'/thumb?key='+encodeURIComponent(b.key),loading:'lazy',alt:''}),E('div',{},E('b',{},b.title||b.call),E('span',{},b.author),E('span',{},b.call),...(extra?[E('span',{},extra)]:[])))
const find=guard(async()=>{
 only('find');const q=$('q').value.trim(),me=++asked,r=await api('/api/search?'+new URLSearchParams({q,...sift})),f=$('find');if(me!==asked||location.hash.slice(1))return;clearTimeout(beam);const home=!q&&!sift.script&&!sift.has;f.replaceChildren(...(home?[hero(r.total,r.read)]:[]))
 f.append(E('div',{class:'sift'},choose(SCRIPTS,'script','Script'),choose(HAS,'has','Show'),E('span',{},q?`${r.pages.toLocaleString()} ${r.pages===1?'page has':'pages have'} these words, ${r.total.toLocaleString()} by title`:`${r.total.toLocaleString()} pages`)))
 if(r.lines.length)f.append(E('h2',{},'Found inside the pages'),...r.lines.map(l=>E('button',{class:'hit',onclick:()=>open_(l.key,l.n)},l.text,E('small',{},l.title+(l.off?` (${l.off===1?'1 letter differs':l.off+' letters differ'})`:'')))))
 if(r.recent?.length)f.append(...fresh_(r.recent))
 if(r.books.length)f.append(E('h2',{},q?'Manuscripts':'Your manuscripts'),rise(E('div',{class:'books'},...r.books.map(b=>card(b)))))
 if(!r.lines.length&&!r.books.length)f.append(E('p',{class:'wait'},'Nothing matches. Try fewer words, or a part of the title.'))})
let beam=0
// files the person added, one card each; the finished ones first
let allFresh=false
const fresh_=L=>{const row=E('div',{class:'books'}),one=f=>{const done=f.read>=f.pages;return E('button',{class:'book'+(done?'':' half'),onclick:e=>leaf(e.currentTarget.querySelector('img'),()=>jump(f.key))},E('img',{src:'/thumb?key='+encodeURIComponent(f.key),loading:'lazy',alt:''}),E('div',{},E('b',{},document.createTextNode(f.name)),E('span',{},`${f.pages.toLocaleString()} ${f.pages===1?'page':'pages'}`),...(done?[]:[E('span',{class:'going'},`${f.read.toLocaleString()} of ${f.pages.toLocaleString()} read`)])))}
 const more=E('button',{class:'plain',onclick:()=>{allFresh=true;fill()}},'Show all'),fill=()=>{row.replaceChildren(...L.slice(0,allFresh?1e4:10).map(one));more.hidden=allFresh||L.length<=10};fill();return[E('h2',{},'Recently added'),rise(row),more]}
const hero=(n,read_)=>{const i=E('input',{type:'text','aria-label':'Search the collection',placeholder:'A title, an author, or words written on a page',dir:'auto'}),box=E('div',{})
 lens(box);return E('div',{class:'hero'},E('h1',{},'Search inside every manuscript'),E('p',{},read_&&read_<n?`${read_.toLocaleString()} of ${n.toLocaleString()} pages have been read letter by letter on this computer. Misread letters are forgiven.`:`${n.toLocaleString()} pages, read letter by letter on this computer. Misread letters are forgiven.`),
 E('form',{class:'seek glass',onsubmit:e=>{e.preventDefault();$('q').value=i.value;find()}},i,E('button',{class:'main'},'Search')),
 E('div',{class:'quick'},...[['script','nastaliq','Nastaliq'],['script','ruqah','Ruqah'],['has','stamp','With a stamp'],['has','decoration','With decoration'],['has','book','Printed text known']].map(([k,v,l])=>E('button',{onclick:()=>{sift[k]=v;find()}},l))),box)}
// a glass lens passes over a real line and its words appear as they are read
async function lens(box){let L;try{L=(await api('/api/showcase')).lines}catch{return}let i=0
 const play=()=>{if(!box.isConnected||!L.length)return;if(document.hidden||$('find').hidden){beam=setTimeout(play,1500);return}
  const l=L[i++%L.length],im=E('img',{src:`/strip?key=${encodeURIComponent(l.key)}&n=${l.n}`,alt:l.text}),g=E('i',{'aria-hidden':'true'}),strip=E('div',{class:'strip'},im,g),W=words(l),sp=W.map(w=>E('span',{},...w.c.map(c=>c[0]))),b=E('button',{class:'lens',title:'Open this page',onclick:()=>open_(l.key,l.n)},strip,E('p',{},...sp),E('small',{},l.title))
  im.onload=()=>{box.replaceChildren(b);if(calm.matches){g.remove();return}strip.style.setProperty('--paper',l.paper||'#d9d6cf');strip.style.height=Math.min(104,im.clientHeight||104)+'px';const w=im.clientWidth,o=(strip.clientWidth-w)/2,T=Math.min(7000,2200+W.length*420)
   g.animate([{transform:`translateX(${o+w-40}px)`,opacity:0},{opacity:1,offset:.05},{opacity:1,offset:.95},{transform:`translateX(${o-90}px)`,opacity:0}],{duration:T,fill:'both',easing:'linear'})
   sp.forEach((s,k)=>s.animate([{opacity:0,transform:'translateY(8px)',filter:'blur(5px)'},{opacity:1,transform:'none',filter:'none'}],{duration:480,delay:T*(.04+(1-(W[k].a+W[k].b)/2)*.9),fill:'both',easing:'cubic-bezier(.2,.8,.2,1)'}))
   beam=setTimeout(play,T+3400)};im.onerror=()=>{beam=setTimeout(play,300)}};play()}
const letters=n=>n?` (${n===1?'1 letter differs':n+' letters differ'})`:''
const bookHit=l=>E('a',{class:'hit',href:`#/book/${l.doc}/${l.p}/${l.n}`},l.text,E('small',{},`${l.title}, page ${l.p}${letters(l.off)}`))
function picture(full,small){const p=$('pic'),i=new Image();if(small){p.src=small;p.classList.add('soft');if(!page){const v=$('view').getBoundingClientRect();const f=()=>{if(!page&&p.naturalWidth){const k=Math.min(v.width/p.naturalWidth,v.height/p.naturalHeight);$('stage').style.width=p.naturalWidth+'px';z.k=k;z.x=(v.width-p.naturalWidth*k)/2;z.y=(v.height-p.naturalHeight*k)/2;paint()}};p.complete?f():p.onload=f}}else p.classList.remove('soft')
 p.dataset.want=full;i.onload=()=>{if(p.dataset.want===full){p.onload=null;p.src=full;p.classList.remove('soft')}};i.src=full}
const show=guard(async(k,n)=>{
 only('work');page=null;sel=-1;ctx=null;tab='text';$('svg').replaceChildren();picture('/image?key='+encodeURIComponent(k),'/thumb?key='+encodeURIComponent(k))
 $('text').replaceChildren(E('p',{class:'wait busy'},'Reading the page…'))
 const p=await api('/api/read?key='+encodeURIComponent(k));if(decodeURIComponent(location.hash.slice(1).split('/')[0])!==k)return
 page=p;$('stage').style.width=p.size[0]+'px';const s=$('svg');s.setAttribute('viewBox',`0 0 ${p.size[0]} ${p.size[1]}`)
 const N='http://www.w3.org/2000/svg';stopPen();for(const l of p.lines){const g=document.createElementNS(N,'polygon');g.setAttribute('points',l.poly.map(a=>a.join()).join(' '));g.dataset.n=l.n;s.append(g)}
 for(const o of p.objects.filter(o=>o.kind!=='red ink')){const g=document.createElementNS(N,'rect'),[a,b,c,d]=o.box;for(const[x,v]of Object.entries({x:a,y:b,width:c-a,height:d-b,class:'obj '+o.kind}))g.setAttribute(x,v);const t=document.createElementNS(N,'title');t.textContent=T(o.kind==='stamp'?'Stamp or seal':'Painted decoration');g.append(t);s.append(g)}
 const m=document.createElementNS(N,'polyline');m.id='mark';s.append(m);fit();draw();if(n!=null){const ns=/[-+]/.test(n)?n.includes('-')?p.lines.filter(l=>l.n>=+n.split('-')[0]&&l.n<=+n.split('-')[1]&&(l.fixed||l.text)).map(l=>l.n):n.split('+').map(Number):0;if(ns)hold(ns,true);else pick(+n,true)}
 const c=await api('/api/context?key='+encodeURIComponent(k));if(page===p){ctx=c;if(!document.querySelector('.edit'))draw();else tabs()}
 const mb=await api('/api/mybooks?key='+encodeURIComponent(k));if(page===p&&ctx){ctx.mine=mb.books;if(tab==='near')draw();else tabs()}})
const HAND={naskh:'Naskh',nastaliq:'Nastaliq',ruqah:'Ruqah',thuluth:'Thuluth'}
const objectsOf=()=>page.objects.filter(o=>o.kind!=='red ink')
function draw(){const t=$('text'),p=page
 t.replaceChildren(E('h1',{},p.title||p.call),E('div',{class:'who'},[p.author,p.date].filter(Boolean).join(' ')),E('div',{class:'tabs',role:'tablist',id:'tabs'}),E('div',{id:'pane'}));tabs();({text:drawText,book:drawBook,notes:drawNotes,near:drawNear,look:drawLook,hand:drawHand,say:drawSay,found:drawFound,wise:drawWise})[tab]($('pane'));over()}
function tabs(){const n=ctx||{},T=[['text','Text'],['wise','Analysis'],['say','Translation'],['found','Found'],['book','Printed book',n.books?.length],['notes','Catalogue'],['near','Related',n.same&&(n.same.length+n.work.length+n.copied.length+n.hands.length+(n.mine?.length||0))],['hand','Teach'],['look','Ask']]
 $('tabs').replaceChildren(...T.map(([k,l,c])=>E('button',{role:'tab','aria-selected':String(tab===k),onclick:()=>{if(tab===k)return;tab=k;draw();$('pane').classList.add('turned')}},l,...(c?[' ',E('small',{},c)]:[]))));const b=$('tabs').querySelector('[aria-selected=true]'),k=E('i',{class:'tabpill','aria-hidden':'true'}),r=[b.offsetLeft,b.offsetTop,b.offsetWidth,b.offsetHeight],o=tabs.was;Object.assign(k.style,{left:r[0]+'px',top:r[1]+'px',width:r[2]+'px',height:r[3]+'px'});$('tabs').prepend(k);if(o&&o.join()!==r.join()&&!calm.matches)k.animate([{left:o[0]+'px',top:o[1]+'px',width:o[2]+'px',height:o[3]+'px'},{left:r[0]+'px',top:r[1]+'px',width:r[2]+'px',height:r[3]+'px'}],{duration:420,easing:'cubic-bezier(.34,1.3,.5,1)'});tabs.was=r}
const save_=k=>E('a',{href:`/export?key=${encodeURIComponent(page.key)}&kind=${k[0]}`,download:''},k[1])
function drawText(t){const p=page
 t.append(E('p',{class:'note'},[p.hand&&`Script looks like ${HAND[p.hand.script]} (${Math.round(p.hand.sure*100)}% sure).`,p.script&&`The catalogue says ${HAND[p.script]}.`].filter(Boolean).join(' ')),
 E('p',{class:'note'},`Read by ${p.model}. `,...(p.both?[E('span',{},'Read by both readers together, with every word checked against the printed books. ')]:p.careful?[E('span',{},'Read carefully, in several widths. ')]:[E('button',{class:'plain',onclick:guard(async e=>{const b=e.currentTarget;b.disabled=true;b.textContent=T('Reading carefully…');try{await api('/api/careful',{key:p.key});say('Read again carefully');if(decodeURIComponent(location.hash.slice(1).split('/')[0])===p.key)route()}finally{b.disabled=false;b.textContent=T('Read it again carefully')}})},'Read it again carefully'),' ']),E('button',{class:'plain',onclick:()=>bothReaders()},'See both readers'),' ',E('i',{},'Red letters'),' are uncertain. Click a word to correct it, split it or join it, or click beside a line to type the whole line.'+(p.heldback?' This manuscript is kept back to test the reader, so corrections here improve the test and are not used for teaching.':'')))
 if(p.mended?.length)t.append(E('details',{class:'mended_'},E('summary',{},document.createTextNode(T('Words mended')+' '+p.mended.length)),E('p',{class:'note'},'The letters read made no word, or a word that does not fit here. The new word is close in letters and the ink bears it. Press one to compare it with the photo.'),E('div',{},...p.mended.map(([n,a,b])=>E('button',{class:'plain',dir:'rtl',onclick:()=>goto_([n])},E('s',{},document.createTextNode(a)),document.createTextNode(' '),E('b',{},document.createTextNode(b)))))))
 const ob=objectsOf(),rub=new Set(p.objects.filter(o=>o.kind==='red ink').map(o=>o.line))
 if(ob.length)t.append(E('div',{class:'obs'},...ob.map(o=>E('button',{onclick:()=>look({poly:[[o.box[0],o.box[1]],[o.box[2],o.box[3]]]},.35)},o.kind==='stamp'?'Stamp or seal':'Decoration'))))
 if(rub.size)t.append(E('p',{class:'note'},`${rub.size} ${rub.size===1?'line has':'lines have'} red ink; ${rub.size===1?'its number is':'their numbers are'} marked red.`))
 if(p.lines.some(l=>l.fixed||l.text))t.append(...pageVoice(p))
 t.append(tipBar(t))
 if(!p.lines.length)t.append(E('p',{class:'wait'},'No writing was found on this page.'))
 const beside=p.lines.findIndex(l=>l.kind==='margin'&&(l.fixed||l.text));p.lines.forEach((l,at_)=>{if(at_===beside)t.append(E('h3',{class:'beside'},'In the margin'));const b=E('p',{});drawWords(l,b)
  if(!l.fixed&&!l.text)b.append(E('span',{class:'note'},'unreadable'))
  t.append(E('div',{class:'ln'+(l.fixed?l.part?' half_':' done':'')+(!l.fixed&&!l.text?' mute':'')+(rub.has(l.n)?' rub':'')+(l.kind==='heading'?' head_':''),id:'l'+l.n,onclick:e=>{if(e.target.closest('.edit,.wbox'))return;const w=e.target.closest('.w');if(p.beingRead?.())return p.readFrom(l.n,w?+w.dataset.i:0);if(w)wordBox(l,+w.dataset.i);else pick(l.n)}},E('em',{},at_+1),b,...(l.fixed||l.text?[E('button',{class:'ear_',title:'Read from here','aria-label':'Read from here',onclick:e=>{e.stopPropagation();p.readFrom(l.n)}},S(ICO.ear))]:[])))});if(p.held)hold(p.held)
 const mute=p.lines.filter(l=>!l.fixed&&!l.text).length;if(mute&&!t.classList.contains('unfold'))t.append(E('div',{class:'row'},E('button',{class:'fold',onclick:e=>{t.classList.add('unfold');e.target.remove()}},`Show ${mute} ${mute===1?'mark':'marks'} that could not be read`)))
 if(p.hidden?.length)t.append(E('p',{class:'note'},`${p.hidden.length} ${p.hidden.length===1?'line is':'lines are'} hidden as “not writing”. `,E('button',{onclick:guard(async()=>{for(const n of p.hidden)await api('/api/hide',{key:p.key,n,hidden:false});route()})},'Show again')))
 if(p.lines.length)t.append(E('p',{class:'note'},'Save this page as ',save_(['docx','Word']),', ',save_(['txt','plain text']),' or ',save_(['xml','PAGE XML']),' (for Transkribus and eScriptorium).'))}
function drawBook(t){if(!ctx)return t.append(E('p',{class:'wait'},'Looking…'));if(!ctx.books.length)return t.append(E('p',{class:'wait'},'This page was not found in the typed books. It may be a rarer work, or too hard to read so far.'))
 t.append(E('p',{class:'note'},'These typed books contain the same words. The match is made by the computer and can be wrong, and the printed edition may differ from your manuscript.'))
 for(const b of ctx.books){t.append(E('div',{class:'bk'},E('b',{},b.title),E('span',{},b.author+(+b.died?`، ت ${+b.died} هـ`:'')),E('small',{},`Covers ${Math.round(b.share*100)}% of this page; ${Math.round(b.err*100)}% of those letters differ from the reading.`)))}
 const b=ctx.books[0];t.append(E('h3',{},'Reading and printed text'));for(const l of page.lines)if(b.lines[l.n])t.append(E('div',{class:'ln',onclick:()=>{tab='text';draw();pick(l.n,true)}},E('em',{},l.n+1),E('div',{},E('p',{},l.fixed||l.text),E('div',{class:'printed'},b.lines[l.n]))))}
function drawNotes(t){if(!ctx)return t.append(E('p',{class:'wait'},'Looking…'));if(!ctx.details.length)return t.append(E('p',{class:'wait'},'This picture has no catalogue record.'))
 t.append(E('dl',{},...ctx.details.flatMap(([k,v])=>[E('dt',{},k),...v.map(x=>E('dd',{},x))])))}
const pairOf=(b,extra,both)=>both?E('div',{class:'pair_'},card(b,extra),E('button',{class:'cmp',onclick:()=>compare(b)},'Compare word by word')):card(b,extra)
function drawNear(t){if(!ctx)return t.append(E('p',{class:'wait'},'Looking…'));if(!ctx.same.length&&!ctx.hands.length&&!ctx.copied.length&&!ctx.mine?.length&&!ctx.work.length)return t.append(E('p',{class:'wait'},'No related manuscripts were found for this page.'))
 if(ctx.work.length)t.append(E('h3',{},'Other copies of this work'),...ctx.work.map(b=>pairOf(b,b.why==='text'?'The text matches':'Same title in the catalogue',b.why==='text')))
 if(ctx.mine?.length)t.append(E('h3',{},'The same passage in your books'),...ctx.mine.map(bookHit))
 if(ctx.copied.length)t.append(E('h3',{},'Same copyist in the catalogue'),E('p',{class:'who'},ctx.copyist),...ctx.copied.map(b=>card(b)))
 if(ctx.same.length)t.append(E('h3',{},'Same passage'),...ctx.same.map(b=>pairOf(b,null,true)))
 if(ctx.hands.length)t.append(E('h3',{},'Similar handwriting'),E('p',{class:'note'},'A hint, not proof that one person wrote them.'),...ctx.hands.map(b=>card(b)))}
// join neighbours with the same certainty so Arabic letters keep their joined shapes
function words(l){const o=[];let w=[];for(const c of[...l.chars,[' ']]){if(c[0]===' '){if(w.length)o.push(w);w=[]}else w.push(c)}
 return o.map(w=>{const m=[];for(const c of w){const q=m.at(-1);if(q&&(q[3]<.6)===(c[3]<.6))q[0]+=c[0];else m.push([...c])}return{c:m,a:Math.min(...w.map(c=>c[1])),b:Math.max(...w.map(c=>c[2]))}})}
function along(b,f){let d=0;const s=b.slice(1).map((p,i)=>Math.hypot(p[0]-b[i][0],p[1]-b[i][1])),T=s.reduce((a,c)=>a+c,0)*f;for(let i=0;i<s.length;i++){if(d+s[i]>=T||i==s.length-1){const r=s[i]?(T-d)/s[i]:0;return[b[i][0]+(b[i+1][0]-b[i][0])*r,b[i][1]+(b[i+1][1]-b[i][1])*r]}d+=s[i]}}
function mark(l,a,b){const m=$('mark');if(!m)return;if(!l)return m.setAttribute('points','');const ys=l.poly.map(p=>p[1]),h=Math.min(Math.max(...ys)-Math.min(...ys),page.size[1]/12);m.setAttribute('stroke-width',h*.8);
 m.setAttribute('points',[0,.25,.5,.75,1].map(t=>{const p=along(l.base,a+(b-a)*t);return p[0]+','+(p[1]-h*.18)}).join(' '))}
// lines someone was sent to: lit on the photo and in the text, without opening them for typing
function hold(ns,go){page.held=ns;const L=page.lines.filter(l=>ns.includes(l.n));document.querySelectorAll('.ln.on,polygon.on').forEach(e=>e.classList.remove('on'));for(const l of L){$('l'+l.n)?.classList.add('on');document.querySelector(`polygon[data-n="${l.n}"]`)?.classList.add('on')}if(go&&L.length){look({poly:L.flatMap(l=>l.poly)},.94);$('l'+L[0].n)?.scrollIntoView({block:'center'})}}
function pick(n,go){if(!at(n))return;page.held=null;if(page.book)return markBook(n);if(tab!=='text'){tab='text';draw()}document.querySelectorAll('.edit,.wbox').forEach(e=>e.remove());LENS?.hide();document.querySelectorAll('.on').forEach(e=>e.classList.remove('on'));sel=n
 if(!at(n).fixed&&!at(n).text)$('pane').classList.add('unfold');const l=at(n),r=$('l'+n);r.classList.add('on');document.querySelector(`polygon[data-n="${n}"]`).classList.add('on')
 const i=E('input',{'aria-label':'Text of line '+(n+1),dir:'rtl'});i.value=l.fixed||l.text
 const save=guard(async()=>{const t=i.value.trim();if(!t)return say('Type the text of this line first.');const got=await api('/api/correct',{key:page.key,n,text:t});Object.assign(l,{tips:null},got.line);freshTips();page.lessons=(page.lessons||0)+1;const y=$('text').scrollTop;draw();$('text').scrollTop=y;$('l'+n).classList.add('fresh');say('Saved. The reader will learn from this line.');pick(after(n),true)})
 i.onkeydown=e=>{if(e.key==='Enter')save();if(e.key==='Escape'){e.stopPropagation();i.closest('.edit').remove()}}
 r.append(E('div',{class:'edit'},i,E('div',{},E('button',{class:'main',onclick:save},'Save line'),...(l.fixed?[E('button',{onclick:guard(async e=>{e.stopPropagation();await api('/api/undo',{key:page.key,n});l.fixed=null;l.part=false;draw();freshTips();say('Correction taken back')})},'Take back')]:[]),E('button',{onclick:e=>{e.stopPropagation();r.querySelector('.edit').remove()}},'Close'),E('button',{title:'A stain, a frame or show-through that was taken for writing',onclick:guard(async e=>{e.stopPropagation();await api('/api/hide',{key:page.key,n});page.lines=page.lines.filter(x=>x!==l);(page.hidden??=[]).push(n);document.querySelector(`polygon[data-n="${n}"]`)?.remove();draw();say('Hidden. You can bring it back below the text.')})},'Not writing'))))
 // tap a doubtful word to see what else it could be
 const T=E('div',{class:'try'}),fill=()=>{const w=i.value.trim().split(/\s+/),low=l.fixed?[]:words(l).map((x,k)=>x.c.some(c=>c[3]<.6)?k:-1).filter(k=>k>=0&&k<w.length).slice(0,6);T.replaceChildren(...(low.length?[E('span',{},'Doubtful words:'),...low.map(k=>E('button',{class:'pick',onclick:guard(async e=>{e.stopPropagation();const b=e.currentTarget;b.disabled=true;let c;try{c=(await api(`/api/choices?key=${encodeURIComponent(page.key)}&n=${n}&i=${k}`)).choices}finally{b.disabled=false}
  T.replaceChildren(E('span',{},'It could be:'),...c.map(o=>E('button',{class:'pick',onclick:e=>{e.stopPropagation();const v=i.value.trim().split(/\s+/);v[k]=o;i.value=v.join(' ');fill();i.focus()}},o)),E('button',{onclick:e=>{e.stopPropagation();fill()}},'Back'))})},w[k]))]:[]))};fill();r.querySelector('.edit').append(T)
 const pr=ctx?.books[0]?.lines[n];if(pr&&pr!==i.value)r.querySelector('.edit').append(E('button',{class:'hint',title:'Copy the printed words into the box, then check them against the picture',onclick:e=>{e.stopPropagation();i.value=pr;i.focus()}},'Printed: '+pr))
 i.focus({preventScroll:true});r.scrollIntoView({block:'nearest'});if(go)r.scrollIntoView({block:'center'});look(l)}
function look(l,part=.92){const v=$('view').getBoundingClientRect(),x=l.poly.map(p=>p[0]),y=l.poly.map(p=>p[1]),a=Math.min(...x),b=Math.max(...x),c=(Math.min(...y)+Math.max(...y))/2;z.k=Math.min(v.width*part/(b-a),2.2);z.x=v.width/2-(a+b)/2*z.k;z.y=v.height/2-c*z.k;glide();paint()}
let gl;function glide(){$('stage').classList.add('glide');clearTimeout(gl);gl=setTimeout(()=>$('stage').classList.remove('glide'),520)}
function paint(){$('stage').style.transform=`translate(${z.x}px,${z.y}px) scale(${z.k})`}
function fit(){const v=$('view').getBoundingClientRect();z.k=Math.min(v.width/page.size[0],v.height/page.size[1]);z.x=(v.width-page.size[0]*z.k)/2;z.y=(v.height-page.size[1]*z.k)/2;paint()}
function zoom(f,x,y){const v=$('view').getBoundingClientRect();x??=v.width/2;y??=v.height/2;const k=Math.min(8,Math.max(.05,z.k*f));z.x=x-(x-z.x)*k/z.k;z.y=y-(y-z.y)*k/z.k;z.k=k;paint()}
$('view').addEventListener('wheel',e=>{e.preventDefault();const v=$('view').getBoundingClientRect();zoom(Math.exp(-e.deltaY*.0015),e.clientX-v.left,e.clientY-v.top)},{passive:false})
let dr=null;$('view').onpointerdown=e=>{if(e.target.closest('button'))return;$('stage').classList.remove('glide');dr={x:e.clientX,y:e.clientY,ox:z.x,oy:z.y,m:0,n:e.target.dataset?.n};$('view').setPointerCapture(e.pointerId);$('view').classList.add('drag')}
$('view').onpointermove=e=>{if(!dr)return;const a=e.clientX-dr.x,b=e.clientY-dr.y;dr.m=Math.max(dr.m,Math.hypot(a,b));z.x=dr.ox+a;z.y=dr.oy+b;paint()}
$('view').onpointerup=e=>{$('view').classList.remove('drag');if(dr&&dr.m<5){if(pen)penAt(dr);else if(MAP)MAP.tap(e);else if(dr.n!=null)pick(+dr.n)}dr=null}
$('zi').onclick=()=>{glide();zoom(1.4)};$('zo').onclick=()=>{glide();zoom(1/1.4)};$('zf').onclick=()=>{if(MAP)return MAP.room();if(page){glide();fit()}}
addEventListener('resize',()=>page&&!$('work').hidden&&(MAP?MAP.room():fit()))
$('zs').onclick=()=>$('zs').setAttribute('aria-pressed',String($('view').classList.toggle('pic-strong')))
$('s').onsubmit=e=>{e.preventDefault();location.hash?location.hash='':find()}
addEventListener('keydown',e=>{if(e.key==='/'&&!/INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName)){e.preventDefault();(document.querySelector('.seek input')?.offsetParent&&!$('find').hidden?document.querySelector('.seek input'):$('q')).focus()}})

// ---- books
const KEEP={kind:'',q:''}
const books=guard(async()=>{only('sheet');const s=$('sheet'),list=E('div',{}),box=E('input',{type:'search','aria-label':'Find a book by title',placeholder:'Find a book by title',dir:'auto'}),sel_=E('select',{'aria-label':'Kind'});box.value=KEEP.q
 const inside=E('input',{type:'search','aria-label':'Find words inside the books',placeholder:'Find words inside the books',dir:'auto'}),got=E('div',{})
 const look_=guard(async()=>{const q=KEEP.words=inside.value.trim();if(!q)return got.replaceChildren();got.replaceChildren(E('p',{class:'wait busy'},'Looking through the books…'));const r=await api('/api/inside?'+new URLSearchParams({q}));if(KEEP.words===q)got.replaceChildren(E('h3',{},r.lines.length?`Words found on ${r.pages.toLocaleString()} book ${r.pages===1?'page':'pages'}`:'These words were not found in the books.'),...r.lines.map(bookHit))})
 inside.value=KEEP.words||'';if(inside.value)look_()
 s.replaceChildren(E('h2',{},'Books, journals and cuttings'),E('div',{class:'sift'},sel_,box),E('form',{class:'sift',onsubmit:e=>{e.preventDefault();look_()}},inside,E('button',{},'Search'),E('a',{class:'aslink',href:'#/ask/books'},'Ask these books')),got,list);let me=0
 const load=guard(async()=>{const m=++me,r=await api('/api/library?'+new URLSearchParams(KEEP));if(m!==me)return
  const all=r.kinds.reduce((a,k)=>a+k[2],0);sel_.replaceChildren(E('option',{value:''},`Everything (${all.toLocaleString()})`),...r.kinds.map(([k,l,n])=>E('option',{value:k},`${l} (${n.toLocaleString()})`)));sel_.value=KEEP.kind
  list.replaceChildren(rise(E('div',{class:'shelf'},...r.docs.map(d=>E('a',{href:`#/book/${d.id}/1`},E('img',{src:`/bookimage?doc=${d.id}&w=150`,loading:'lazy',alt:''}),E('b',{},d.title),E('small',{},d.pages===1?(d.read?'1 page':'Not read yet'):`${d.pages.toLocaleString()} pages${d.read<d.pages*.98?`, ${d.read?d.read.toLocaleString()+' read':'not read yet'}`:''}`))))),
   r.docs.length<r.total?E('p',{class:'note'},`Showing ${r.docs.length} of ${r.total.toLocaleString()}. Type part of a title to find the rest.`):r.total?'':E('p',{class:'wait'},'No title matches. Try one word of it.'))})
 let w;box.oninput=()=>{KEEP.q=box.value.trim();clearTimeout(w);w=setTimeout(load,250)};sel_.onchange=()=>{KEEP.kind=sel_.value;load()};load()})
const showBook=guard(async(doc,p,n)=>{only('work');page=null;ctx=null;$('svg').replaceChildren();stopPen();picture(`/bookimage?doc=${doc}&p=${p}`);$('text').replaceChildren(E('p',{class:'wait busy'},'Opening the page…'))
 const here=location.hash,r=await api(`/api/page?doc=${doc}&p=${p}`);if(location.hash!==here)return
 page=r;$('stage').style.width=r.size[0]+'px';const s=$('svg'),N='http://www.w3.org/2000/svg';s.setAttribute('viewBox',`0 0 ${r.size[0]} ${r.size[1]}`)
 for(const l of r.lines)if(l.poly){const g=document.createElementNS(N,'polygon');g.setAttribute('points',l.poly.map(a=>a.join()).join(' '));g.dataset.n=l.n;s.append(g)}
 const go=E('input',{type:'number',min:1,max:r.pages,'aria-label':'Page number'});go.value=r.p;go.onchange=()=>{const v=Math.min(r.pages,Math.max(1,+go.value||1));location.hash=`#/book/${doc}/${v}`}
 const t=$('text'),near=E('div',{}),to=v=>E('button',{onclick:()=>location.hash=`#/book/${doc}/${v}`,...(v<1||v>r.pages?{disabled:''}:{})},v<r.p?'Previous page':'Next page')
 t.replaceChildren(E('h1',{},r.title),E('div',{class:'row'},to(r.p-1),E('span',{},'Page '),go,E('span',{},`of ${r.pages.toLocaleString()}`),to(r.p+1)),near)
 if(!r.lines.length)t.append(E('p',{class:'wait'},'This page has not been read yet, so its words cannot be searched.'))
 else{if(r.q!=null&&r.q<.7)t.append(E('p',{class:'note'},`This page was read poorly: only ${Math.round(r.q*100)}% of its longer words are known words. Check the picture.`))
  for(const l of r.lines)t.append(E('div',{class:'ln',id:'l'+l.n,onclick:()=>markBook(l.n,true)},E('em',{},l.n+1),E('p',{},l.text)))}
 t.append(E('h3',{},'Ask about this picture'),looker({doc:+doc,p:+p}));fit();if(n!=null){const[a,b]=String(n).split('-');markBook(+a,false,b?+b:+a+1)}
 const m=await api(`/api/manuscripts?doc=${doc}&p=${p}`);if(page===r&&m.pages.length)near.append(E('h3',{},'The same passage in your manuscripts'),...m.pages.map(b=>E('a',{class:'hit',href:link(b.key)},b.text,E('small',{},b.title||b.call))))})
function markBook(n,zoomed,end=n+1){document.querySelectorAll('.on').forEach(e=>e.classList.remove('on'));let first;for(let i=n;i<end;i++){document.querySelector(`polygon[data-n="${i}"]`)?.classList.add('on');const r=$('l'+i);r?.classList.add('on');first??=r}
 first?.scrollIntoView({block:'center'});if(zoomed&&page.lines[n]?.poly)look(page.lines[n])}
// ---- questions
async function events(u,b,f,signal){const r=await fetch(u,{method:'POST',body:JSON.stringify(b),signal});if(!r.ok)throw Error((await r.json()).error);const d=r.body.getReader(),t=new TextDecoder();let s='';for(;;){const{done,value}=await d.read();if(done)break;s+=t.decode(value,{stream:true});const l=s.split('\n');s=l.pop();for(const x of l)if(x){const e=JSON.parse(x);if(e.error&&!e.done&&!('done' in e))throw Error(e.error);f(e)}}}
function looker(where){const i=E('input',{type:'text','aria-label':'Your question about the picture',placeholder:'What is drawn on this page?',dir:'auto'}),o=E('p',{class:'said',dir:'auto'}),b=E('button',{class:'main'},'Ask'),f=E('form',{class:'askbar'},i,b)
 f.onsubmit=guard(async e=>{e.preventDefault();b.disabled=true;o.textContent=T('Looking at the picture…');let s='';try{await events('/api/picture',{...where,q:i.value},x=>{if(x.piece){s+=x.piece;o.textContent=s}})}catch(x){o.textContent=T(x.message)}finally{b.disabled=false}})
 return E('div',{},f,o,E('p',{class:'note'},'A picture model on this computer answers. It can be wrong, above all about words and dates.'))}
function drawLook(t){t.append(E('p',{class:'note'},'Ask about the layout, the script, a drawing, a stamp or damage.'),looker({key:page.key}))}
// ---- stamps
const stamps=guard(async()=>{only('sheet');const s=$('sheet');s.replaceChildren(E('p',{class:'wait busy'},'Gathering the stamps…'));const all=(await api('/api/stamps')).stamps;if(location.hash!=='#/stamps')return
 const by=new Map();for(const x of all){const g=x.group??'one';by.has(g)?by.get(g).push(x):by.set(g,[x])}
 const one=by.get('one')||[];by.delete('one');const groups=[...by.values()].sort((a,b)=>b.length-a.length)
 const seal=x=>{const d=E('div',{class:'seal'},E('a',{href:link(x.key)},E('img',{src:`/patch?key=${encodeURIComponent(x.key)}&box=${x.box.join()}`,loading:'lazy',alt:'Stamp in '+x.call}),E('span',{},x.call)),E('button',{onclick:guard(async()=>{await api('/api/verdict',{key:x.key,box:x.box,kind:'none'});d.classList.add('gone');setTimeout(()=>d.remove(),260);say('Removed. The finder will learn from this.')})},'Not a stamp'));return d}
 s.replaceChildren(E('h2',{},'Stamps and seals'),E('p',{class:'note'},all.length?`${all.length.toLocaleString()} found. Look-alikes are put together by the computer, so check before you rely on a group.`:'No stamps yet. The pages are still being looked at.'))
 const part=(box,list,step)=>{let n=0;const more=E('button',{onclick:()=>add()},'Show more');const add=()=>{box.append(...list.slice(n,n+step).map(seal));n+=step;more.hidden=n>=list.length};add();return more}
 let shown=0;const holder=E('div',{}),moreG=E('button',{onclick:()=>addG()},'Show more groups');const addG=()=>{for(const g of groups.slice(shown,shown+12)){const b=E('div',{class:'seals'});holder.append(E('h3',{},`Seen on ${new Set(g.map(x=>x.key)).size} pages`),b,part(b,g,12))}shown+=12;moreG.hidden=shown>=groups.length};addG();s.append(holder,moreG)
 if(one.length){const b=E('div',{class:'seals'});s.append(E('h3',{},groups.length?'Seen once':'All stamps'),b,part(b,one,60))}})

// ---- overview
const NAME={mine:'Your manuscripts, opening words',matched:'Your manuscripts, whole lines',muharaf:'Modern letters',arams:'Old books',openiti:'Mixed, with Persian',amidda:'Book hands and Maghrebi',agapet:'13th to 17th century books',hpmd:'Persian poetry hands'},pc=v=>(100*v).toFixed(1)+'%'
const JOB={careful:'Reading the doubtful pages carefully',shelf:'Taking in the printed books',ask:'Trying questions on the library',objects:'Looking for stamps and colours',books:'Looking for each page in the typed books',plan:'Checking and combining what it learned',train:'Learning from your lines',label:'Matching pages to the catalogue',index:'Reading every page'}
// the dark glass: what the reader is doing now
function night(s){const h=s.history,ks=h.length?Object.keys(h[0]).filter(k=>k==='matched'||k==='mine'):[],b=h.reduce((a,c)=>(c[ks[0]]<a[ks[0]]?c:a),h[0]||{}),d=E('div',{class:'night'+(s.job?' live':'')},E('h3',{},s.job?JOB[s.job]+'…':s.failed?'The last job stopped early':'Resting'),E('p',{},s.log.at(-1)||(s.job?'You can go on using the app. A new version is kept only if it reads better.':'Teach it some lines, then let it learn.')))
 if(ks.length)d.append(E('div',{class:'nums'},...ks.map(k=>E('div',{},E('b',{},`${pc(h[0][k])} → ${pc(b[k])}`),k==='mine'?'letters wrong, opening words':'letters wrong, whole lines'))),E('div',{class:'track'},E('i',{style:`transform:scaleX(${Math.min(1,1-(b[ks[0]]||0))})`})));return d}
const overview=guard(async()=>{const s=await api('/api/overview');if(location.hash!=='#/overview')return;only('sheet');const o=$('sheet'),y=o.scrollTop,h=s.history,keep=$('mins')?.value||60,N=v=>(v??0).toLocaleString(),off=s.job&&!['objects','shelf','ask'].includes(s.job)?{disabled:''}:{}
 const go=w=>guard(async()=>{await api('/api/start',{what:w,minutes:$('mins').value});overview()}),rows=r=>E('table',{},...r.map(([a,b])=>E('tr',{},E('td',{},a),E('td',{},b))))
 const t=s.test,res=[];if(t?.before&&t.after){const p=x=>x.passage_present;res.push(E('h3',{},'Test on manuscripts it never learned from'),E('table',{},E('tr',{},E('th',{},'Letters read wrong'),E('th',{},'Before'),E('th',{},'Now')),E('tr',{},E('td',{},`Your manuscripts (${p(t.after).pages} pages)`),E('td',{},pc(p(t.before).mean)),E('td',{},pc(p(t.after).mean))),...Object.keys(t.after.public).map(k=>E('tr',{},E('td',{},NAME[k]||k),E('td',{},pc(t.before.public[k])),E('td',{},pc(t.after.public[k]))))))}
 else if(h.length>1){const ks=Object.keys(h[0]).filter(k=>NAME[k]),b=h.reduce((a,c)=>(c[ks[0]]<a[ks[0]]?c:a));res.push(E('h3',{},'Last training'),E('table',{},E('tr',{},E('th',{},'Letters read wrong'),E('th',{},'Before'),E('th',{},'Best')),...ks.map(k=>E('tr',{},E('td',{},NAME[k]),E('td',{},pc(h[0][k])),E('td',{},pc(b[k]))))))}
 o.replaceChildren(E('h2',{},'Overview'),night(s),
 E('div',{class:'two'},E('div',{class:'card'},E('h3',{},'What the reader knows'),rows([['Pages',N(s.pages)],['Pages read for search',N(s.indexed)],['Pages whose printed text is known',N(s.identified)],['Lines matched to the catalogue',N(s.mine)],['Lines matched to printed books',N(s.matched)],['Lines you corrected',N(s.corrections)]]),...res),
 E('div',{class:'card'},E('h3',{},'What is in the collection'),rows([...SCRIPTS.slice(1).map(([k,l])=>[l+' (catalogue)',N(s.scripts[k])]),['Pages with a stamp',N(s.stamped)],['Pages with red ink',N(s.red)],['Pages with decoration',N(s.decorated)]]),s.looked<s.pages-60?E('p',{class:'note'},`Stamps and colours: ${N(s.looked)} pages looked at so far.`):'',
 E('h3',{},'Teach the reader'),E('p',{},'It learns from the matched lines and from every line you corrected. A new version is kept only if it reads better.'),
 E('div',{class:'row'},E('label',{for:'mins'},'Minutes to learn'),E('input',{id:'mins',type:'number',min:5,max:600,value:keep}),E('button',{class:'main',onclick:go('train'),...off},'Start learning')),
 E('div',{class:'row'},E('button',{onclick:go('label'),...off},'Match pages to the catalogue'),E('button',{onclick:go('index'),...off},'Read every page again')))),
 E('h3',{},'Speed'),E('div',{class:'ways',role:'radiogroup','aria-label':'Speed'},...[['fast','Fast','Your pages and questions go first and training waits for them. Pages are read three at a time. What the catalogue already says is answered at once. Both readers read every page together, and the printed books help with the words.'],['careful','Careful','The same reading as Fast on this computer. Where only one reader is at hand, every page is looked at in several widths and the readings vote.'],['earlier','The earlier way','One page at a time, and training never waits. Every question is answered by the language model. The fast reader reads alone, as it did before.']].map(([k,l,w])=>E('label',{},E('input',{type:'radio',name:'way',value:k,...(s.way===k?{checked:''}:{}),onchange:guard(async()=>{await api('/api/way',{way:k});say('Saved')})}),E('span',{},E('b',{},l),E('small',{},w))))),
 ...(s.two?[E('h3',{},'Two readers'),twoTable(s.two)]:[]),
 phone_(),
 E('h3',{},'Take it with you'),E('p',{},E('a',{href:'/collection.csv',download:''},'Save the whole collection as a spreadsheet'),': titles, scripts, stamps, certainty and the book found on each page.'),
 E('h3',{},'Latest corrections'),...(s.recent.length?s.recent.map(r=>E('div',{class:'undo'},E('button',{onclick:guard(async()=>{await api('/api/undo',{key:r.key,n:r.n});say('Correction taken back');overview()})},'Take back'),E('span',{},r.call),E('a',{href:link(r.key,r.n)},r.text))):[E('p',{class:'note'},'None yet. Teach is the quickest way to start.')]))
 o.scrollTop=y;clearTimeout(tick);if(s.job)tick=setTimeout(()=>location.hash==='#/overview'&&!$('sheet').contains(document.activeElement)&&overview(),15000)})

// inside Moon: tells it which manuscript is open, and nothing more
const HOST_=parent!==window&&(document.referrer.match(/^https?:\/\/[^/]+/)||[''])[0]!==location.origin&&(document.referrer.match(/^https?:\/\/[^/]+/)||[''])[0]     // only Moon can show the reader in a frame: FRAMES in server.py
const tellMoon=()=>{if(HOST_){const k=decodeURIComponent(location.hash.slice(1).split('/')[0]);parent.postMessage({moonReader:k},HOST_)}}
function route(){tellMoon();clearTimeout(tick);const h=location.hash.slice(1),v={'/teach':teach,'/check':teach,'/stamps':stamps,'/make':()=>makePage(),'/discover':()=>discover(''),'/overview':overview,'/books':books,'/ask':()=>ask(false),'/ask/books':()=>ask(true)}[h]||(h.startsWith('/discover/')?()=>discover(h.slice(10)):undefined);document.querySelectorAll('header nav a').forEach(a=>a.getAttribute('href')==='#'+(v?(h==='/check'?'/teach':h==='/ask/books'?'/books':h.startsWith('/discover')?'/discover':h):h.startsWith('/book/')?'/books':'')?a.setAttribute('aria-current','page'):a.removeAttribute('aria-current'));slide();if(h!=='/check'&&h!=='/teach')offKeys();$('sheet').classList.toggle('chatting',h.startsWith('/ask'))
 if(v)return v();if(h.startsWith('/book/')){const[,,d,p,n]=h.split('/');return showBook(d,+p||1,n)}if(!h)return find();const[k,n]=h.split('/');show(decodeURIComponent(k),n)}
document.querySelector('nav a').onclick=()=>{$('q').value='';sift={script:'',has:''};if(!location.hash.slice(1))find()}
function slide(){const a=document.querySelector('header nav a[aria-current]'),t=$('thumb');if(a){t.style.width=a.offsetWidth+'px';t.style.transform=`translateX(${a.offsetLeft}px)`;a.scrollIntoView({block:'nearest',inline:'nearest'})}else t.style.width=0}
const settle=()=>{const b=$('tabs')?.querySelector('[aria-selected=true]'),k=$('tabs')?.querySelector('.tabpill');if(b&&k){tabs.was=[b.offsetLeft,b.offsetTop,b.offsetWidth,b.offsetHeight];['left','top','width','height'].forEach((x,i)=>k.style[x]=tabs.was[i]+'px')}}
addEventListener('resize',()=>{slide();settle()});document.fonts?.ready.then(slide);new ResizeObserver(settle).observe($('text'));{const o=new ResizeObserver(slide);document.querySelectorAll('nav,nav a').forEach(e=>o.observe(e))}
// one screen leaves with a soft blur, the next rises in; the bar stays where it is (as in Moon)
let whereWas=location.hash.split('/').slice(0,2).join('/')
function sweep(){const k=location.hash.split('/').slice(0,2).join('/'),same=k===whereWas;whereWas=k;if(same||!document.startViewTransition||calm.matches||document.hidden)return route();const R=document.documentElement;R.classList.add('vt');document.startViewTransition(route).finished.catch(()=>{}).finally(()=>R.classList.remove('vt'))}
addEventListener('hashchange',sweep);addEventListener('popstate',()=>{});addEventListener('DOMContentLoaded',route)
// the words already in the page, and the language key
for(const e of document.querySelectorAll('nav a,#zf,#zs,#zt,#add'))e.textContent=T(e.textContent)
for(const e of document.querySelectorAll('[aria-label],[placeholder],[alt]'))for(const a of['aria-label','placeholder','alt'])if(e.getAttribute(a))e.setAttribute(a,T(e.getAttribute(a)))
document.title=T('Library reader');let NAME_='';const named=n=>{NAME_=n;document.title=n||T('Library reader');let b=$('brand');if(!n)return b?.remove();if(!b){b=E('b',{id:'brand',dir:'auto'});document.querySelector('header').prepend(b)}b.textContent=n;slide()};api('/api/called').then(r=>named(r.name)).catch(()=>{});$('lang').querySelector('b').textContent=LANG==='ar'?'EN':'ع';$('lang').setAttribute('aria-label',LANG==='ar'?'Switch to English':'التبديل إلى العربية');$('lang').title=$('lang').getAttribute('aria-label')
$('lang').onclick=()=>{localStorage.setItem('lang',LANG==='ar'?'en':'ar');location.reload()}
