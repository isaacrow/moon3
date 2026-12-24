// ---- the page in another language, written while you look at it
const TONGUE={ar:'Arabic',fa:'Persian',tr:'Ottoman Turkish'},INTO={ar:'Arabic',en:'English',tr:'Modern Turkish',fa:'Persian'}
let sayStop=null
const into=()=>localStorage.getItem('into')||LANG
function drawSay(t){const p=page,src=p.srcLang||'';sayStop?.abort();const me=sayStop=new AbortController()
 const from=E('select',{'aria-label':'Language of the manuscript',onchange:()=>{p.srcLang=from.value;draw()}},E('option',{value:''},'Find the language'),...Object.entries(TONGUE).map(([k,v])=>E('option',{value:k,...(k===src?{selected:''}:{})},v)))
 const to=E('select',{'aria-label':'Translate into',onchange:()=>{localStorage.setItem('into',to.value);draw()}},...Object.entries(INTO).map(([k,v])=>E('option',{value:k,...(k===into()?{selected:''}:{})},v)))
 const state=E('p',{class:'note live',role:'status'},'Reading the page…'),list=E('div',{class:'says'}),end=E('div',{class:'row'}),warn=E('div',{})
 t.append(E('div',{class:'fromto'},from,E('span',{'aria-hidden':'true'},LANG==='ar'?'←':'→'),to),warn,state,list,end)
 const by=n=>p.lines.find(l=>l.n===n),light=ns=>document.querySelectorAll('#svg polygon').forEach(g=>g.classList.toggle('on',ns.includes(+g.dataset.n)))
 let box=[],plan,left=0;const ear=tellable(list,()=>box.filter(b=>!b.matches('.now,.wait_')).map(b=>b.out),p.title||p.call,{on:(i,w,q)=>box.forEach(b=>{const me=b.out===q.el;b.classList.toggle('heard',me);if(me)light(b.ns)}),end:()=>{box.forEach(b=>b.classList.remove('heard'));light([])}})
 events('/api/translate',{key:p.key,to:into(),src:src||null},e=>{if(page!==p||me.signal.aborted)return
  if(e.plan){plan=e;p.saying=e.plan.map(q=>({n:q.n,text:''}));over();left=e.plan.length;if(!src)from.options[0].textContent=T(TONGUE[e.src])+' '+T(e.sure?'(found)':'(not sure)')
   if(e.src===e.to)return
   if(e.src==='tr')warn.append(E('p',{class:'warn_'},'Ottoman is still weak here: the translation can be badly wrong. Use it as a hint only.'))
   state.textContent=T('Translating…')+''+(e.slow?' '+T('The reader is training, so this is slower.'):'')
   box=e.plan.map(q=>{const o=E('p',{class:'out',dir:'auto'}),b=E('div',{class:'say wait_',tabindex:0},E('p',{class:'src0',dir:'rtl'},document.createTextNode(q.n.map(n=>by(n)?.fixed||by(n)?.text||'').join(' '))),o,...(q.low?[E('small',{class:'low'},'Read with difficulty, so the translation may be wrong')]:[]),...(q.printed?[E('small',{},'Translated from the matching printed book, which can differ from the manuscript')]:[]))
    b.onmouseenter=b.onfocus=()=>light(q.n);b.onclick=()=>{light(q.n);const l=q.n.map(by).filter(Boolean);if(l.length)look({poly:l.flatMap(x=>x.poly)})};b.out=o;b.ns=q.n;return b});list.replaceChildren(...box);box[0]?.classList.add('now')}
  else if(e.same&&!localStorage.getItem('into')&&LANG==='ar'){localStorage.setItem('into','en');draw()}
  else if(e.same){state.textContent=T('This page is already in that language. Choose another one.')}
  else if(e.error){state.textContent=T(e.error)}
  else if(e.i!=null){const b=box[e.i];if(e.piece){b.classList.add('now');b.classList.remove('wait_');b.out.append(document.createTextNode(e.piece))}
   if(e.end){p.saying[e.i].text=e.text||'';over();b.classList.remove('now','wait_');if(!ear.isConnected)end.append(ear);b.out.textContent=e.text||'';b.out._w=null;wordsIn(b.out);if(e.failed)b.out.append(E('span',{class:'note'},'The translator could not make sense of this passage.'));box[e.i+1]?.classList.add('now');state.textContent=--left?T(`${box.length-left} of ${box.length} passages`):''}}
  else if(e.done&&!e.same){state.textContent=T('A computer translation of a computer reading. Check it before you rely on it.')
   end.replaceChildren(E('button',{onclick:()=>copy(plan.plan.map((q,i)=>q.n.map(n=>by(n)?.fixed||by(n)?.text||'').join(' ')+'\n'+box[i].out.textContent).join('\n\n'))},'Copy the text and its translation'),ear)}
 },me.signal).catch(x=>{if(!me.signal.aborted&&page===p)state.textContent=T(x.message)})}
