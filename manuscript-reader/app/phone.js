// ---- the name of the project, the private link and the Telegram bot
let phoneTick
function phone_(){const box=E('div',{id:'phone'},E('h3',{},'On your phone'));if(!['localhost','127.0.0.1'].includes(location.hostname)){box.append(E('p',{class:'note'},'These settings can be changed only at the computer.'));return box}
 const name=E('input',{id:'pname',dir:'auto',maxlength:60});name.value=NAME_
 const live=E('div',{}),act=(d,after)=>guard(async()=>{const s=await api('/api/share',d());draw(s);if(after)say(after)})
 box.append(E('div',{class:'row'},E('label',{for:'pname'},'The name of this project'),name,E('button',{onclick:guard(async()=>{named((await api('/api/name',{name:name.value})).name);say('Saved')})},'Save the name')),
  E('p',{},'Open the app from your phone, and send pictures or PDFs to your own Telegram bot to add them.'),live)
 function draw(s){clearTimeout(phoneTick);  live.replaceChildren(E('div',{class:'card'},E('label',{class:'tick'},E('input',{type:'checkbox',...(s.on?{checked:''}:{}),onchange:e=>{const on=e.target.checked;act(()=>({do:'switch',on}))()}}),E('span',{},'Make a private link while the app is open')),
   E('p',{class:'note'},'The link goes through Cloudflare. Whoever has the whole link can see and change the collection, so keep it to yourself. It changes each time the app starts.'),
   s.on?s.link?E('div',{class:'row'},E('button',{class:'main',onclick:guard(async()=>{await navigator.clipboard.writeText(s.link);say('Copied')})},'Copy the link'),...(s.paired?[E('button',{onclick:act(()=>({do:'send'}),'Sent')},'Send it to Telegram')]:[]),E('button',{onclick:act(()=>({do:'fresh'}))},'Make a new link')):E('p',{class:s.state==='missing'?'note':'wait busy'},s.state==='missing'?'Cloudflared is not installed on this computer, so no link can be made.':s.error||'Making the link…'):'',...(s.trouble?[E('p',{class:'note'},s.trouble)]:[])))
  if((s.on&&!s.link&&s.state!=='missing'))phoneTick=setTimeout(again,3000)}
 const again=async()=>{if(!live.isConnected)return;try{draw(await api('/api/share'))}catch(e){}}
 setTimeout(again);return box}
