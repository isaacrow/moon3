// ---- the smart cursor on the reader's own page viewer (guide.js draws it)
let GUIDE=null
const guideOff=()=>{const g=GUIDE;GUIDE=null;g?.stop();$('zg')?.setAttribute('aria-pressed','false')}
const guideOn=guard(async()=>{if(GUIDE)return guideOff();const k=page?.key;if(!k||page.pages)return;if(MAP)$('zm')?.click();$('zg').classList.add('busy');let r;try{r=await api('/moon/guide?key='+encodeURIComponent(k))}finally{$('zg').classList.remove('busy')}
 if(page?.key!==k)return;$('zg').setAttribute('aria-pressed','true');$('stage').classList.remove('glide')
 GUIDE=new MoonGuide({view:$('view'),size:page.size,ar:LANG==='ar',camera:()=>z,move:(x,y,s)=>{z.x=x;z.y=y;z.k=s;paint()},ask:q=>api('/moon/ask',{key:k,q,lang:LANG}),onNear:n=>{guideOff();jump(n)},onClose:()=>{GUIDE=null;$('zg').setAttribute('aria-pressed','false')}}).start(r.steps)})
{const b=E('button',{id:'zg','aria-pressed':'false',onclick:guideOn},'Guide me');$('zoom').append(b)
 // while it is on, pressing a line asks the cursor about it
 $('view').addEventListener('click',e=>{if(!GUIDE||e.target.dataset?.n==null)return;const l=page.lines?.find(l=>l.n===+e.target.dataset.n);if(l){const X=l.poly.map(p=>p[0]),Y=l.poly.map(p=>p[1]);GUIDE.line(l,[Math.min(...X),Math.min(...Y),Math.max(...X),Math.max(...Y)])}})
 addEventListener('hashchange',guideOff)}
