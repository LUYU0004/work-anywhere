try { document.documentElement.dataset.theme = localStorage.getItem('workanywhere-theme') || 'gemini-light'; } catch {}
const $ = id => document.getElementById(id);
const base = '/api/team/work';
const embed=document.documentElement.dataset.embedded||'';
const embedded=Boolean(embed);
const paneMode=embed==='room';
let panelVisible=!embedded, renderedAgentStates='';
const requestPanel=embed==='1'&&new URLSearchParams(location.search).get('view')==='request';
let me, users=[], entries=[], view=requestPanel?'request':'room', roomId=null, activeRequest=null, updating=false, createMode;
if(requestPanel){$('roomsTab').hidden=true;$('welcome').hidden=true;}
let visibleRoom=null, renderedMessages='', renderedDraft='', renderedAssignments='';
const names=new Map(),draftMessages=new Map();
let renderedApprovals='', navigationRevision=0;
const stateNames={pending:'待确认',returned:'已退回修改',dispatching:'小助手分配中',submitted:'已提交执行',needs_review:'待处理',open:'讨论中',ending:'整理中',draft:'计划待确认',saved:'已存入计划',plan_error:'待重新整理'};
function report(text=''){$('status').textContent=text;}
function node(tag,text,cls){
  const el=document.createElement(tag);
  if(text!==undefined)el.textContent=text;
  if(cls)el.className=cls;
  return el;
}
async function api(path,body){
  const response=await fetch(base+path,{
    cache:'no-store',
    ...(body===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)})
  });
  if(response.status===401){location.href='/login';throw Error('请登录后重试')}
  const data=await response.json();
  if(!response.ok)throw Error(data.error||'请求失败，请重试');
  return data;
}
function bind(id,action,error=report){
  const button=$(id);
  button.addEventListener('click',async()=>{
    button.disabled=true;
    try{await action();}catch(e){error(e.message)}finally{button.disabled=false;}
  });
}
async function catalog(){
  const data=await api('');
  me=data.user;users=data.users;entries=data.items;
  names.set(me,data.display_name||me);
  for(const user of users)names.set(user.id,user.name);
  if($('orgTitle'))$('orgTitle').textContent=data.org?(data.org+' Team'):'Team';
  if($('orgSub'))$('orgSub').textContent=data.org?(data.org+' 组织协作空间'):'组织协作空间';
  document.title=(data.org?data.org+' Team':'Team')+' · Work Anywhere';
  paintCatalog();

}
function changeView(next){
  view=next;
  back();
  paintCatalog();
}
function memberCircles(members, display){
  const group=node('span',undefined,'member-circles');
  for(const [index,u] of (members||[]).entries()){
    const name=display(u)||u;
    const mark=node('span',Array.from(name)[0]||'?','member-circle tone-'+(index%5));
    mark.title=name;
    group.append(mark);
  }
  return group;
}
function tellParent(type,info={}){
  if(embedded)window.parent.postMessage({type,...info},location.origin);
}
function paintCatalog(){
  $('roomsTab').setAttribute('aria-pressed',String(view==='room'));
  $('requestsTab').setAttribute('aria-pressed',String(view==='request'));
  $('createButton').textContent=view==='room'?'新建讨论室':'发起团队请求';
  const visible=entries.filter(entry=>entry.kind===view);
  const list=$('entries');
  const signature=JSON.stringify(visible.map(e=>[e.id,e.state]));
  if(list.dataset.signature===signature)return;
  list.dataset.signature=signature;
  list.replaceChildren();
  if(!visible.length)list.append(node('p',view==='room'?'暂无讨论室':'暂无团队请求','muted'));
  for(const entry of visible){
    const title=entry.title||entry.text;
    const item=node('button',undefined,'entry');
    item.type='button';
    const label=node('span',undefined,'entry-title');
    if(entry.kind==='room'){
      label.append(memberCircles(entry.members,u=>names.get(u)));
    }
    label.append(node('span',title.length>46?title.slice(0,46)+'…':title));
    const side=node('span',undefined,'entry-side');
    side.append(node('small',stateNames[entry.state]||entry.state));
    if(entry.kind==='room'&&entry.last_text){
      const preview=node('small',(entry.last_user?((names.get(entry.last_user)||entry.last_user)+'：'):'')+entry.last_text,'entry-preview');
      side.append(preview);
    }
    item.append(label,side);
    item.onclick=()=>{
      if(embed==='1'){
        tellParent('wa-team-open',{kind:entry.kind,id:entry.id,title:entry.title||''});
        return;
      }
      void (view==='room'?openRoom(entry.id):showRequest(entry.id)).catch(e=>report(e.message));
    };
    list.append(item);
  }
}
function create(kind=view, initial={}){
  if(embed==='1'&&kind==='room'){tellParent('wa-team-create');return;}
  createMode=kind;
  const room=kind==='room';
  $('createError').textContent='';
  $('createTitle').textContent=room?'新建讨论室':'发起团队请求';
  $('submitCreate').textContent=room?'创建讨论室':'确认发送';
  for(const id of ['titleField','memberField'])$(id).hidden=!room;
  for(const id of ['recipientField','requestField'])$(id).hidden=room;
  $('roomName').value='';
  $('roomName').required=room;
  $('requestText').required=!room;
  $('requestText').value=initial.text||'';
  $('recipient').replaceChildren(new Option('选择接收人',''),...users.map(u=>new Option(u.name,u.id)));
  $('recipient').value=initial.recipient||'';
  $('members').replaceChildren();
  for(const u of users){
    const label=node('label',undefined,'person'),field=node('input');
    field.type='checkbox';field.value=u.id;label.append(field,document.createTextNode(u.name));$('members').append(label);
  }
  $('createDialog').showModal();
}
$('createForm').onsubmit=async e=>{
  e.preventDefault();
  const button=$('submitCreate'),room=createMode==='room';
  button.disabled=true;
  try{
    const data=await (room
      ? api('/rooms',{title:$('roomName').value,members:[...$('members').querySelectorAll(':checked')].map(x=>x.value)})
      : api('/requests',{recipient:$('recipient').value,text:$('requestText').value}));
    $('createDialog').close();report('');
    if(room)await openRoom(data.id);
    else{view='request';report('已发给接收人，等待确认');}
    await catalog();
  }catch(e){$('createError').textContent=e.message}
  finally{button.disabled=false;}
};
function rememberDraft(){
  if(roomId)draftMessages.set(roomId,$('message').value);
}
function back(){
  rememberDraft();
  roomId=null;visibleRoom=null;activeRequest=null;
  $('room').hidden=true;$('review').hidden=true;$('welcome').hidden=false;
  $('main').classList.remove('has-room');report('');
}
async function openRoom(id){
  rememberDraft();
  roomId=id;activeRequest=null;visibleRoom=null;
  renderedMessages='';renderedDraft='';renderedAssignments='';renderedAgentStates='';renderedApprovals='';
  $('roomAgentStatus').open=!paneMode;$('message').value=draftMessages.get(id)||'';
  $('review').hidden=true;
  const room=await api('/rooms/'+id);
  if(roomId!==id)return;
  $('room').hidden=false;$('welcome').hidden=true;$('main').classList.add('has-room');
  paintRoom(room);
}
function paintRoom(room){
  visibleRoom=room;
  $('roomTitle').textContent=room.title;
  $('roomFaces').replaceChildren(memberCircles(room.members,u=>room.people[u]?.name));
  $('participants').textContent=room.members.map(u=>room.people[u].name).join('、');
  const onDuty=(room.standby||[]).map(u=>room.people[u]?.name).filter(Boolean);
  $('standby').textContent=room.state==='open'&&onDuty.length?onDuty.length+' 位小助手待命 · '+onDuty.join('、'):'';
  renderAgentStates(room);
  renderApprovals(room);
  const allowEnd=room.host===me&&['open','plan_error'].includes(room.state);
  $('endRoom').hidden=!allowEnd;
  $('endRoom').textContent=room.state==='plan_error'?'重新整理计划':'结束并整理';
  $('composer').hidden=room.state!=='open';
  const signature=JSON.stringify(room.messages);
  if(renderedMessages!==signature){
    const list=$('messages'),follow=!renderedMessages||list.scrollHeight-list.scrollTop-list.clientHeight<100;
    renderedMessages=signature;list.replaceChildren();
    for(const msg of room.messages){
      const member=room.people[msg.assistant_for||msg.user];
      const person=msg.assistant_for?{...member,name:member.name+'的小助手'}:member;
      const item=node('article',undefined,msg.user?(msg.user===me?'message own':'message'):'message agent');
      const face=node('span',person.name.slice(0,1),'face');
      if(person.avatar){
        const img=node('img');img.alt='';img.src=person.avatar;
        face.replaceChildren(img);
      }
      const bubble=node('div',undefined,'bubble'),line=node('div',undefined,'byline');
      line.append(node('strong',person.name),node('small',new Date(msg.at*1000).toLocaleTimeString([], {hour:'2-digit',minute:'2-digit'})));
      bubble.append(line,node('p',msg.text,'content'));item.append(face,bubble);list.append(item);
    }
    if(follow)list.scrollTop=list.scrollHeight;
  }
  $('agentStatus').textContent=room.state==='ending'?'小助手正在整理纪要和计划…'
    : room.state==='plan_error'?'计划生成暂未完成，主持人可以重试。'
    : room.busy&&room.draft&&!room.packages?'小助手正在整理分工和时间…'
    : room.package_error||'';
  $('draft').hidden=!room.draft;
  if(room.draft){
    const draftSignature=JSON.stringify(room.draft);
    if(renderedDraft!==draftSignature){
      renderedDraft=draftSignature;
      $('summary').textContent=room.draft.summary;
      $('proposedTasks').textContent=room.draft.tasks.map(t=>'• '+t).join('\n');
    }
    $('proposedTasks').hidden=Boolean(room.packages||room.assignments);
    renderAssignments(room);
    $('suggestWork').hidden=room.host!==me||Boolean(room.packages||room.assignments)||room.busy;
    $('assignWork').hidden=room.host!==me||!room.packages||Boolean(room.assignments);
    $('openPlan').hidden=!room.assignments?.some(p=>p.assignee===me)&&!(room.host===me&&room.state==='saved'&&!room.assignments);
  }
}
const activityLabels={standby:'待命',offline:'未在场',thinking:'正在准备发言',planning:'正在整理计划',ended:'会议已结束'};
const taskActivityLabels={pending:'待执行',awaiting_confirmation:'待负责人确认',planning:'正在选择会话',planned:'已选定会话',queued:'排队中',running:'执行中',done:'已完成',failed:'执行失败',need_human:'待人工处理',unavailable:'计划项不可用',transferred:'已分配'};
function renderAgentStates(room){
  const status=room.agent_status||{};
  const stamp=JSON.stringify(status);
  if(renderedAgentStates===stamp)return;
  renderedAgentStates=stamp;
  const states=$('agentStates');
  states.replaceChildren();
  let running=0,done=0,total=0;
  for(const user of room.members){
    const agent=status[user]||{};
    const row=node('div',undefined,'agent-line');
    row.append(node('strong',room.people[user].name+'的小助手'),node('small',activityLabels[agent.state]||'待同步'));
    states.append(row);
    for(const task of agent.tasks||[]){
      const state=taskActivityLabels[task.state]||'待同步';
      const progress=task.state==='running'&&task.progress?' '+task.progress+'%':'';
      const item=node('div',task.title+' · '+state+progress,'agent-task-line');
      item.dataset.state=task.state;
      states.append(item);
      total++;
      if(['planning','running','queued'].includes(task.state))running++;
      if(task.state==='done')done++;
    }
  }
  $('agentSummary').textContent=total?'小助手状态 · '+running+' 项处理中 · '+done+'/'+total+' 已完成':'小助手状态';
}
function renderApprovals(room){
  const approvals=room.pending_approvals||[];
  const signature=JSON.stringify(approvals);
  if(renderedApprovals===signature)return;
  renderedApprovals=signature;
  const container=$('roomApprovals');
  container.replaceChildren();
  for(const approval of approvals){
    const card=node('form',undefined,'approval-card');
    const actions=node('div',undefined,'row');
    const confirm=node('button','确认立即执行','primary'),sendBack=node('button','退回修改');
    confirm.type=sendBack.type='button';
    const notes=node('textarea');notes.hidden=true;notes.placeholder='填写修改意见';notes.maxLength=1200;
    notes.setAttribute('aria-label','修改意见');
    const status=node('p',undefined,'muted');
    status.setAttribute('role','status');
    async function proceed(action,body){
      confirm.disabled=sendBack.disabled=true;
      try{await api('/requests/'+approval.id+'/'+action,body);await poll();}
      catch(e){status.textContent=e.message;}
      finally{confirm.disabled=sendBack.disabled=false;}
    }
    confirm.onclick=()=>void proceed('confirm',{confirmed:true});
    sendBack.onclick=()=>{
      if(notes.hidden){notes.hidden=false;notes.focus();return}
      void proceed('return',{note:notes.value});
    };
    card.onsubmit=event=>event.preventDefault();
    actions.append(sendBack,confirm);
    card.append(node('strong','待你确认 · '+approval.title),node('p',approval.detail,'content'),notes,status,actions);
    container.append(card);
  }
}
function renderAssignments(room){
  const packs=room.assignments||room.packages||[];
  const signature=JSON.stringify([packs,Boolean(room.assignments),room.host]);
  if(signature===renderedAssignments)return;
  renderedAssignments=signature;
  const list=$('assignments');
  list.replaceChildren();
  const editable=room.host===me&&!room.assignments;
  for(const pack of packs){
    const card=node('article',undefined,'assignment stack');
    const tasks=node('ul');
    for(const index of pack.indices)tasks.append(node('li',room.draft.tasks[index-1]));
    if(editable){
      const title=node('input');title.value=pack.title;title.maxLength=220;title.dataset.field='title';
      const who=node('select');who.dataset.field='assignee';
      who.append(new Option('选择负责人',''),...room.members.map(u=>new Option(room.people[u].name,u)));
      who.value=pack.assignee;
      const due=node('input');due.type='datetime-local';due.value=pack.due;due.dataset.field='due';
      const mode=node('select');mode.dataset.field='mode';
      mode.append(new Option('加入负责人的计划','plan'),new Option('确认后立即执行','now'));
      mode.value=pack.mode;
      const fields=node('div',undefined,'assignment-fields');
      for(const [caption,input] of [['负责人',who],['截止时间（北京时间）',due],['执行方式',mode]]){
        const label=node('label',caption);label.append(input);fields.append(label);
      }
      const titleLabel=node('label','任务包名称');titleLabel.append(title);
      card.append(titleLabel,tasks,fields,node('p',pack.quote?'讨论时间依据：'+pack.quote:'小助手建议时间，可修改。','assignment-meta'));
    }else{
      const name=room.people[pack.assignee]?.name||'待确定负责人';
      const time=pack.due.replace('T',' ')+'（北京时间）';
      const mode=pack.mode==='now'?(stateNames[pack.state]||'待负责人确认执行'):'已加入负责人计划';
      card.append(node('strong',pack.title),tasks,node('p',name+' · '+time+' · '+mode,'assignment-meta'));
    }
    list.append(card);
  }
}
async function showRequest(id,revision=navigationRevision){
  const item=await api('/requests/'+id);
  if(revision!==navigationRevision)return;
  rememberDraft();roomId=null;visibleRoom=null;
  activeRequest=item;
  $('room').hidden=true;$('welcome').hidden=true;$('review').hidden=false;
  $('main').classList.add('has-room');
  $('reviewError').textContent='';
  $('reviewMeta').textContent=(names.get(item.sender)||item.sender)+' → '+(names.get(item.recipient)||item.recipient)+' · '+stateNames[item.state];
  $('reviewText').textContent=item.text;
  $('reviewResult').textContent=item.note||item.result||'';
  $('feedback').value='';$('feedbackField').hidden=true;
  const canReview=item.recipient===me&&item.state==='pending';
  $('approveRequest').hidden=$('returnRequest').hidden=!canReview;
  $('reviseRequest').hidden=!(item.sender===me&&item.state==='returned');
}
async function decide(action,body){
  const current=activeRequest;
  await api('/requests/'+current.id+'/'+action,body);
  await showRequest(current.id);
  await catalog();
}
async function poll(){
  if(updating||document.hidden||!panelVisible)return;
  updating=true;
  try{
    if(roomId){
      const target=roomId,room=await api('/rooms/'+target);
      if(target!==roomId)return;
      paintRoom(room);
      if(room.state==='open')await api('/rooms/'+target+'/assistant',{});
      if(room.host===me&&room.state==='draft'&&!room.packages&&!room.busy&&!room.package_error){
        await api('/rooms/'+target+'/suggest',{});
      }
    }else{
      await catalog();
      if(!$('review').hidden&&activeRequest?.state==='dispatching')await showRequest(activeRequest.id);
    }
  }catch(e){report(e.message)}
  finally{updating=false;}
}
$('roomsTab').onclick=()=>changeView('room');
$('requestsTab').onclick=()=>changeView('request');
$('createButton').onclick=()=>create();
$('cancelCreate').onclick=()=>$('createDialog').close();
$('closeReview').onclick=()=>paneMode?tellParent('wa-team-back'):back();
$('reviseRequest').onclick=()=>{create('request',activeRequest)};
$('roomBack').onclick=()=>{back();void poll()};
$('openPlan').onclick=event=>{if(paneMode){event.preventDefault();tellParent('wa-team-plans')}};
const reviewError=text=>{$('reviewError').textContent=text;};
bind('approveRequest',()=>decide('confirm',{confirmed:true}),reviewError);
bind('returnRequest',async()=>{
  if($('feedbackField').hidden){$('feedbackField').hidden=false;$('feedback').focus();return;}
  await decide('return',{note:$('feedback').value});
},reviewError);
bind('endRoom',async()=>{await api('/rooms/'+roomId+'/end',{});await poll()});
bind('suggestWork',async()=>{await api('/rooms/'+roomId+'/suggest',{});await poll()});
bind('assignWork',async()=>{
  const id=roomId;
  const packages=[...$('assignments').children].map(card=>Object.fromEntries(
    [...card.querySelectorAll('[data-field]')].map(field=>[field.dataset.field,field.value])
  ));
  await api('/rooms/'+id+'/assign',{confirmed:true,packages});
  await poll();
});
$('composer').onsubmit=async event=>{
  event.preventDefault();
  const el=$('message'),text=el.value,target=roomId,button=event.currentTarget.querySelector('button');
  button.disabled=true;
  try{await api('/rooms/'+target+'/message',{text});if(target===roomId&&text===el.value)el.value='';await poll();}
  catch(e){report(e.message)}finally{button.disabled=false;}
};
if(embedded)window.addEventListener('message',event=>{
  if(event.origin!==location.origin||event.source!==window.parent||event.data?.type!=='wa-team-panel')return;
  const action=event.data.action;
  if(action==='appearance'&&paneMode){
    const root=document.documentElement;
    const colors=['paper','panel','ink','muted','line','accent','wash','fill','white','userBubble','userInk','composer','composerBorder'];
    for(const name of colors){
      const value=event.data.palette?.[name];
      if(typeof value==='string'&&value.length>0&&value.length<500)root.style.setProperty('--'+name,value);
    }
    if(typeof event.data.family==='string'&&event.data.family.length<320)document.body.style.fontFamily=event.data.family;
    root.style.colorScheme=event.data.theme==='gemini-dark'?'dark':'light';
    return;
  }
  if(action==='hide'){rememberDraft();panelVisible=false;return;}
  if(action==='show'){panelVisible=true;void poll();return;}
  if(action==='open'&&paneMode&&/^[0-9a-f]{32}$/.test(event.data.id)){
    panelVisible=true;
    const target=event.data.id,kind=event.data.kind,revision=++navigationRevision;
    void (async()=>{
      try{
        if(!me)await catalog();
        if(revision!==navigationRevision)return;
        if(kind==='room')await openRoom(target);
        else if(kind==='request')await showRequest(target,revision);
      }catch(e){report(e.message)}
    })();
  }
});
if(embedded)window.parent.postMessage({type:'wa-team-ready'},location.origin);
async function openHash(){
  const raw=location.hash.slice(1);
  if(!raw)return;
  if(raw==='new-room'||raw==='new-request'){
    try{if(!me)await catalog();create(raw==='new-room'?'room':'request');history.replaceState(null,'',location.pathname);}catch(e){report(e.message)}
    return;
  }
  const [kind,id]=raw.split('=');
  if((kind==='room'||kind==='request')&&/^[0-9a-f]{32}$/.test(id||'')){
    try{
      if(!me)await catalog();
      if(kind==='room'){view='room';await openRoom(id);}
      else{view='request';await showRequest(id);}
      paintCatalog();
    }catch(e){report(e.message)}
  }
}
window.addEventListener('hashchange',()=>void openHash());
void poll().then(()=>void openHash());
setInterval(()=>{void poll()},4500);
document.addEventListener('visibilitychange',()=>{if(!document.hidden)void poll()});