'use strict';
const $=id=>document.getElementById(id);
try{document.documentElement.dataset.theme=localStorage.getItem('workanywhere-theme')||'gemini-light';}catch{}
const params=new URLSearchParams(location.hash.slice(1));
let roomId=params.get('room'),invitation=params.get('invite')||'',config={},state=null;
let stream=null,peer=null,audioContext=null,audioNode=null,cursor=0,polling=false,offered=false;
let audioQueue=[],uploading=false,audioSeq=0,asrFailed=false,executing=false,joined=false,icePending=[];
const status=text=>{$('status').textContent=text;};
async function api(path,body){
  const controller=new AbortController(),timer=setTimeout(()=>controller.abort(),60000);
  try{
    const r=await fetch(path,{signal:controller.signal,headers:body===undefined?{}:{'Content-Type':'application/json'},method:body===undefined?'GET':'POST',body:body===undefined?undefined:JSON.stringify(body)});
    if(r.status===401||r.redirected)throw new Error('登录已失效，请返回工作台登录后重新打开会议链接');
    const data=await r.json();if(!r.ok)throw new Error(data.error||'请求失败');return data;
  }finally{clearTimeout(timer);}
}
const action=(name,body={})=>api(`/api/meetings/${roomId}/${name}`,body);
function bind(id,fn){$(id).onclick=async()=>{const button=$(id);button.disabled=true;try{await fn();}catch(e){status(e.message);}finally{button.disabled=false;}};}
async function projects(){
  const wanted=$('machine').value;
  const data=await api('/api/codex/projects'+(wanted?'?machine='+encodeURIComponent(wanted):''));
  if(!$('machine').options.length){for(const m of data.machines||[])$('machine').add(new Option(m.label||m.id,m.id));$('machine').value=data.machine||'';}
  $('project').replaceChildren();for(const p of data.projects||[])$('project').add(new Option(p.name,p.id));
  $('create').disabled=!$('project').options.length;
}
function showRoom(){
  $('setup').hidden=true;$('room').hidden=false;$('notes').hidden=false;$('planSection').hidden=false;
  $('generate').hidden=true;$('end').hidden=true;
}
function inviteURL(){return location.origin+'/meetings#room='+encodeURIComponent(roomId)+'&invite='+encodeURIComponent(invitation);}
bind('create',async()=>{
  const data=await api('/api/meetings?machine='+encodeURIComponent($('machine').value),{project:$('project').value});
  roomId=data.id;invitation=data.invite;history.replaceState(null,'','#room='+roomId+'&invite='+invitation);showRoom();
  $('invite').hidden=false;$('share').hidden=!navigator.share;status('会议已创建，邀请同事加入后开始通话。');await poll();
});
bind('invite',async()=>{try{await navigator.clipboard.writeText(inviteURL());status('邀请链接已复制。');}catch{$('inviteLink').hidden=false;$('inviteLink').textContent=inviteURL();}});
bind('share',async()=>{await navigator.share({title:'和好友电话讨论',url:inviteURL()});});
$('machine').onchange=()=>projects().catch(e=>status(e.message));
function newPeer(){
  if(peer)peer.close();icePending=[];
  peer=new RTCPeerConnection({iceServers:config.ice_servers||[]});
  for(const track of stream.getTracks())peer.addTrack(track,stream);
  peer.onicecandidate=e=>{if(e.candidate)action('signal',{type:'candidate',candidate:e.candidate.toJSON()}).catch(e=>status(e.message));};
  peer.ontrack=e=>{$('remote').srcObject=e.streams[0];$('remote').hidden=false;$('remote').play().catch(()=>status('请点击音频播放按钮，开启同事的声音。'));};
  peer.onconnectionstatechange=()=>{$('connection').textContent=({connected:'语音已连接',connecting:'正在建立语音连接…',disconnected:'语音连接暂时中断',failed:'连接失败，请离开后重新加入；跨网络通话需要 TURN 中继。',closed:'通话已关闭'})[peer.connectionState]||'等待同事加入';};
}
async function offer(){
  if(!joined||offered)return;offered=true;
  try{newPeer();await peer.setLocalDescription(await peer.createOffer());await action('signal',{type:'offer',sdp:peer.localDescription});}
  catch(e){offered=false;throw e;}
}
async function signal(payload){
  if(!joined)return;
  if(payload.type==='ready'&&state?.self===state?.host){offered=false;await offer();return;}
  if(payload.type==='offer'){
    newPeer();await peer.setRemoteDescription(payload.sdp);await peer.setLocalDescription(await peer.createAnswer());
    await action('signal',{type:'answer',sdp:peer.localDescription});
  }else if(payload.type==='answer'&&peer?.signalingState==='have-local-offer'){
    await peer.setRemoteDescription(payload.sdp);
    for(const candidate of icePending)await peer.addIceCandidate(candidate);icePending=[];
  }else if(payload.type==='candidate'){
    if(peer?.remoteDescription)await peer.addIceCandidate(payload.candidate);else icePending.push(payload.candidate);
  }
}
async function upload(){
  if(uploading||asrFailed)return;uploading=true;
  try{
    while(audioQueue.length){
      const bytes=new Uint8Array(audioQueue[0]);let binary='';for(const b of bytes)binary+=String.fromCharCode(b);
      await action('audio',{seq:audioSeq,audio:btoa(binary)});audioSeq++;audioQueue.shift();
    }
  }catch(e){asrFailed=true;audioQueue=[];status('转写暂停：'+e.message+'。通话可以继续，但新发言不会进入方案。');}
  finally{uploading=false;}
}
async function beginAudio(){
  if(!config.asr)return;
  audioContext=new AudioContext();await audioContext.audioWorklet.addModule('/assets/meeting-audio.js');await audioContext.resume();
  const source=audioContext.createMediaStreamSource(stream);audioNode=new AudioWorkletNode(audioContext,'meeting-audio');
  const silence=audioContext.createGain();silence.gain.value=0;source.connect(audioNode).connect(silence).connect(audioContext.destination);
  audioSeq=0;asrFailed=false;
  audioNode.port.onmessage=e=>{if(!joined||asrFailed)return;if(audioQueue.length>=20){asrFailed=true;audioQueue=[];status('上传网络跟不上，转写已暂停，请重新加入会议。');return;}audioQueue.push(e.data);void upload();};
}
bind('join',async()=>{
  if(!$('consent').checked)throw new Error('请先勾选同意通话与转写');
  if(!navigator.mediaDevices?.getUserMedia)throw new Error('当前浏览器不支持麦克风，请用 Safari 或 Chrome 打开 HTTPS 页面');
  stream=await navigator.mediaDevices.getUserMedia({audio:{echoCancellation:true,noiseSuppression:true,autoGainControl:true},video:false});
  try{
    await action('join',{invite:invitation,consent:true});joined=true;offered=false;
    const snapshot=await api('/api/meetings/'+roomId);state=snapshot;cursor=snapshot.cursor;
    newPeer();await beginAudio();$('join').hidden=true;$('mute').hidden=false;$('leave').hidden=false;
    $('consent').disabled=true;
    if(state.self!==state.host)await action('signal',{type:'ready'});
    status(config.asr?'已加入，会议转写已启用。':'已加入语音；豆包未配置，本次不会产生转写。');await poll();
  }catch(e){await leave();throw e;}
});
bind('mute',async()=>{const track=stream?.getAudioTracks()[0];if(track){track.enabled=!track.enabled;$('mute').textContent=track.enabled?'关闭麦克风':'打开麦克风';}});
async function leave(){
  joined=false;offered=false;peer?.close();peer=null;stream?.getTracks().forEach(t=>t.stop());stream=null;
  audioNode?.disconnect();if(audioContext)await audioContext.close();audioContext=null;audioQueue=[];
  try{await action('leave');}catch{}
  $('join').hidden=false;$('mute').hidden=true;$('leave').hidden=true;$('consent').disabled=false;$('connection').textContent='已离开通话';
}
bind('leave',leave);
bind('generate',async()=>{status('正在根据已转写的会议记录生成方案…');await action('plan');await poll();status('方案已生成，确认后才会执行。');});
bind('arm',async()=>{if(!joined||asrFailed||!config.asr)throw new Error('请先加入会议并确保转写正常');await action('arm',{revision:state.revision});await poll();});
async function execute(spokenId){
  if(executing)return;executing=true;
  try{await action('execute',{revision:state.revision,...(spokenId?{spoken_id:spokenId}:{confirmed:true})});await poll();}
  finally{executing=false;}
}
bind('execute',()=>execute());
bind('end',async()=>{await leave();await action('end');await poll();});
function render(s){
  const host=s.host===s.self;
  $('invite').hidden=!host||!invitation;$('share').hidden=!host||!invitation||!navigator.share;
  $('members').replaceChildren();for(const [name,member] of Object.entries(s.members)){
    const tag=document.createElement('span');tag.className='badge';tag.textContent=name+(name===s.host?' · 主持人':'')+(member.active&&Date.now()/1000-member.seen<30?' · 已加入':' · 未连接');$('members').append(tag);
  }
  const transcript=$('transcript'),nearBottom=transcript.scrollHeight-transcript.scrollTop-transcript.clientHeight<60;
  transcript.replaceChildren();for(const t of s.transcript){const item=document.createElement('div');item.className='utterance';const speaker=document.createElement('small');speaker.textContent=t.speaker;const p=document.createElement('p');p.textContent=t.text;item.append(speaker,p);transcript.append(item);}
  if(!s.transcript.length)transcript.textContent=config.asr?'等待发言转写…':'豆包转写尚未配置。';if(nearBottom)transcript.scrollTop=transcript.scrollHeight;
  $('plan').textContent=s.plan||'尚未生成方案';$('generate').hidden=!host||s.ended||!!s.dispatch;$('generate').disabled=!config.agent||!s.transcript.length;
  $('end').hidden=!host||s.ended;$('confirmActions').hidden=!s.plan;
  $('arm').hidden=!host||!config.asr||!!s.dispatch||s.ended;$('execute').hidden=!host||!!s.dispatch||s.ended;
  $('version').textContent='方案版本 '+s.revision;$('phrase').textContent=s.arm&&s.arm.expires>Date.now()/1000?'请主持人在 60 秒内说：“'+s.arm.phrase+'”':'';
  $('dispatch').textContent=s.dispatch?({sent:'已发送到选定项目，可返回工作台查看任务。',sending:'正在发送；请勿重复操作。',uncertain:'发送结果尚不确定。请先到工作台查看是否已创建任务，系统不会自动重复发送。'})[s.dispatch.state]:'';
  if(s.asr_error)status(s.asr_error);if(s.ended){$('join').disabled=true;status('会议已结束。');}
}
async function poll(){
  if(!roomId||polling)return;polling=true;
  try{
    const s=await api('/api/meetings/'+roomId+'?after='+cursor);state=s;render(s);
    for(const item of s.signals)await signal(item.payload);cursor=s.cursor;
    if(joined&&s.self===s.host&&Object.entries(s.members).some(([u,m])=>u!==s.self&&m.active&&Date.now()/1000-m.seen<30))await offer();
    if(s.ended&&joined)await leave();
    if(s.arm&&s.self===s.host&&!s.dispatch&&s.arm.expires>Date.now()/1000){
      const normalize=t=>t.replace(/[\s，。！？,.!?]/g,'');
      const confirmation=s.transcript.find(t=>t.speaker===s.self&&t.at>=s.arm.at&&normalize(t.text)===normalize(s.arm.phrase));
      if(confirmation&&!executing)void execute(confirmation.id).catch(e=>status(e.message));
    }
  }catch(e){if(joined)status(e.message);}
  finally{polling=false;}
}
window.addEventListener('pagehide',()=>{stream?.getTracks().forEach(t=>t.stop());if(joined)fetch(`/api/meetings/${roomId}/leave`,{method:'POST',headers:{'Content-Type':'application/json'},body:'{}',keepalive:true}).catch(()=>{});});
(async()=>{
  try{config=await api('/api/meetings/config');
    const missing=[];if(!config.asr)missing.push('豆包转写未配置');if(!config.agent)missing.push('总结 API 未配置');if(!config.relay)missing.push('通话中继未配置，跨网络连接可能失败');
    status(missing.length?missing.join('；'):'语音、转写和总结服务已配置。');
    if(roomId){showRoom();await poll();}else await projects();
    setInterval(()=>void poll(),1200);
  }catch(e){status(e.message);}
})();
