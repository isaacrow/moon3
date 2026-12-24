// ---- reading aloud, and the broadcast: two hosts talk about an answer or a manuscript
Object.assign(ICO,{ear:'<path d="M11 5 6 9H2v6h4l5 4zM15.5 8.5a5 5 0 0 1 0 7M19 5a10 10 0 0 1 0 14"/>',mic:'<path d="M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3zM19 10v2a7 7 0 0 1-14 0v-2M12 19v3"/>',play:'<path fill="currentColor" stroke="none" d="M6 4l14 8-14 8z"/>',pause:'<path fill="currentColor" stroke="none" d="M6 4h4v16H6zM14 4h4v16h-4z"/>',save:'<path d="M12 3v12M7 10l5 5 5-5M4 21h16"/>'})
const player=new Audio(),HUSH='data:audio/wav;base64,UklGRiQAAABXQVZFZm10IBAAAAABAAEAQB8AAEAfAAABAAgAZGF0YQAAAAA='
const VOICES={classic:'Formal voices',gulf:'Kuwaiti voices',iraq:'Iraqi voices',levant:'Levantine voices',warm:'Warm voices'}
const kept_=(k,d)=>localStorage.getItem(k)||d,voiceNow=()=>VOICES[kept_('voice')]?kept_('voice'):'classic'
let speaking=null
const sound=new Map()
const voiceOf=(text,woman)=>{const v=voiceNow(),k=v+(woman?'w':'m')+text;if(!sound.has(k)){const p=fetch('/api/voice',{method:'POST',body:JSON.stringify({text,woman:!!woman,voice:v})}).then(async r=>{const d=await r.json();if(!r.ok)throw Error(d.error);const b=Uint8Array.from(atob(d.mp3),c=>c.charCodeAt(0));return{url:URL.createObjectURL(new Blob([b],{type:'audio/mpeg'})),words:d.words}});p.catch(()=>sound.delete(k));sound.set(k,p);if(sound.size>60){const[o,u]=sound.entries().next().value;sound.delete(o);u.then(x=>URL.revokeObjectURL(x.url)).catch(()=>{})}}return sound.get(k)}
const hushNow=()=>{const s=speaking;if(!s)return;speaking=null;player.pause();cancelAnimationFrame(s.raf);s.wake?.();s.end?.();nowBar()}
/* pieces: [{text,woman,els}], may still grow while more() is true. els() gives the words on the screen; word: start from that one.
   on(i,waiting) when a piece starts, follow(el,i) at every word, end() when it stops */
async function sayAll(o){const{pieces,from=0,on,end,follow,more=()=>false}=o;hushNow();const me=speaking={...o,i:from,word:o.word||0};player.src=HUSH;player.play().catch(()=>{});nowBar()
 try{for(let i=from;speaking===me;i++){while(speaking===me&&i>=pieces.length&&more())await new Promise(r=>{me.wake=r;setTimeout(r,300)});if(speaking!==me||i>=pieces.length)break
   const p=pieces[i],first=i===from?o.word||0:0;me.i=i;me.word=first;me.wait=true;nowBar();on?.(i,true);const v=await voiceOf(p.text,p.woman);if(speaking!==me)return;if(pieces[i+1])voiceOf(pieces[i+1].text,pieces[i+1].woman).catch(()=>{})
   me.wait=false;on?.(i,false);nowBar();let els=p.els?.()||[],map=pair(v.words.map(w=>w[2]),els),was=-1;const start=first?Math.max(0,map.findIndex(k=>k>=first)):0
   const step=()=>{if(speaking!==me)return;me.raf=requestAnimationFrame(step);if(player.paused)return;const t=player.currentTime*1000;let k=was<0?0:was;if(v.words[k]&&t<v.words[k][0]-40)k=0;while(k+1<v.words.length&&v.words[k+1][0]<=t+40)k++
     if(k!==was&&v.words[k]&&t>=v.words[k][0]-40){was=k;if(els.length&&!els[0].isConnected)els=p.els();const e=els[map[k]];me.word=map[k]||0;if(e?.isConnected)follow?.(e,i)}}
   await new Promise((ok,no)=>{me.wake=ok;player.onended=ok;player.onerror=()=>no(Error('The voice could not be played.'));player.src=v.url;player.playbackRate=player.defaultPlaybackRate=+kept_('speed',1);if(start>0){const t=v.words[start][0]/1000-.03,go=()=>{player.currentTime=t};player.readyState?go():player.addEventListener('loadedmetadata',go,{once:true})}
     player.play().then(()=>{nowBar();me.raf=requestAnimationFrame(step)}).catch(e=>speaking===me?no(e.name==='NotAllowedError'?Error('Press Listen once more. The browser blocked the sound.'):e):ok())})
   cancelAnimationFrame(me.raf)}}
 catch(e){if(speaking===me)say(e.message)}
 if(speaking===me)hushNow()}
const waves=()=>E('span',{class:'waves','aria-hidden':'true'},E('i',{}),E('i',{}),E('i',{}))
const voicePick=after=>{const s=E('select',{class:'vpick','aria-label':'The voice',onchange:()=>{localStorage.setItem('voice',s.value);document.querySelectorAll('.vpick').forEach(x=>x.value=s.value);after?.()}},...Object.entries(VOICES).map(([k,v])=>E('option',{value:k},v)));s.value=voiceNow();return s}
// the same place again, with the new voice
const resay=()=>{const s=speaking;if(s)sayAll({...s,from:s.i,word:s.word})}
// ---- the small glass player that stays while something is read
let PILL
function nowBar(){const s=speaking;if(!s){if(PILL){const p=PILL;PILL=null;p.classList.add('gone');setTimeout(()=>p.remove(),320)}return}
 if(!PILL){const hold=E('button',{class:'hold',onclick:()=>{if(player.paused)player.play().catch(()=>{});else player.pause();nowBar()}}),speed=E('button',{class:'speed',title:'Speed','aria-label':'Speed',onclick:()=>{const L=[1,1.25,1.5,.85],n=L[(L.indexOf(+kept_('speed',1))+1)%L.length];localStorage.setItem('speed',n);player.playbackRate=player.defaultPlaybackRate=n;nowBar()}})
  PILL=E('div',{id:'pill',role:'group','aria-label':'Reading aloud'},waves(),E('span',{class:'what',dir:'auto'}),hold,speed,voicePick(resay),E('button',{class:'x_',title:'Stop','aria-label':'Stop',onclick:hushNow},S(ICO.x)));document.body.append(PILL)}
 PILL.classList.toggle('still',player.paused||!!s.wait);PILL.classList.toggle('talking',$('sheet').classList.contains('chatting')&&!$('sheet').hidden)
 PILL.querySelector('.what').textContent=s.wait?T('Preparing the voice…'):s.title||'';const h=PILL.querySelector('.hold'),on=player.paused&&!s.wait;h.replaceChildren(S(on?ICO.play:ICO.pause));h.title=T(on?'Continue':'Pause');h.setAttribute('aria-label',h.title);PILL.querySelector('.speed').textContent='×'+kept_('speed',1)}
player.addEventListener('pause',()=>speaking&&!player.ended&&nowBar())
// the glass that glides from word to word inside one box
const glassOf=host=>host._glass??=Lens(host,{pad:7,tall:.94})
const near_=e=>e.scrollIntoView({block:'nearest',behavior:calm.matches?'auto':'smooth'})
/* a button that reads and stops. get() -> [{text,els}]; host: where the glass glides. button.from(piece,word) starts anywhere */
function listen(get,{host,title,on,follow,end}={}){const b=E('button',{class:'hear'});let top=null
 const rest=()=>{b.classList.remove('on');b.replaceChildren(S(ICO.ear),E('span',{},'Listen'));host&&glassOf(host).hide();end?.()}
 b.replaceChildren(S(ICO.ear),E('span',{},'Listen'))
 b.from=(i=0,word=0)=>{const P=get();while(i<P.length&&!/[\p{L}\d]/u.test(P[i].text)){i++;word=0}if(i>=P.length)return say('There is nothing to read aloud here.');top=null
  sayAll({pieces:P,from:i,word,title:typeof title==='function'?title():title,end:rest,on:(i,w)=>{b.classList.add('on');b.replaceChildren(waves(),E('span',{},w?'Preparing the voice…':'Stop reading'));on?.(i,w,P[i])},follow:(e,i)=>{if(host)glassOf(host).to(e);if(e.offsetTop!==top){top=e.offsetTop;near_(e)}follow?.(e,i,P[i])}})}
 b.onclick=()=>b.classList.contains('on')?hushNow():b.from();return b}
const textOf=els=>els.map(e=>e.textContent).join(' ')
// boxes of text whose words can be tapped to read from there
function tellable(host,boxes,title,extra){const P=()=>boxes().map(el=>({el,text:textOf(wordsIn(el)),els:()=>wordsIn(el)})),b=listen(P,{host,title,...extra});host.classList.add('telling');boxes().forEach(wordsIn)
 host.addEventListener('click',e=>{const w=e.target.closest('.wd');if(!w||e.target.closest('a,button')||String(getSelection()))return;const L=boxes(),i=L.findIndex(x=>x.contains(w));if(i>=0)b.from(i,wordsIn(L[i]).indexOf(w))});return b}
// ---- the broadcast
const HOST={ar:['سارة','طارق'],en:['Sara','Tariq']}
function studio(ask_,title){const T0=[],turns=E('div',{class:'turns'}),state=E('span',{class:'note',role:'status'}),go=E('button',{class:'on_air'}),keep=E('button',{hidden:'',onclick:guard(async()=>{keep.disabled=true;state.textContent=T('Making the sound file…');try{const r=await fetch('/api/voice',{method:'POST',body:JSON.stringify({voice:voiceNow(),turns:T0.map(({text,woman})=>({text,woman}))})});if(!r.ok)throw Error((await r.json()).error);const a=E('a',{href:URL.createObjectURL(await r.blob()),download:(title||'broadcast').slice(0,60)+'.mp3'});a.click();setTimeout(()=>URL.revokeObjectURL(a.href),6e4)}finally{keep.disabled=false;state.textContent=''}})},S(ICO.save),E('span',{},'Save the sound')),again=E('button',{hidden:'',onclick:()=>write(true)},S(ICO.again),E('span',{},'Write another one'))
 let lang=kept_('talklang','ar'),writing=false,at=0,on=false,cut=null,hosts=[]
 const hostBar=E('div',{class:'hosts'}),faces=()=>{hosts=HOST[lang].map((n,i)=>E('div',{class:'host h'+i},E('i',{'aria-hidden':'true'},document.createTextNode(n[0])),E('span',{},document.createTextNode(n)),E('small',{},i?'Researcher':'Presenter')));hostBar.replaceChildren(...hosts)}
 const tongue=E('div',{class:'tongue',role:'group','aria-label':'Language of the broadcast'},...[['ar','العربية'],['en','English']].map(([k,l])=>E('button',{'aria-pressed':String(k===lang),onclick:e=>{if(k===lang)return;lang=k;localStorage.setItem('talklang',k);tongue.querySelectorAll('button').forEach(x=>x.setAttribute('aria-pressed',String(x===e.currentTarget)));faces();cut?.abort();writing=false;write()}},document.createTextNode(l))))
 const idle=()=>{on=false;go.replaceChildren(S(ICO.play),E('span',{},at?'Continue':'Play the broadcast'));hosts.forEach(h=>h.classList.remove('live'));turns.querySelectorAll('.now').forEach(x=>x.classList.remove('now'));glassOf(turns).hide();if(!writing&&T0.length)state.textContent=''}
 const play=(i,word=0)=>{at=i;sayAll({pieces:T0,from:i,word,title:T('The broadcast')+(title?': '+title:''),more:()=>writing,follow:e=>glassOf(turns).to(e),end:()=>{if(at>=T0.length-1&&!writing&&player.ended)at=0;idle()},on:(k,w)=>{at=k;on=true;go.replaceChildren(S(ICO.pause),E('span',{},'Pause'));state.textContent=T(w?'Preparing the voice…':'On air');hosts.forEach((h,n)=>h.classList.toggle('live',!w&&n===(T0[k].woman?0:1)));turns.querySelectorAll('.now').forEach(x=>x.classList.remove('now'));const el=turns.querySelectorAll('.turn')[k];el?.classList.add('now');if(el){const top=el.offsetTop;if(top<turns.scrollTop||top+el.offsetHeight>turns.scrollTop+turns.clientHeight)turns.scrollTo({top:top-20,behavior:calm.matches?'auto':'smooth'})}}})}
 go.onclick=()=>on?hushNow():T0.length&&play(at)
 async function write(fresh){if(writing)return;if(on)hushNow();cut?.abort();const mine=cut=new AbortController();T0.length=0;at=0;turns.querySelectorAll('.turn').forEach(x=>x.remove());writing=true;go.disabled=true;keep.hidden=again.hidden=true;state.textContent=T('Writing the conversation…');box.classList.add('busy_')
  try{await events('/api/broadcast',{...ask_,lang,fresh:!!fresh},e=>{if(mine!==cut)return;if(e.slow)state.textContent=T('The reader is training, so this can take a minute or two.');if(!e.text)return;const i=T0.length,words_=E('span',{dir:'auto'},document.createTextNode(e.text));T0.push({text:e.text,woman:e.woman,els:()=>wordsIn(words_)});if(!i)voiceOf(e.text,e.woman).catch(()=>{});go.disabled=false
    turns.append(E('button',{class:'turn'+(e.woman?' w_':'')+(e.ok===false?' doubt':''),onclick:v=>{const w=v.target.closest('.wd');play(i,w?wordsIn(words_).indexOf(w):0)}},E('b',{},document.createTextNode(e.speaker)),words_,...(e.ok===false?[E('small',{},'Not clearly in the material')]:[])));wordsIn(words_)},mine.signal)}
  catch(e){if(e.name!=='AbortError'&&mine===cut)state.textContent=T(e.message)}
  finally{if(mine===cut){writing=false;box.classList.remove('busy_');again.hidden=false;keep.hidden=!T0.length;if(T0.length&&!on)state.textContent=''}}}
 const box=E('section',{class:'studio','aria-label':'The broadcast'},E('div',{class:'sh'},E('span',{class:'badge_'},S(ICO.mic)),E('div',{},E('b',{},'The broadcast'),E('small',{dir:'auto'},document.createTextNode(title||''))),tongue,E('button',{class:'closer',title:'Close','aria-label':'Close',onclick:()=>{cut?.abort();if(on)hushNow();box.classList.add('bye');setTimeout(()=>box.remove(),calm.matches?0:260)}},S(ICO.x))),hostBar,E('div',{class:'air'},go,voicePick(()=>on&&resay()),state,keep,again),turns)
 faces();idle();write();return box}
const airButton=(make,where)=>E('button',{class:'hear',onclick:e=>{const p=where(e.currentTarget),was=p.querySelector('.studio');if(was)return was.scrollIntoView({block:'center',behavior:calm.matches?'auto':'smooth'});const s=make();p.append(s);s.scrollIntoView({block:'nearest',behavior:calm.matches?'auto':'smooth'})}},S(ICO.mic),E('span',{},'Broadcast'))
addEventListener('hashchange',hushNow);addEventListener('keydown',e=>{if(e.key==='Escape'&&speaking)hushNow()})
// ---- a page of a manuscript: the glass goes over the words, the light over the same words on the photo
const lineWords=n=>[...($('l'+n)?.querySelectorAll('.w')||[])]
function pageVoice(p){if(p.voice)return p.voice;const slot=E('div',{}),pieces=()=>{const out=[];for(const l of p.lines){const t=l.fixed||l.text;if(!t||(!l.fixed&&l.conf<.5))continue;const q=out.at(-1);if(q&&q.n.length<3){q.text+=' '+t;q.n.push(l.n)}else out.push({text:t,n:[l.n]})}for(const q of out)q.els=()=>q.n.flatMap(lineWords);return out};let seen=null
 const b=listen(pieces,{title:p.title||p.call,on:(i,w)=>{if(w)stopWalk()},follow:e=>{const row=e.closest('.ln'),l=at(+row.id.slice(1)),w=now_(l)?.[+e.dataset.i];LENS?.to(e);if(!w)return;if(seen!==l.n){seen=l.n;$('svg').querySelectorAll('polygon').forEach(g=>g.classList.toggle('on',+g.dataset.n===l.n));p.held=null;document.querySelectorAll('.ln.heard,.ln.on').forEach(x=>x.classList.remove('heard','on'));row.classList.add('heard');look(l,1.5)}mark(l,w.a,w.b);if(z.k*page.size[0]>$('view').clientWidth)follow(l,(w.a+w.b)/2)},
  end:()=>{seen=null;LENS?.hide();mark();document.querySelectorAll('.ln.heard').forEach(x=>x.classList.remove('heard'));$('svg').querySelectorAll('polygon.on').forEach(g=>g.classList.remove('on'))}})
 p.readFrom=(n,i=0)=>{const P=pieces(),k=P.findIndex(q=>q.n.includes(n));if(k<0)return say('This line could not be read, so it cannot be spoken.');if(tab!=='text'){tab='text';draw()}document.querySelectorAll('.edit,.wbox').forEach(e=>e.remove());b.from(k,P[k].n.slice(0,P[k].n.indexOf(n)).reduce((a,x)=>a+lineWords(x).length,0)+i)}
 p.beingRead=()=>b.classList.contains('on');return p.voice=[E('div',{class:'acts top0'},b,airButton(()=>studio({key:p.key},p.title||p.call),()=>slot)),slot]}
