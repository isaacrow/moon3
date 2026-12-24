// ---- adding files: a glass drop area, and a dock that shows how far each file is
let dz=null,dzDepth=0
const DOC='<path d="M14 2H7a2 2 0 0 0-2 2v16a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V7z"/><path d="M14 2v5h5"/>',TICK='<path d="m5 12.5 4.5 4.5L19 7.5"/>',WARN='<path d="M12 7v6M12 17v.5"/>',CROSS='<path d="M6 6l12 12M18 6 6 18"/>',DOWN='<path d="m6 9 6 6 6-6"/>'
function offDrop(){if(!dz)return;const d=dz;dz=null;d.classList.add('away');setTimeout(()=>d.remove(),calm.matches?0:260)}
const hasFiles=e=>[...(e.dataTransfer?.types||[])].includes('Files')
function onDrop_(e){const n=[...(e.dataTransfer.items||[])].filter(x=>x.kind==='file').length||1
 const fan=E('div',{class:'fan','aria-hidden':'true'},...Array.from({length:Math.min(3,n)},(_,i)=>E('span',{style:`--k:${i-(Math.min(3,n)-1)/2}`},S(DOC))))
 document.body.append(dz=E('div',{id:'drop'},E('i',{class:'glowball','aria-hidden':'true'}),E('div',{class:'well_'},E('i',{class:'shine'}),E('i',{class:'sweep'}),E('i',{class:'ring_'}),fan,E('b',{},'Drop your pages here'),E('span',{},n>1?`${n} files`:'Pictures or a PDF'))))}
addEventListener('dragenter',e=>{if(hasFiles(e)){e.preventDefault();if(!dz)onDrop_(e)}})
addEventListener('dragover',e=>{if(!hasFiles(e))return;e.preventDefault();if(!dz)onDrop_(e);dz.style.setProperty('--x',e.clientX+'px');dz.style.setProperty('--y',e.clientY+'px')})
addEventListener('dragleave',e=>{if(!e.relatedTarget)offDrop()})
addEventListener('drop',e=>{if(!hasFiles(e))return;e.preventDefault();offDrop();const f=[...e.dataTransfer.files];if(f.length)send(f,[e.clientX,e.clientY])})
$('add').onclick=()=>$('file').click();$('file').onchange=()=>{const f=[...$('file').files];$('file').value='';if(f.length){const r=$('add').getBoundingClientRect();send(f,[r.left+r.width/2,r.top+r.height/2])}}

const tiles=new Map();let dock=null,rowOf=null,pill=null,folded=false,polling=0
const LIVE=new Set(['sending','waiting','making','reading'])
const clock=s=>s<8?T('a few seconds left'):s<55?T(`about ${Math.round(s/10)*10||10} seconds left`):s<3300?T(`about ${Math.max(1,Math.round(s/60))} ${Math.round(s/60)<=1?'minute':'minutes'} left`):T(`about ${(s/3600).toFixed(1)} hours left`)
function buildDock(){if(dock)return
 rowOf=E('div',{class:'files'});pill=E('button',{class:'fold_','aria-label':'Hide the dock',title:'Hide the dock',onclick:()=>{folded=!folded;paintDock()}},S(DOWN))
 dock=E('section',{id:'dock','aria-label':'Files being added'},E('i',{class:'shine'}),rowOf,pill)
 // the tiles under the pointer grow, as in a dock
 rowOf.onpointermove=e=>{if(calm.matches||e.pointerType==='touch')return;for(const t of rowOf.children){const r=t.getBoundingClientRect(),d=Math.abs(e.clientX-(r.left+r.width/2));t.style.setProperty('--z',(1+.2*Math.max(0,1-d/150)).toFixed(3))}}
 rowOf.onpointerleave=()=>{for(const t of rowOf.children)t.style.setProperty('--z',1)}
 document.body.append(dock)}
function tile(id,name,kind,pic){buildDock()
 const c=2*Math.PI*30,ring=document.createElementNS('http://www.w3.org/2000/svg','svg');ring.setAttribute('viewBox','0 0 68 68');ring.setAttribute('aria-hidden','true');ring.innerHTML=`<circle cx="34" cy="34" r="30"/><circle class="arc" cx="34" cy="34" r="30" stroke-dasharray="${c}" stroke-dashoffset="${c}"/>`
 const face=E('span',{class:'face'},pic?E('img',{src:pic,alt:''}):S(DOC)),pct=E('b',{class:'pct'},'0%'),state=E('small',{}),title=E('span',{class:'nm',dir:'auto',title:name})
 {const n=[...name.replace(/_+/g,' ').trim()];title.textContent=n.length>17?n.slice(0,7).join('').trim()+'…'+n.slice(-9).join('').trim():n.join('')}
 const x=E('button',{class:'shut'},S(CROSS)),go=E('button',{class:'orb_'},face,ring,pct),el=E('div',{class:'file'},go,title,state,x)
 const t={id,name,kind,el,go,pct,state,x,arc:ring.querySelector('.arc'),c,face,now:0,pic,s:'sending'}
 go.onclick=()=>{if(t.first)open_(t.first);else if(t.s==='failed')say(t.error||'')}
 x.onclick=async()=>{if(t.xhr&&t.s==='sending'){t.xhr.abort();return drop_(t)}if(t.real){try{await api('/api/stopjob',{id:t.id})}catch{}}if(LIVE.has(t.s)){say('Stopped. The pages already added stay in the collection.');again()}else drop_(t)}
 tiles.set(id,t);rowOf.append(el);paintDock();return t}
addEventListener('hashchange',()=>{if(dock&&!folded&&location.hash.length>1){folded=true;paintDock()}})   // a page is open: give it the room
function drop_(t){tiles.delete(t.id);t.el.classList.add('gone');if(t.pic?.startsWith('blob:'))URL.revokeObjectURL(t.pic);setTimeout(()=>{t.el.remove();if(!tiles.size&&dock){const d=dock;dock=null;folded=false;d.classList.add('away');document.body.classList.remove('docked');setTimeout(()=>d.remove(),300)}else paintDock()},calm.matches?0:240)}
function paintDock(){if(!dock)return;const on=[...tiles.values()].filter(t=>LIVE.has(t.s));dock.classList.toggle('folded',folded);document.body.classList.toggle('docked',!folded)
 const all=on.length?Math.floor(on.reduce((a,t)=>a+t.now,0)/on.length):100;pill.classList.toggle('busy',!!on.length);pill.querySelector('em')?.remove();if(folded)pill.append(E('em',{},on.length?all+'%':T('Ready')))
 const w=T(folded?'Show the dock':'Hide the dock');pill.setAttribute('aria-label',w);pill.title=w}
function paintTile(t,j){t.s=j.state;t.now=LIVE.has(j.state)?Math.max(t.now,j.percent):j.percent;t.first=j.first||t.first;t.error=j.error&&T(j.error)
 t.el.className='file '+j.state+(t.el.classList.contains('still')?' still':'');t.pct.textContent=t.now+'%';t.arc.style.strokeDashoffset=t.c*(1-t.now/100)
 const live=LIVE.has(j.state),many=j.total>1
 if(j.first&&!t.pic){t.pic='/thumb?key='+encodeURIComponent(j.first);t.face.replaceChildren(E('img',{src:t.pic,alt:''}))}
 if(j.state==='done')t.pct.replaceChildren(S(TICK));else if(j.state==='failed')t.pct.replaceChildren(S(WARN))
 t.state.textContent=j.state==='sending'?T('Adding…'):j.state==='waiting'?T('Waiting')+(j.left?'، '.replace('،',LANG==='ar'?'،':',')+clock(j.left):''):live?(many?T(j.state==='making'?`Making page ${Math.min(j.total,j.made+1)} of ${j.total}`:`Reading page ${Math.min(j.total,j.read+1)} of ${j.total}`)+'\n':'')+clock(j.left):j.state==='done'?(j.failed?T(`${j.failed} pages could not be read`):T('Ready. Click to open')):j.state==='stopped'?T('Stopped'):t.error
 const w=T(live?'Stop':'Remove from the dock');t.x.setAttribute('aria-label',w);t.x.title=w
 t.go.setAttribute('aria-label',`${t.name}: ${j.state==='done'?T('Ready. Click to open'):t.now+'%'}`);t.go.classList.toggle('can',!!t.first)}
// files added now stand first, then the one being read, then the rest
function order(J){const L=new Map(J.map((j,i)=>[j.id,[j.late?1:0,j.state==='reading'||j.state==='making'?0:1,i]]))
 const w=t=>L.get(t.id)||[0,0,0],T2=[...tiles.values()].sort((a,b)=>{const x=w(a),y=w(b);return x[0]-y[0]||(x[0]?x[1]-y[1]:0)||(x[0]?x[2]-y[2]:0)})
 if(T2.some((t,i)=>t.el!==rowOf.children[i])&&!rowOf.querySelector('.gone')){for(const t of T2)t.el.classList.add('still');rowOf.append(...T2.map(t=>t.el))}
 for(const j of J){const t=tiles.get(j.id);if(j.late&&j.state==='done'&&t&&!t.leave)t.leave=setTimeout(()=>tiles.has(t.id)&&drop_(t),6000)}}
async function poll(){let any=false,lost=false;try{const J=(await api('/api/jobs')).jobs;const ids=new Set(J.map(j=>j.id));if(!dock&&!J.some(j=>!j.late&&LIVE.has(j.state)))folded=true                    // only the backlog: stay small
  for(const j of J){let t=tiles.get(j.id);if(!t){if(!LIVE.has(j.state))continue;t=tile(j.id,j.name,j.kind);t.real=true}
   const was=t.s;paintTile(t,j);if(LIVE.has(j.state))any=true
   else if(LIVE.has(was)){t.el.classList.add('cheer');if(j.state==='done'){if(t.open&&location.hash===t.open.at&&t.first)open_(t.first);else if(!location.hash||location.hash==='#')find()}else if(j.state==='failed')say(`${t.name}: ${t.error}`)}}
  order(J)
  for(const t of[...tiles.values()])if(t.real&&!ids.has(t.id)&&LIVE.has(t.s))drop_(t)
  paintDock()}catch{lost=true}
 polling=lost?setTimeout(poll,4000):any||[...tiles.values()].some(t=>t.s==='sending')?setTimeout(poll,700):0}
const again=()=>{clearTimeout(polling);polling=setTimeout(poll,60)}
function fly(t,from){if(calm.matches||!from)return;const r=t.go.getBoundingClientRect();t.go.animate([{transform:`translate(${from[0]-r.left-r.width/2}px,${from[1]-r.top-r.height/2}px) scale(1.5)`,opacity:0},{opacity:1,offset:.25},{transform:'none',opacity:1}],{duration:620,easing:'cubic-bezier(.2,.9,.25,1.08)'})}
async function send(files,from){const single=files.length===1;folded=false;rowOf?.scrollTo({left:0,behavior:'smooth'})
 const T_=files.map((f,i)=>{const t=tile('new'+Date.now()+i,f.name.replace(/\.[^.]+$/,''),/pdf$/i.test(f.type||f.name)?'pdf':'picture',/^image\/(jpeg|png|webp)/.test(f.type)?URL.createObjectURL(f):null);t.file=f;if(single&&t.kind==='picture')t.open={at:location.hash};paintTile(t,{state:'sending',percent:0,total:1});setTimeout(()=>fly(t,from),20);return t})
 for(const t of T_){if(!tiles.has(t.id))continue
  try{const id=await new Promise((ok,no)=>{const x=t.xhr=new XMLHttpRequest();x.open('POST','/api/upload?name='+encodeURIComponent(t.file.name));x.upload.onprogress=e=>{if(e.lengthComputable)paintTile(t,{state:'sending',percent:Math.floor(3*e.loaded/e.total),total:1})}
    x.onload=()=>{let j={};try{j=JSON.parse(x.responseText)}catch{}x.status===200?ok(j.id):no(Error(j.error||'The reader stopped. Start it again and reload.'))};x.onerror=()=>no(Error('Failed to fetch'));x.onabort=()=>no(null);x.send(t.file)})
   tiles.delete(t.id);t.id=id;t.real=true;t.s='waiting';tiles.set(id,t);again()}
  catch(e){if(e){paintTile(t,{state:'failed',percent:t.now,total:1,error:e.message});say(`${t.name}: ${t.error}`);paintDock()}}finally{t.file=t.xhr=null}}}
poll()
