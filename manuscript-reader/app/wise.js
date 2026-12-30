// ---- what a page is about, who is named on it, and what scholars said of its hadith
const raw_=s=>document.createTextNode(s)
const GRADE={'ثقة':'trustworthy','صدوق':'truthful','ضعيف':'weak','مجهول':'unknown','مقبول':'acceptable','متروك':'abandoned','كذاب':'a liar','مستور':'not known well'}
const RULING_={'حسن صحيح':'good and authentic','حسن غريب':'good, by one path only','حسن صحيح غريب':'good and authentic, by one path only','صحيح':'authentic','حسن':'good','غريب':'by one path only','ضعيف':'weak','مرسل':'the chain does not reach the Prophet’s companion'}
const gloss_=(m,s)=>{const k=Object.keys(m).sort((a,b)=>b.length-a.length).find(k=>s.startsWith(k));return LANG==='en'&&k?` (${m[k]})`:''}
function rulingOf(r){if(!r)return E('p',{class:'rule_ none_'},'No scholar’s ruling on this hadith is in the books here. Ask a scholar or look in the books of grading.')
 if(r.kind==='sahih')return E('p',{class:'rule_ yes_'},E('b',{},'These words are in a Sahih collection:'),' ',raw_(LANG==='ar'?r.by.ar:r.by.en))
 return E('p',{class:'rule_'},E('b',{},'Al-Tirmidhi says:'),' ',E('span',{dir:'rtl',lang:'ar'},raw_('«'+r.text+'»')),raw_(gloss_(RULING_,r.text)))}
function personOf(x){const w=x.who,s=x.says||[],n=(w||s[0]).name.replace(/^[\[\]\d\s–.-]+/,'')
 return found('person',raw_(n),x.lines,...(w?[E('p',{class:'who_'},...(w.died?[E('b',{},LANG==='ar'?raw_(`توفي ${w.died} هـ`):raw_(`d. ${w.died} AH`)),raw_(w.text?' · ':'')]:[]),E('span',{dir:'rtl',lang:'ar'},raw_(w.text||''))),...(w.book?[E('small',{},raw_(sourceName(w.book,w)))]:[])]:[]),
  ...s.map(v=>E('p',{class:'who_'},E('span',{},'As a narrator:'),' ',E('b',{dir:'rtl',lang:'ar'},raw_(v.verdict)),raw_(gloss_(GRADE,v.verdict)),' ',E('small',{},raw_(sourceName(v.book,v))))),
  E('div',{class:'also'},E('small',{},'On this page:'),said_(x.said)))}
const tafsirOf=L=>L.map(x=>E('details',{class:'taf_',onclick:e=>e.stopPropagation()},E('summary',{},raw_((LANG==='ar'?x.book.ar:x.book.en)+(x.a<x.b?(LANG==='ar'?` (الآيات ${x.a}–${x.b})`:` (verses ${x.a}–${x.b})`):''))),E('p',{dir:'rtl',lang:'ar'},raw_(x.text))))
function drawWise(t){const p=page,top=E('div',{class:'about_'},E('p',{class:'wait busy'},'The AI is reading the page…')),rest=E('div',{},E('p',{class:'wait busy'},'Looking for people and hadith…'));t.append(E('div',{class:'row'},E('button',{onclick:()=>mindOpen(p.key)},'Mind map')),top,rest,cardOut(p.key))
 const here_=()=>page===p&&tab==='wise'
 const show=a=>{top.replaceChildren(E('h3',{},'What this page is about'))
  if(a.few)return top.append(E('p',{class:'note'},'There is too little clear writing on this page for a summary.'))
  if(a.unclear||!a.summary)return top.append(E('p',{class:'note'},'The AI could not make sense of this page. Too much of it may be misread.'))
  top.append(E('div',{class:'card sum_',dir:'auto'},...(a.topic?[E('p',{class:'topic_',dir:'auto'},raw_(a.topic))]:[]),E('p',{dir:'auto'},raw_(a.summary)),
   ...(a.points.length?[E('ul',{},...a.points.map(x=>E('li',{},E('button',{class:'plain point_',dir:'auto',onmouseenter:()=>glow(x.lines),onclick:()=>goto_(x.lines)},raw_(x.text)))))]:[])),
   E('p',{class:'note'},'Written by the AI from the text as it was read. It can be wrong: press a point to see its line.',' ',E('button',{class:'plain',onclick:()=>sum(true)},'Write it again')))}
 const grow=s=>{let c=top.querySelector('.grow_');if(!c){c=E('div',{class:'card sum_ grow_',dir:'auto','aria-busy':'true'},E('p',{class:'topic_',dir:'auto'}),E('p',{dir:'auto'}));top.replaceChildren(E('h3',{},'What this page is about'),c)}// as it is being written
  c.children[0].textContent=s.topic;c.children[1].textContent=s.summary||''}
 const sum=guard(async again=>{if(again)top.replaceChildren(E('p',{class:'wait busy'},'The AI is reading the page…'));else if(p.about)return show(p.about)
  let e=null;await events('/api/about',{key:p.key,lang:LANG,again:!!again},x=>{if(x.about)p.about=x.about;if(x.error)e=x.error;if(x.sofar?.topic&&here_())grow(x.sofar)});if(!here_())return;if(e)top.replaceChildren(E('p',{class:'note'},e));else if(p.about)show(p.about)})
 guard(async()=>{const f=p.wise??=await api('/api/wise?key='+encodeURIComponent(p.key));if(!here_())return;rest.replaceChildren()
  if(f.sure<.6&&f.words>20)rest.append(E('p',{class:'note'},'Much of this page is uncertain, so names and hadith may be missed.'))
  if(f.hadith.length)rest.append(E('h3',{},'Hadith: authentic or not?'),E('p',{class:'note'},'Only what a named book says is shown. The app never judges a hadith itself.'),...folded_(f.hadith.map(v=>found('verse',raw_(sourceName(v.book,v)),v.lines,said_(v.text),rulingOf(v.ruling),...(v.also.length?[E('small',{},'Also in:',raw_(' '+v.also.map(b=>LANG==='ar'?b.ar:b.en).join(LANG==='ar'?'؛ ':'; ')))]:[]))),6))
  if(f.people.length)rest.append(E('h3',{},'People on this page'),E('p',{class:'note'},'Shown only when the name fits one person in the books. Compare before you cite.'),...folded_(f.people.map(personOf),12))
  if(!f.people.length&&!f.hadith.length&&!f.verses.length)rest.append(E('p',{class:'note'},'No person or hadith was recognised with certainty on this page.'))
  if(f.verses.length)rest.append(E('h3',{},'Verses and what they mean'),E('p',{class:'note'},'The beginning of what each book says, in its own words. Read the whole passage in the book.'),...folded_(f.verses.map(v=>found('verse',raw_(verseName(v)),v.lines,said_(v.text),...tafsirOf(v.tafsir))),6))
  if(f.dates||f.notes)rest.append(E('p',{},E('button',{onclick:()=>{tab='found';draw()}},'Dates and notes on this page')))})()
 sum(false)}
// ---- the catalogue record as linked data
function cardOut(k){const a=(l,q)=>E('a',{class:'btn_',href:'/bibframe?'+q,download:''},l),q='key='+encodeURIComponent(k)
 return E('div',{class:'bf_'},E('h3',{},'BIBFRAME and linked data'),E('p',{class:'note'},'The catalogue record as Work, Instance and Item. What the reader found on the page is included apart, marked as unchecked.'),E('div',{class:'row'},a('Turtle',q+'&kind=ttl'),a('JSON-LD',q+'&kind=jsonld'),a('RDF/XML',q+'&kind=rdf'),a('The whole catalogue','kind=zip')))}
