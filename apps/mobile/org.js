'use strict';
// BEGIN shared language runtime
// Bind static labels before any user data is rendered. Dynamic views call
// uiText only on UI strings, never on a rendered message or a project name.
function initLanguage(labels) {
  const key = 'wa-ui-language';
  let language;
  try { language = localStorage.getItem(key) } catch {}
  let index = ['en', 'ja'].indexOf(language);
  if (index < 0) language = 'zh-CN';
  document.documentElement.lang = language;
  const origText = new WeakMap();
  const origAttrs = new WeakMap();
  const attrNames = ['aria-label','aria-description','placeholder','title','label','alt'];
  const userContentSelector = '#messages,#live,.bubble,.markdown,#threadTitle,#threadProject,.project-name,.thread-title,.thread-project,.thread-device,.file-preview-body,.inbox-detail-body,.inbox-item-preview,.feishu-doc-body,.feishu-item-title,.feishu-item-body,.goal-objective,[translate=no]';
  function translate(text) {
    if (index < 0 || typeof text !== 'string') return text;
    const source = text.trim();
    const pair = Object.hasOwn(labels, source) && labels[source];
    if (!pair) return text;
    const label = pair[index];
    const offset = text.indexOf(source);
    const before = text.slice(0, offset), after = text.slice(offset + source.length);
    return (before && label.startsWith(' ') ? before.trimEnd() : before) + label +
      (after && label.endsWith(' ') ? after.trimStart() : after);
  }
  function apply(root, live = false) {
    const walker = document.createTreeWalker(root, NodeFilter.SHOW_ELEMENT | NodeFilter.SHOW_TEXT);
    while (walker.nextNode()) {
      const node = walker.currentNode;
      if (node.nodeType === Node.TEXT_NODE) {
        const parent = node.parentElement;
        if (parent?.matches('style,script,code,pre,textarea,[translate=no]')) continue;
        if (live && parent?.closest?.(userContentSelector)) continue;
        let base = origText.get(node);
        if (base === undefined) {
          if (live || !Object.hasOwn(labels, node.data.trim())) continue;
          base = node.data;
          origText.set(node, base);
        }
        const text = translate(base);
        if (node.data !== text) node.data = text;
      } else {
        if (live && node.closest?.(userContentSelector)) continue;
        let saved = origAttrs.get(node);
        for (const attr of attrNames) {
          if (!node.hasAttribute(attr)) continue;
          let base = saved?.get(attr);
          if (base === undefined) {
            if (live) continue;
            const current = node.getAttribute(attr);
            if (!Object.hasOwn(labels, current.trim())) continue;
            base = current;
            if (!saved) { saved = new Map(); origAttrs.set(node, saved); }
            saved.set(attr, base);
          }
          const next = translate(base);
          if (node.getAttribute(attr) !== next) node.setAttribute(attr, next);
        }
        if (node.tagName === 'TEMPLATE') apply(node.content, live);
      }
    }
  }
  apply(document);
  const select = document.getElementById('uiLanguage');
  if (select) {
    select.value = language;
    select.onchange = () => {
      const next = select.value;
      let stored = language;
      try { stored = localStorage.getItem(key) || language } catch {}
      if (next === language && next === stored) return;
      if (translate.beforeChange && !translate.beforeChange()) {
        select.value = language;
        return;
      }
      try { localStorage.setItem(key, next) }
      catch {
        select.value = language;
        alert(translate('无法保存语言设置，请允许浏览器使用本地存储。'));
        return;
      }
      window.queueUiLanguagePreference?.(next);
      location.reload();
    };
  }
  translate.setLanguage = next => {
    const normalized = ['en', 'ja'].includes(next) ? next : 'zh-CN';
    if (select) select.value = normalized;
    if (normalized === language) return false;
    language = normalized;
    index = ['en', 'ja'].indexOf(language);
    document.documentElement.lang = language;
    apply(document, true);
    return true;
  };
  translate.locale = () => language;
  translate.format = (source, values) => translate(source).replace(/[{](\w+)[}]/g,
    (token, name) => Object.hasOwn(values, name) ? String(values[name]) : token);
  translate.applyLabels = apply;
  return translate;
}
// END shared language runtime
const uiText = initLanguage({
  "我的组织 · Work Anywhere": ["My organization · Work Anywhere", "私の組織 · Work Anywhere"],
  "我的组织": ["My organization", "私の組織"],
  "返回工作台": ["Back to workspace", "ワークスペースに戻る"],
  "正在加载组织信息…": ["Loading organization…", "組織情報を読み込み中…"],
  "组织成员": ["Members", "メンバー"],
  "组织会议": ["Meetings", "会議"],
  "刷新": ["Refresh", "更新"],
  "加载中…": ["Loading…", "読み込み中…"],
  "进入会议页发起会议": ["Open meetings to start one", "会議ページで会議を開始"],
  "Team 协作": ["Team collaboration", "チーム連携"],
  "正在加载 Team…": ["Loading Team…", "チームを読み込み中…"],
  "打开 Team 工作区": ["Open Team workspace", "チームワークスペースを開く"],
  "发起讨论": ["Start discussion", "ディスカッションを開始"],
  "发起团队请求": ["Send team request", "チームリクエストを送信"],
  "讨论室": ["Rooms", "ルーム"],
  "团队请求": ["Requests", "リクエスト"],
  "暂无 Team 讨论室": ["No Team rooms yet", "チームルームはまだありません"],
  "暂无待处理请求": ["No pending requests", "未処理のリクエストはありません"],
  "（我）": [" (me)", "（自分）"],
  "名成员": ["members", "名"],
  "你还没有加入组织": ["You are not in an organization yet", "まだ組織に参加していません"],
  "加入组织后可使用 Team 协作": ["Join an organization to use Team collaboration", "組織に参加するとチーム連携を利用できます"],
  "暂无进行中的组织会议": ["No ongoing organization meetings", "開催中の組織会議はありません"],
  "人进行中": ["active", "人が参加中"],
  "加载失败，请稍后重试。": ["Could not load. Try again later.", "読み込めませんでした。後でもう一度お試しください。"],
  "登录已失效，请返回工作台登录后重新打开": ["Sign in to the workspace and reopen", "再ログインして開き直してください"],
  "通过 6 位邀请码加入组织": ["Join an organization with a 6-digit code", "6桁の招待コードで組織に参加"],
  "向组织成员获取 6 位一次性邀请码，输入后即可加入组织并使用 Team 协作与组织会议。": ["Ask an organization member for a one-time 6-digit invite code to join Team and organization meetings.", "組織メンバーから使い捨ての6桁コードを受け取り、チーム連携や会議に参加します。"],
  "6 位邀请码": ["6-digit code", "6桁のコード"],
  "加入组织": ["Join organization", "組織に参加"],
  "生成 6 位邀请码": ["Create 6-digit invite code", "6桁の招待コードを発行"],
  "作废邀请码": ["Revoke codes", "コードを無効化"],
  "复制": ["Copy", "コピー"],
  "已复制邀请码": ["Invite code copied", "招待コードをコピーしました"],
  "15 分钟内有效 · 一次性使用 · 输错 5 次自动失效": ["Valid for 15 minutes · single-use · expires after 5 wrong tries", "15分間有効・1回限り・5回失敗で自動失効"],
  "已作废当前所有未使用的邀请码": ["Revoked all unused invite codes", "未使用の招待コードをすべて無効化しました"],
  "已成功加入组织": ["Joined organization", "組織に参加しました"],
  "返回我的设备": ["Back to my devices", "デバイス一覧に戻る"]
});
const $ = id => document.getElementById(id);
try { document.documentElement.dataset.theme = localStorage.getItem('workanywhere-theme') || 'gemini-light'; } catch {}
async function api(path, body) {
  const controller = new AbortController(), timer = setTimeout(() => controller.abort(), 30000);
  try {
    const r = await fetch(path, {
      signal: controller.signal,
      ...(body !== undefined ? { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) } : {})
    });
    if (r.status === 401 || r.redirected) throw new Error(uiText('登录已失效，请返回工作台登录后重新打开'));
    const data = await r.json();
    if (!r.ok) throw new Error(data.error || uiText('加载失败，请稍后重试。'));
    return data;
  } finally { clearTimeout(timer); }
}
function render(data) {
  const joined = Boolean(data.org);
  $('orgName').textContent = data.org || uiText('我的组织');
  document.title = (data.org || uiText('我的组织')) + ' · Work Anywhere';
  $('status').textContent = joined ? '' : uiText('你还没有加入组织');
  $('status').hidden = joined;
  if ($('backHome') && data.connect_member) {
    $('backHome').href = '/connect/';
    $('backHome').textContent = uiText('返回我的设备');
  }
  if ($('joinOrgCard')) $('joinOrgCard').hidden = joined;
  if ($('createInvite')) $('createInvite').hidden = !joined;
  if ($('revokeInvites')) $('revokeInvites').hidden = !(joined && (data.active_invites > 0 || ($('inviteBox') && !$('inviteBox').hidden)));
  $('members').replaceChildren();
  for (const member of data.members || []) {
    const tag = document.createElement('span');
    tag.className = 'badge';
    tag.textContent = member.name + (member.id === data.self ? uiText('（我）') : '');
    $('members').append(tag);
  }
  $('memberCount').textContent = (data.members || []).length + ' ' + uiText('名成员');
  const box = $('meetings');
  box.replaceChildren();
  if (!(data.meetings || []).length) {
    const p = document.createElement('p');
    p.className = 'muted';
    p.textContent = uiText('暂无进行中的组织会议');
    box.append(p);
    return;
  }
  for (const meeting of data.meetings) {
    const link = document.createElement('a');
    link.className = 'meeting-item';
    link.href = '/meetings#room=' + encodeURIComponent(meeting.id);
    link.textContent = (meeting.host_name || meeting.host) + ' · ' + uiText('加入会议');
    const meta = document.createElement('small');
    meta.textContent = meeting.active_count + '/' + meeting.member_count + ' ' + uiText('人进行中');
    link.append(meta);
    box.append(link);
  }
}
function renderTeam(data) {
  const box = $('teamEntries');
  const summary = $('teamSummary');
  const items = (data && data.items) || [];
  const rooms = items.filter(item => item.kind === 'room');
  const requests = items.filter(item => item.kind === 'request' && item.recipient === data.user && item.state === 'pending');
  summary.textContent = rooms.length + ' 个讨论室 · ' + requests.length + ' 个待处理请求';
  box.replaceChildren();
  const add = (title, meta, href) => {
    const link = document.createElement('a');
    link.className = 'meeting-item';
    link.href = href;
    link.textContent = title;
    const small = document.createElement('small');
    small.textContent = meta;
    link.append(small);
    box.append(link);
  };
  if (!rooms.length && !requests.length) {
    const p = document.createElement('p');
    p.className = 'muted';
    p.textContent = uiText('暂无 Team 讨论室');
    box.append(p);
    return;
  }
  for (const room of rooms.slice(0, 4)) {
    const labels = {open: '讨论中', ending: '整理中', draft: '计划待确认', saved: '已存入计划', plan_error: '待重新整理'};
    add(room.title, (labels[room.state] || room.state) + (room.last_text ? ' · ' + room.last_text : ''), '/team#room=' + encodeURIComponent(room.id));
  }
  for (const request of requests) {
    add('团队请求 · ' + (request.text || '').slice(0, 40), '待你确认', '/team#request=' + encodeURIComponent(request.id));
  }
}
let loading = false, lastTeam = null;
async function load(background = false) {
  if (loading || (background && document.hidden)) return;
  loading = true;
  try {
    const org = await api('/api/org');
    render(org);
    if (!org.org) {
      $('teamSummary').textContent = uiText('加入组织后可使用 Team 协作');
      $('teamEntries').replaceChildren();
      return;
    }
    try {
      const team = await api('/api/team/work');
      lastTeam = team;
      renderTeam(lastTeam);
    } catch (e) {
      if (!lastTeam) {
        $('teamSummary').textContent = e.message || uiText('加载失败，请稍后重试。');
        $('teamEntries').replaceChildren();
      }
    }
  } catch (e) { if (!background) { $('status').hidden = false; $('status').textContent = e.message; } }
  finally { loading = false; }
}
$('refresh').onclick = () => void load();
$('teamRefresh').onclick = () => void load();
if ($('createInvite')) {
  $('createInvite').onclick = async () => {
    $('createInvite').disabled = true;
    try {
      const res = await api('/api/org/invites', {});
      $('inviteCode').textContent = res.code;
      $('inviteMeta').textContent = uiText('15 分钟内有效 · 一次性使用 · 输错 5 次自动失效');
      $('inviteBox').hidden = false;
      $('revokeInvites').hidden = false;
    } catch (e) {
      $('status').hidden = false;
      $('status').textContent = e.message;
    } finally {
      $('createInvite').disabled = false;
    }
  };
}
if ($('copyInvite')) {
  $('copyInvite').onclick = async () => {
    const code = $('inviteCode').textContent.trim();
    if (!code) return;
    try {
      await navigator.clipboard.writeText(code);
      $('inviteMeta').textContent = uiText('已复制邀请码') + ' · ' + uiText('15 分钟内有效 · 一次性使用 · 输错 5 次自动失效');
    } catch {}
  };
}
if ($('revokeInvites')) {
  $('revokeInvites').onclick = async () => {
    $('revokeInvites').disabled = true;
    try {
      await api('/api/org/invites/revoke', {});
      $('inviteBox').hidden = true;
      $('inviteCode').textContent = '';
      $('revokeInvites').hidden = true;
      $('status').hidden = false;
      $('status').textContent = uiText('已作废当前所有未使用的邀请码');
    } catch (e) {
      $('status').hidden = false;
      $('status').textContent = e.message;
    } finally {
      $('revokeInvites').disabled = false;
    }
  };
}
if ($('joinOrgForm')) {
  $('joinOrgForm').onsubmit = async event => {
    event.preventDefault();
    const code = $('joinOrgCode').value.trim();
    $('joinOrgBtn').disabled = true;
    $('joinOrgStatus').textContent = '';
    try {
      await api('/api/org/join', { code });
      $('joinOrgCode').value = '';
      $('joinOrgStatus').textContent = uiText('已成功加入组织');
      await load();
    } catch (e) {
      $('joinOrgStatus').textContent = e.message;
    } finally {
      $('joinOrgBtn').disabled = false;
    }
  };
}
void load();
setInterval(() => void load(true), 5000);
document.addEventListener('visibilitychange', () => { if (!document.hidden) void load(true); });
