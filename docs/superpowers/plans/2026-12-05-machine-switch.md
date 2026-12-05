# 多机器切换 — 实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 同一个登录账号连接多台机器（217、218）：云端按 `?machine=<id>` 转发到对应桥接，网页侧栏顶部按机器切换，另一台机器有任务在跑或刚跑完时，切换按钮上显示提醒。

**Architecture:** 云端 `services/api/app.py` 用一个函数 `workspace_machines()` 把账号条目解析成机器列表，所有 `/api/codex/*` 请求都经 `machine_target()` 选择桥接，`/api/codex/projects` 的响应附带 `machines` 和 `machine`。网页 `apps/mobile/index.html` 保存机器列表和当前机器。`api()` 和实时事件的地址经 `machineUrl()` 带上 `machine`。切换时 `useMachine()` 取消旧机器的读请求并换用这台机器的本地数据。`pollOtherMachines()` 每 60 秒读一次其他机器的列表，只更新切换按钮。

**Tech Stack:** Python 3 标准库（`http.server`、`unittest`）；原生 HTML/CSS/JS；Playwright 浏览器测试。设计文档：`docs/superpowers/specs/2026-12-05-machine-switch-design.md`。

## Global Constraints

- 只改 `services/api/app.py`、`services/api/README.md`、`apps/mobile/index.html`、`docs/claude-218.md`，新增 `scripts/test_api_machines.py`、`scripts/test_mobile_machines.cjs`。桥接（`services/bridge/`）和 nginx 不改。
- 查询参数名为 `machine`。机器 `id` 为 1 到 16 个字符，只能是字母、数字、`-`、`_`。旧格式的条目视为一台机器，`id` 为 `default`。
- 文案必须与下面完全一致：「没有这台机器」「此工作区尚未绑定电脑」「<名> 已连接」「<名> 未连接」「<名> 未连接 · 重试」「正在连接 <名>…」「正在读取 <名> 的会话…」「新建任务 · <名>」「●N」「N 新」「离线」。`<名>` 是机器的显示名，`N` 是数字，分隔符一律为「空格 · 空格」。
- 浏览器存储键：机器列表 `workanywhere-machines`，当前机器 `workanywhere-machine`。按机器分开的键，列表里第一台沿用原名，其他机器在原名后加 `:<id>`。
- 后台查询其他机器的间隔为 60000 毫秒。
- 只有一台机器时（管理员；`jontyhuang` 在管理员改配置之前），页面和请求与现在完全相同：不显示切换按钮，请求不带 `machine`。
- 现有测试不改，全部通过。
- `services/api/app.py` 和 `apps/mobile/index.html` 使用 CRLF 换行，每个任务提交前运行下面的「换行规范化」。

## 开始之前

1. 在新分支 `machine-switch` 上实施，建议用 `superpowers:using-git-worktrees` 新建 `.worktrees/machine-switch`。Task 1 不依赖 CLI 模式简化，可以先做。

2. **Task 2 开始前**，CLI 模式简化必须已经合并进 main，并且本分支已经合入这个 main。检查方法如下，三个函数都要找到，即输出为 3：

   ```sh
   git merge main
   grep -c "function cliMode()\|function folderProjects(\|async function submitDirect(" apps/mobile/index.html
   ```

   输出不是 3，说明 CLI 模式简化还没有合并，停下来告诉用户。

3. 本计划每个「找到」的原文都必须在文件里恰好出现一次（写明「共 N 处」的除外）。找不到或出现多次，说明代码在本计划写成后又改过：停下来报告，不要自己猜。

4. Python 测试用 `/home/jghuang/anaconda3/bin/python3`：

   ```sh
   /home/jghuang/anaconda3/bin/python3 -m unittest discover -s scripts -p 'test_*.py'
   /home/jghuang/anaconda3/bin/python3 -m unittest discover -s services/runner -p 'test_*.py'
   ```

5. 浏览器测试环境（每个新终端都要设置）和全部浏览器测试：

   ```sh
   export PLAYWRIGHT_MODULE=/tmp/workanywhere-browser-check/node_modules/playwright
   export CHROME_PATH=/home/jghuang/.cache/ms-playwright/chromium-1234/chrome-linux64/chrome
   for t in scripts/test_*.cjs; do timeout 120 node "$t" >/dev/null 2>&1 && echo "ok   $t" || echo "FAIL $t"; done
   ```

6. 换行规范化（编辑工具可能写入 LF）：

   ```sh
   /home/jghuang/anaconda3/bin/python3 - <<'EOF'
   from pathlib import Path
   for name in ('services/api/app.py', 'apps/mobile/index.html'):
       p = Path(name)
       p.write_bytes(p.read_bytes().replace(b'\r\n', b'\n').replace(b'\n', b'\r\n'))
   EOF
   ```

## 文件

- Modify: `services/api/app.py` — 机器列表解析（新增模块级函数）、`Handler` 的桥接选择、实时事件转发、根路径等待页、两个 POST 路由的路径匹配。
- Modify: `services/api/README.md` — 说明按账号和机器转发。
- Create: `scripts/test_api_machines.py` — 用两个假桥接测试云端转发。
- Modify: `apps/mobile/index.html` — 侧栏标记和样式、机器状态、`api()`、本地数据键名、任务跟踪、`loadProjects()`、连接状态、新建弹窗标题、切换和提醒。
- Create: `scripts/test_mobile_machines.cjs` — 页面的机器切换和提醒。
- Modify: `docs/claude-218.md` — 待办里的多机器路由改为「代码已完成，等待发布」。

---

### Task 1: 云端按机器转发

**Files:**
- Create: `scripts/test_api_machines.py`
- Modify: `services/api/app.py`
- Modify: `services/api/README.md`

**Interfaces:**
- Produces（供 Task 2 的页面使用的 HTTP 约定）：
  - 所有 `/api/codex/*`（GET、两个 POST、`/api/codex/events`）接受查询参数 `machine`。不带时走第一台机器；不在本账号列表里或格式不合格时返回 404，正文为 `{"error": "没有这台机器", "machines": [{id, label}, ...]}`。
  - `GET /api/codex/projects` 的响应（包括机器离线时的 503）附带 `machines: [{id, label}]` 和 `machine: <实际使用的 id>`。
  - 一台合格的机器都没有时，返回 503 `{"error": "此工作区尚未绑定电脑", "online": false}`，根路径显示等待绑定页面。
- Produces（`app.py` 模块内）：
  - `workspace_machines(entry: dict) -> list[dict]`：每项为 `{"id", "label", "base": "http://127.0.0.1:<port>", "token_file": Path}`。
  - `machine_listing(machines: list[dict]) -> list[dict]`：只含 `id` 和 `label`。
  - `Handler.machines()`、`Handler.machine_target() -> (machine | None, machines, (status, body) | None)`、`Handler.bridge_request(path, payload=None, *, with_machines=False)`。删除 `Handler.bridge_target()`。

- [ ] **Step 1: 写失败的测试**

创建 `scripts/test_api_machines.py`：

```python
import importlib.util
import json
import os
from pathlib import Path
import socket
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
THREAD = '0f6c7d9e-1a2b-4c3d-8e9f-0a1b2c3d4e5f'
JOB = 'a' * 32


class FakeBridge:
    """A bridge that answers every request with its own name and records what it was asked."""

    def __init__(self, name, token_file):
        self.name, self.token = name, Path(token_file).read_text().strip()
        self.seen = []
        bridge = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def reply(self):
                bridge.seen.append((self.command, self.path, self.headers.get('X-Voiceide-Bridge-Token')))
                if self.command == 'POST':
                    self.rfile.read(int(self.headers.get('Content-Length', '0')))
                if self.path.startswith('/events'):
                    body, kind = ('event: ready\ndata: {"bridge": "%s"}\n\n' % bridge.name).encode(), 'text/event-stream'
                else:
                    body, kind = json.dumps({'bridge': bridge.name, 'device': bridge.name, 'projects': []}).encode(), 'application/json'
                self.send_response(200)
                self.send_header('Content-Type', kind)
                self.send_header('Content-Length', str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            do_GET = reply
            do_POST = reply

        self.server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def close(self):
        self.server.shutdown()
        self.server.server_close()


def closed_port():
    with socket.socket() as sock:
        sock.bind(('127.0.0.1', 0))
        return sock.getsockname()[1]


class MachineRoutingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        self.token217, self.token218 = root / 'token-217', root / 'token-218'
        self.token217.write_text('secret-217\n')
        self.token218.write_text('secret-218\n')
        self.b217, self.b218 = FakeBridge('217', self.token217), FakeBridge('218', self.token218)
        self.workspaces = root / 'workspaces.json'
        self.use({'jontyhuang': {'machines': [self.machine('217'), self.machine('218')]}})
        with patch.dict(os.environ, VOICEIDE_WORKSPACES=str(self.workspaces)):
            spec = importlib.util.spec_from_file_location('api_machines_test', ROOT / 'services/api/app.py')
            self.app = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(self.app)
        self.api = self.app.ApiHTTPServer(('127.0.0.1', 0), self.app.Handler)
        threading.Thread(target=self.api.serve_forever, daemon=True).start()

    def tearDown(self):
        self.api.shutdown()
        self.api.server_close()
        self.b217.close()
        self.b218.close()
        self.tmp.cleanup()

    def machine(self, name, **changes):
        bridge, token = (self.b217, self.token217) if name == '217' else (self.b218, self.token218)
        return {'id': name, 'label': name, 'bridge_port': bridge.port, 'bridge_token_file': str(token), **changes}

    def use(self, workspaces):
        self.workspaces.write_text(json.dumps(workspaces), encoding='utf-8')

    def call(self, path, payload=None, user='jontyhuang'):
        """Return (status, raw body text) the way nginx would forward the request."""
        headers = {'X-WorkAnywhere-User': user}
        body = None
        if payload is not None:
            body = json.dumps(payload).encode()
            headers['Content-Type'] = 'application/json'
        request = urllib.request.Request(f'http://127.0.0.1:{self.api.server_address[1]}{path}', data=body, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=10) as response:
                return response.status, response.read().decode('utf-8')
        except urllib.error.HTTPError as error:
            return error.code, error.read().decode('utf-8')

    def call_json(self, path, payload=None, user='jontyhuang'):
        status, text = self.call(path, payload, user)
        return status, json.loads(text)

    def test_old_format_is_one_machine_called_default(self):
        self.use({'solo': {'bridge_port': self.b217.port, 'bridge_token_file': str(self.token217)}})
        status, data = self.call_json('/api/codex/projects', user='solo')
        self.assertEqual(status, 200)
        self.assertEqual(data['bridge'], '217')
        self.assertEqual(data['machines'], [{'id': 'default', 'label': 'default'}])
        self.assertEqual(data['machine'], 'default')

    def test_without_machine_the_first_machine_answers(self):
        status, data = self.call_json('/api/codex/projects')
        self.assertEqual(status, 200)
        self.assertEqual(data['bridge'], '217')
        self.assertEqual(data['machines'], [{'id': '217', 'label': '217'}, {'id': '218', 'label': '218'}])
        self.assertEqual(data['machine'], '217')
        self.assertEqual(self.b218.seen, [])

    def test_machine_parameter_routes_every_read(self):
        for path in ('/api/codex/projects', '/api/codex/usage', '/api/codex/models',
                     f'/api/codex/threads/{THREAD}?limit=5', f'/api/codex/jobs/{JOB}?after=0'):
            status, data = self.call_json(path + ('&' if '?' in path else '?') + 'machine=218')
            self.assertEqual((status, data['bridge']), (200, '218'), path)
        self.assertEqual(self.b217.seen, [])
        self.assertEqual([seen[1] for seen in self.b218.seen],
                         ['/projects', '/usage', '/models', f'/threads/{THREAD}?limit=5', f'/jobs/{JOB}?after=0'])
        self.assertTrue(all(seen[2] == 'secret-218' for seen in self.b218.seen), 'each bridge gets its own token')

    def test_machine_parameter_routes_both_submissions(self):
        task = {'confirmed': True, 'text': 'hello'}
        for path in (f'/api/codex/projects/{THREAD}/threads?machine=218', f'/api/codex/threads/{THREAD}/turns?machine=218'):
            status, data = self.call_json(path, task)
            self.assertEqual((status, data['bridge']), (200, '218'), path)
        self.assertEqual([seen[:2] for seen in self.b218.seen],
                         [('POST', f'/projects/{THREAD}/threads'), ('POST', f'/threads/{THREAD}/turns')])
        self.assertEqual(self.b217.seen, [])

    def test_machine_parameter_routes_live_events(self):
        status, text = self.call(f'/api/codex/events?thread={THREAD}&machine=218')
        self.assertEqual(status, 200)
        self.assertIn('"bridge": "218"', text)
        self.assertEqual(self.b218.seen[0][1], f'/events?thread={THREAD}')
        self.assertEqual(self.b217.seen, [])

    def test_unknown_or_malformed_machine_is_404_with_the_list(self):
        listing = [{'id': '217', 'label': '217'}, {'id': '218', 'label': '218'}]
        for path in ('/api/codex/projects?machine=219', '/api/codex/projects?machine=..%2F217',
                     f'/api/codex/events?thread={THREAD}&machine=219'):
            status, data = self.call_json(path)
            self.assertEqual(status, 404, path)
            self.assertEqual(data, {'error': '没有这台机器', 'machines': listing}, path)
        status, data = self.call_json(f'/api/codex/threads/{THREAD}/turns?machine=219', {'confirmed': True, 'text': 'hi'})
        self.assertEqual((status, data['machines']), (404, listing))
        self.assertEqual(self.b217.seen + self.b218.seen, [])

    def test_offline_machine_is_503_with_the_list(self):
        self.use({'jontyhuang': {'machines': [self.machine('217'), self.machine('218', bridge_port=closed_port())]}})
        status, data = self.call_json('/api/codex/projects?machine=218')
        self.assertEqual(status, 503)
        self.assertEqual(data['machine'], '218')
        self.assertEqual([m['id'] for m in data['machines']], ['217', '218'])

    def test_answers_never_show_ports_or_token_paths(self):
        for path in ('/api/codex/projects', '/api/codex/projects?machine=218', '/api/codex/projects?machine=219'):
            status, text = self.call(path)
            for secret in (str(self.b217.port), str(self.b218.port), str(self.token217), str(self.token218), 'bridge_port', 'secret-'):
                self.assertNotIn(secret, text, path)

    def test_bad_entries_are_skipped_and_the_first_duplicate_wins(self):
        self.use({'jontyhuang': {'machines': [
            self.machine('217', id='bad id!'),
            self.machine('217', bridge_port=80),
            self.machine('217', bridge_token_file=None),
            'not a machine',
            self.machine('218', label=None),
            self.machine('217', id='218'),
        ]}})
        status, data = self.call_json('/api/codex/projects')
        self.assertEqual(status, 200)
        self.assertEqual(data['machines'], [{'id': '218', 'label': '218'}], 'label falls back to id')
        self.assertEqual(data['bridge'], '218')

    def test_no_valid_machine_waits_for_a_computer(self):
        self.use({'jontyhuang': {'machines': [self.machine('217', bridge_port='18998')]}})
        status, data = self.call_json('/api/codex/projects')
        self.assertEqual((status, data['error']), (503, '此工作区尚未绑定电脑'))
        status, text = self.call('/')
        self.assertEqual(status, 200)
        self.assertIn('等待绑定你的电脑', text)


if __name__ == '__main__':
    unittest.main()
```

- [ ] **Step 2: 确认测试失败**

Run: `/home/jghuang/anaconda3/bin/python3 -m unittest scripts/test_api_machines.py`
Expected: FAIL，10 项中 8 项失败或出错（例如 `KeyError: 'machines'`，以及 `503 != 404`）。

- [ ] **Step 3: 解析机器列表**

在 `services/api/app.py` 中找到：

```python
LAUNCH_LOCK = threading.Lock()
```

改为：

```python
LAUNCH_LOCK = threading.Lock()
MACHINE_ID = re.compile(r"[A-Za-z0-9_-]{1,16}")


def workspace_machines(entry: dict) -> list[dict]:
    """The bridges one account can reach, in config order.

    An entry is either {"machines": [{id, label, bridge_port, bridge_token_file}, ...]} or the older
    single-bridge form {bridge_port, bridge_token_file}, which counts as one machine called "default".
    Entries that do not validate are skipped; when an id repeats, the first one wins.
    """
    raw = entry.get("machines")
    if raw is None:
        raw = [{"id": "default", "bridge_port": entry.get("bridge_port"),
                "bridge_token_file": entry.get("bridge_token_file")}]
    machines, seen = [], set()
    for item in raw if isinstance(raw, list) else []:
        if not isinstance(item, dict):
            continue
        machine_id, port, token = item.get("id"), item.get("bridge_port"), item.get("bridge_token_file")
        if (not isinstance(machine_id, str) or not MACHINE_ID.fullmatch(machine_id) or machine_id in seen
                or type(port) is not int or not 1024 <= port <= 65535 or not isinstance(token, str)):
            continue
        seen.add(machine_id)
        label = item.get("label")
        machines.append({"id": machine_id, "label": label if isinstance(label, str) and label else machine_id,
                         "base": f"http://127.0.0.1:{port}", "token_file": Path(token)})
    return machines


def machine_listing(machines: list[dict]) -> list[dict]:
    """What the page may know about the machines: never ports or token paths."""
    return [{"id": machine["id"], "label": machine["label"]} for machine in machines]
```

- [ ] **Step 4: 按机器选择桥接**

找到 `Handler` 里的这两个方法：

```python
    def bridge_target(self):
        workspace = self.workspace()
        if not workspace:
            return None
        entry = workspace[1]
        port = entry.get("bridge_port")
        token = entry.get("bridge_token_file")
        if type(port) is not int or not 1024 <= port <= 65535 or not isinstance(token, str):
            return None
        return f"http://127.0.0.1:{port}", Path(token)

    def bridge_request(self, path, payload=None):
        target = self.bridge_target()
        if not target:
            return 503, {"error": "此工作区尚未绑定电脑", "online": False}
        return bridge_request(path, payload, base=target[0], token_file=target[1])
```

改为：

```python
    def machines(self):
        workspace = self.workspace()
        return workspace_machines(workspace[1]) if workspace else []

    def machine_target(self):
        """Pick the bridge for this request's ?machine= (the first machine when it is absent).

        Returns (machine, machines, None), or (None, machines, (status, body)) when it cannot.
        """
        machines = self.machines()
        if not machines:
            return None, machines, (503, {"error": "此工作区尚未绑定电脑", "online": False})
        wanted = parse_qs(urlsplit(self.path).query).get("machine", [None])[0]
        machine = machines[0] if wanted is None else next((m for m in machines if m["id"] == wanted), None)
        if machine is None:
            return None, machines, (404, {"error": "没有这台机器", "machines": machine_listing(machines)})
        return machine, machines, None

    def bridge_request(self, path, payload=None, *, with_machines=False):
        machine, machines, error = self.machine_target()
        if error:
            return error
        code, data = bridge_request(path, payload, base=machine["base"], token_file=machine["token_file"])
        if with_machines and isinstance(data, dict):
            data = {**data, "machines": machine_listing(machines), "machine": machine["id"]}
        return code, data
```

- [ ] **Step 5: 实时事件、项目列表和等待页**

找到：

```python
        if path == '/api/codex/events':
            target = self.bridge_target()
            if not target:
                return self.send_json(503, {"error": "此工作区尚未绑定电脑", "online": False})
```

改为：

```python
        if path == '/api/codex/events':
            machine, _, error = self.machine_target()
            if error:
                return self.send_json(*error)
```

找到：

```python
                token = target[1].read_text(encoding='ascii').strip()
                request = urllib.request.Request(target[0] + '/events?' + urlencode({'thread': thread_id}),
```

改为：

```python
                token = machine["token_file"].read_text(encoding='ascii').strip()
                request = urllib.request.Request(machine["base"] + '/events?' + urlencode({'thread': thread_id}),
```

找到 `code, data = self.bridge_request("/projects")`，改为：

```python
            code, data = self.bridge_request("/projects", with_machines=True)
```

找到 `if path == "/" and not self.bridge_target():`，改为：

```python
        if path == "/" and not self.machines():
```

- [ ] **Step 6: POST 路由忽略查询参数**

在 `do_POST` 中找到：

```python
        new_match = re.fullmatch(r"/api/codex/projects/([0-9a-f-]{36})/threads", self.path)
        match = re.fullmatch(r"/api/codex/threads/([0-9a-f-]{36})/turns", self.path)
```

改为：

```python
        path = urlsplit(self.path).path
        new_match = re.fullmatch(r"/api/codex/projects/([0-9a-f-]{36})/threads", path)
        match = re.fullmatch(r"/api/codex/threads/([0-9a-f-]{36})/turns", path)
```

再找到（同一方法内，稍后几行）：

```python
        if self.path != "/api/tasks":
```

改为：

```python
        if path != "/api/tasks":
```

确认文件里已经没有 `bridge_target`：`grep -c bridge_target services/api/app.py` 输出 0。

- [ ] **Step 7: 确认测试通过**

Run: `/home/jghuang/anaconda3/bin/python3 -m unittest scripts/test_api_machines.py`
Expected: `Ran 10 tests` … `OK`（约 10 秒）。

- [ ] **Step 8: 更新 API 说明**

在 `services/api/README.md` 中找到：

```
`/api/codex/*` 通过云服务器的回环地址和 SSH 反向隧道访问 Windows 桥接服务。
```

改为：

```
`/api/codex/*` 通过云服务器的回环地址和 SSH 隧道访问登录账号自己的桥接服务。`/etc/voiceide-workspaces.json` 中，一个账号可以只有一个桥接（`bridge_port`、`bridge_token_file`），也可以用 `machines` 列出多台机器；请求带 `?machine=<id>` 时转发到那台机器，不带时转发到第一台。`/api/codex/projects` 的响应附带 `machines`（只有 `id` 和 `label`）和 `machine`。
```

- [ ] **Step 9: 全部 Python 测试**

```sh
/home/jghuang/anaconda3/bin/python3 -m unittest discover -s scripts -p 'test_*.py'
/home/jghuang/anaconda3/bin/python3 -m unittest discover -s services/runner -p 'test_*.py'
```

Expected: 两条命令都 `OK`。

- [ ] **Step 10: 换行规范化并提交**

运行「开始之前」第 6 条，然后：

```sh
git -c core.whitespace=cr-at-eol diff --check
git add services/api/app.py services/api/README.md scripts/test_api_machines.py
git commit -m "Route each request to the machine it names in one login"
```

---

### Task 2: 页面按机器发请求、分开保存并切换

开始前先完成「开始之前」第 2 条（CLI 模式简化已合并）。

**Files:**
- Create: `scripts/test_mobile_machines.cjs`
- Modify: `apps/mobile/index.html`

**Interfaces:**
- Consumes: Task 1 的 HTTP 约定（`?machine=`、`machines`、`machine`、404 的 `machines`）。
- Produces（页面全局，Task 3 使用）：
  - 变量：`machines: {id, label}[]`、`currentMachine: string`（只有一台时为空字符串）、`machineEpoch: number`、`machineRequests: Set<AbortController>`。
  - `multiMachine(): boolean`。
  - `machineKey(base: string, id = currentMachine): string`：第一台或空 `id` 返回 `base`，其他返回 `base + ':' + id`。
  - `machineUrl(path: string, id = currentMachine): string`：`id` 非空且路径以 `/api/codex/` 开头时追加 `machine=`。
  - `machineLabel(id = currentMachine): string`。
  - `saveMachineChoice()`。
  - `loadActivity(id = currentMachine): {seen, unread, runtime: Map}`、`storeActivity(state, id = currentMachine)`。
  - `api(path, options = {})`：`options.machine` 指定机器，此时切换机器不影响这个请求。不指定时属于当前机器：切换后它的读请求被取消，抛出 `error.stale === true` 的错误。HTTP 错误带 `error.status` 和 `error.data`。
  - `adoptMachines(list, active)`、`useMachine(id)`、`switchMachine(id): Promise`、`renderMachineSwitch()`。
  - `trackedJobs[jobId].machine: string`，由 `trackJob(id, info)` 和问题表单的提交写入。

- [ ] **Step 1: 写失败的测试**

创建 `scripts/test_mobile_machines.cjs`：

```js
const fs=require('fs'),assert=require('assert');
const {chromium}=require(process.env.PLAYWRIGHT_MODULE||'playwright');
// One login, several machines: the cloud lists them on every project answer and routes ?machine=<id>.
// The page shows one machine at a time, keeps each machine's caches and unread marks apart, and tells
// on the switch what the other machine is doing.
const id=n=>'00000000-0000-4000-8000-'+String(n).padStart(12,'0');
const thread=(n,title,provider,updated,extra={})=>({id:id(n),title,provider,model:'default',status:{type:'idle'},runtime_phase:'idle',queued_count:0,updated_at:updated,...extra});
const providers=[{id:'claude',name:'Claude Code',ready:true},{id:'codex',name:'Codex',ready:true},{id:'gemini',name:'Gemini',ready:true}];
const both=[{id:'217',label:'217'},{id:'218',label:'218'}];
const lists={
 '217':{provider:'multi',device:'217',providers,projects:[{id:'c-wa',name:'work-anywhere',provider:'claude',root:'/home/u/work-anywhere',threads:[thread(1,'Fix sync on 217','claude',300)]}]},
 '218':{provider:'multi',device:'218',providers,projects:[{id:'c-jev',name:'jev-rivals',provider:'claude',root:'/home/u/jev-rivals',threads:[thread(2,'Train on 218','claude',400)]}]},
};
(async()=>{
 const browser=await chromium.launch({...(process.env.CHROME_PATH?{executablePath:process.env.CHROME_PATH}:{}),headless:true});
 try{
 let machines=both;const offline=new Set(),held=new Map(),errors=[];let requests=[];
 const openPage=async(storage={})=>{
  const page=await browser.newPage({viewport:{width:1280,height:900}});page.setDefaultTimeout(5000);
  page.on('pageerror',e=>errors.push(e.message));
  await page.addInitScript(storage=>{
   window.eventUrls=[];window.EventSource=class extends EventTarget{constructor(url){super();window.eventUrls.push(url)}close(){}};
   if(!sessionStorage.getItem('test-seeded')){sessionStorage.setItem('test-seeded','1');for(const [key,value] of Object.entries(storage))localStorage.setItem(key,value)}
  },storage);
  await page.route('**/*',async route=>{
   const url=new URL(route.request().url()),path=url.pathname,machine=url.searchParams.get('machine');
   if(path==='/')return route.fulfill({contentType:'text/html',body:fs.readFileSync('apps/mobile/index.html','utf8')});
   if(path==='/assets/markdown-it.min.js')return route.fulfill({contentType:'application/javascript',body:fs.readFileSync('apps/mobile/vendor/markdown-it.min.js','utf8')});
   requests.push({path,machine,method:route.request().method()});
   const name=machine||machines[0].id;
   if(!machines.some(m=>m.id===name))return route.fulfill({status:404,json:{error:'没有这台机器',machines}});
   if(path==='/api/codex/projects'){
    if(held.has(name))await held.get(name);
    if(offline.has(name))return route.fulfill({status:503,json:{error:'本机 Codex 未连接',online:false,machines,machine:name}}).catch(()=>{});
    return route.fulfill({json:{...lists[name==='default'?'217':name],machines,machine:name}}).catch(()=>{});
   }
   if(path==='/api/codex/models')return route.fulfill({json:{models:[{id:'default',name:'默认',provider:'claude'}]}});
   if(path.startsWith('/api/codex/jobs/'))return route.fulfill({json:{status:'waiting',thread_id:id(2)}});
   if(path.startsWith('/api/codex/threads/'))return route.fulfill({json:{messages:[],next_cursor:null}});
   return route.fulfill({json:{}});
  });
  return page;
 };
 const names=page=>page.locator('#projects details.project > summary .project-name').allTextContents();
 const switchText=(page,name)=>page.locator('#machineSwitch button[data-machine="'+name+'"]').innerText();
 const pressed=page=>page.locator('#machineSwitch button[aria-pressed="true"]').getAttribute('data-machine');
 const codexRequests=()=>requests.filter(r=>r.path.startsWith('/api/codex/'));
 // Requests for the machine on screen, leaving out the background poll of the other machine's list.
 const screenRequests=other=>codexRequests().filter(r=>!(r.path==='/api/codex/projects'&&r.machine===other));

 // A single machine (the admin, or this account before the second machine is added) looks exactly as before.
 machines=[{id:'default',label:'default'}];
 let page=await openPage();await page.goto('http://workanywhere.test/');await page.waitForSelector('.project summary');
 assert.equal(await page.locator('#machineSwitch').isVisible(),false,'no switch for one machine');
 assert.ok(codexRequests().length&&codexRequests().every(r=>r.machine===null),'one machine: requests carry no machine');
 assert.ok((await page.evaluate(()=>window.eventUrls)).every(u=>!u.includes('machine=')));
 await page.close();

 // Two machines, first visit: the cloud's first machine answers, and the page remembers the list.
 machines=both;requests=[];
 page=await openPage();await page.goto('http://workanywhere.test/');await page.waitForSelector('.project summary');
 assert.equal(await page.locator('#machineSwitch').isVisible(),true);
 assert.equal(await pressed(page),'217');
 assert.deepEqual(await names(page),['work-anywhere']);
 assert.equal(await page.locator('#connection').innerText(),'217 已连接');
 assert.equal(await page.evaluate(()=>localStorage.getItem('workanywhere-machine')),'217');

 // Switching shows 218's sessions; every later request and the live events name 218.
 requests=[];
 await page.locator('#machineSwitch button[data-machine="218"]').click();
 await page.waitForFunction(()=>document.querySelector('#connection').textContent==='218 已连接');
 assert.equal(await pressed(page),'218');
 assert.deepEqual(await names(page),['jev-rivals']);
 assert.ok(screenRequests('217').length&&screenRequests('217').every(r=>r.machine==='218'),JSON.stringify(codexRequests()));
 assert.ok((await page.evaluate(()=>window.eventUrls.at(-1))).includes('machine=218'));
 await page.locator('#newButton').click();
 assert.equal(await page.locator('#newDialog h2').innerText(),'新建任务 · 218');
 await page.locator('#newCancel').click();
 // Each machine keeps its own snapshot; the first machine keeps the old key names.
 const keys=await page.evaluate(()=>Object.keys(localStorage));
 assert.ok(keys.includes('workanywhere-swr-projects')&&keys.includes('workanywhere-swr-projects:218'),keys.join());

 // The choice survives a reload.
 requests=[];await page.reload();await page.waitForSelector('.project summary');
 assert.equal(await pressed(page),'218');
 assert.ok(screenRequests('217').length&&screenRequests('217').every(r=>r.machine==='218'),'after reload requests still go to 218');
 assert.deepEqual(await names(page),['jev-rivals']);

 // A slow answer from the machine just left never lands on the new machine's screen.
 let release;held.set('218',new Promise(resolve=>release=resolve));
 await page.evaluate(()=>queueSync({projects:true}));await page.waitForTimeout(200);
 await page.locator('#machineSwitch button[data-machine="217"]').click();
 await page.waitForFunction(()=>document.querySelector('#connection').textContent==='217 已连接');
 release();held.delete('218');await page.waitForTimeout(300);
 assert.deepEqual(await names(page),['work-anywhere'],'218 answer arriving late is dropped');
 assert.equal(await page.locator('#connection').innerText(),'217 已连接');

 // A job sent on 218 is still polled on 218 after switching to 217, so it is not reported as lost.
 await page.locator('#machineSwitch button[data-machine="218"]').click();
 await page.waitForFunction(()=>document.querySelector('#connection').textContent==='218 已连接');
 await page.evaluate(()=>{jobId='b'.repeat(32);jobThreadId=null;jobIsNew=false;jobProjectId=null;return pollJob()});
 assert.equal(await page.evaluate(()=>trackedJobs['b'.repeat(32)].machine),'218');
 await page.locator('#machineSwitch button[data-machine="217"]').click();
 await page.waitForFunction(()=>document.querySelector('#connection').textContent==='217 已连接');
 requests=[];await page.evaluate(()=>pollTrackedJobs());
 const jobPolls=requests.filter(r=>r.path==='/api/codex/jobs/'+'b'.repeat(32));
 assert.ok(jobPolls.length&&jobPolls.every(r=>r.machine==='218'),JSON.stringify(jobPolls));
 await page.close();

 // A remembered machine that no longer exists falls back to the first one without an error.
 requests=[];
 page=await openPage({'workanywhere-machines':JSON.stringify([...both,{id:'219',label:'219'}]),'workanywhere-machine':'219'});
 await page.goto('http://workanywhere.test/');
 await page.waitForFunction(()=>document.querySelector('#connection').textContent==='217 已连接');
 assert.equal(await pressed(page),'217');
 assert.deepEqual(await names(page),['work-anywhere']);
 assert.equal(await page.locator('#machineSwitch button').count(),2);
 await page.close();

 assert.deepEqual(errors,[]);
 console.log('ok');
 }finally{await browser.close()}
})().catch(error=>{console.error(error);process.exit(1)});
```

`switchText` 在本任务中还用不到，Task 3 会用。

- [ ] **Step 2: 确认测试失败**

Run: `timeout 180 node scripts/test_mobile_machines.cjs`
Expected: FAIL，在「two machines, first visit」处 `#machineSwitch` 不可见（`AssertionError ... false == true`）。

- [ ] **Step 3: 侧栏标记和样式**

找到：

```html
<div id="providerSwitch" class="provider-switch hidden" role="group" aria-label="AI 工具"></div>
```

改为（两行，第二行与原行缩进相同）：

```html
<div id="machineSwitch" class="provider-switch machine-switch hidden" role="group" aria-label="机器"></div>
    <div id="providerSwitch" class="provider-switch hidden" role="group" aria-label="AI 工具"></div>
```

找到样式 `.provider-switch svg{width:16px;height:16px;flex:none}`，在它后面另起一行加入：

```css
    .machine-switch button{display:block;text-align:center}
```

切换按钮里的名字和提醒是行内文字，所以按钮不用 flex，`innerText` 才会是「218 · ●1」这样的一行。

- [ ] **Step 4: 机器状态和按机器保存的未读记录**

找到：

```js
  function readActivity(key){try{return JSON.parse(localStorage.getItem(key)||'{}')}catch{return {}}}
  const completionSeen=readActivity('working996-seen'),completionUnread=readActivity('working996-unread');
  const lastRuntime=new Map(Object.entries(readActivity('working996-runtime')));
  function saveActivity(){try{localStorage.setItem('working996-seen',JSON.stringify(completionSeen));localStorage.setItem('working996-unread',JSON.stringify(completionUnread));localStorage.setItem('working996-runtime',JSON.stringify(Object.fromEntries(lastRuntime)))}catch{}}
```

改为：

```js
  // Machines of this login, as the cloud last listed them. Each machine keeps its own caches and unread marks;
  // the first machine keeps the old key names, so nothing is lost when a second machine is added.
  let machines=[],currentMachine='',machineEpoch=0;const machineRequests=new Set();
  try{const saved=JSON.parse(localStorage.getItem('workanywhere-machines')||'[]');if(Array.isArray(saved))machines=saved.filter(m=>m&&typeof m.id==='string');currentMachine=localStorage.getItem('workanywhere-machine')||''}catch{}
  if(!multiMachine())currentMachine='';else if(!machines.some(m=>m.id===currentMachine))currentMachine=machines[0].id;
  function multiMachine(){return machines.length>1}
  function machineKey(base,id=currentMachine){return !id||id===machines[0]?.id?base:base+':'+id}
  function machineUrl(path,id=currentMachine){return id&&path.startsWith('/api/codex/')?path+(path.includes('?')?'&':'?')+'machine='+encodeURIComponent(id):path}
  function machineLabel(id=currentMachine){return machines.find(m=>m.id===id)?.label||id}
  function saveMachineChoice(){try{currentMachine?localStorage.setItem('workanywhere-machine',currentMachine):localStorage.removeItem('workanywhere-machine')}catch{}}
  function readActivity(key){try{return JSON.parse(localStorage.getItem(key)||'{}')}catch{return {}}}
  function loadActivity(id=currentMachine){return {seen:readActivity(machineKey('working996-seen',id)),unread:readActivity(machineKey('working996-unread',id)),runtime:new Map(Object.entries(readActivity(machineKey('working996-runtime',id))))}}
  function storeActivity(state,id=currentMachine){try{localStorage.setItem(machineKey('working996-seen',id),JSON.stringify(state.seen));localStorage.setItem(machineKey('working996-unread',id),JSON.stringify(state.unread));localStorage.setItem(machineKey('working996-runtime',id),JSON.stringify(Object.fromEntries(state.runtime)))}catch{}}
  let {seen:completionSeen,unread:completionUnread,runtime:lastRuntime}=loadActivity();
  function saveActivity(){storeActivity({seen:completionSeen,unread:completionUnread,runtime:lastRuntime})}
```

`completionSeen`、`completionUnread`、`lastRuntime` 从 `const` 改为 `let`，切换机器时整体换成那台机器的记录。`updateActivity()` 在本任务中不改：它只处理当前机器的记录，看 217 时不会清掉另一台机器的未读。

- [ ] **Step 5: 请求带上机器，切换后丢弃旧机器的读请求**

找到整个 `api` 函数：

```js
  async function api(path,options){
    // Bound read requests so a lost connection cannot leave a sync lane busy.
    // Submissions are never retried automatically: they may already be accepted.
    const controller=(!options?.method||options.method.toUpperCase()==='GET')?new AbortController():null;
    const timeout=controller?setTimeout(()=>controller.abort(),15000):null;
    try{
      const response=await fetch(path,{cache:'no-store',...options,...(controller?{signal:controller.signal}:{})});
      const data=await response.json();if(!response.ok){const error=new Error(data.error||'请求失败');error.status=response.status;throw error}return data;
    }catch(error){if(controller?.signal.aborted)throw new Error('请求超时，请检查网络后重试');throw error}
    finally{if(timeout!==null)clearTimeout(timeout)}
  }
```

改为：

```js
  async function api(path,options={}){
    // Bound read requests so a lost connection cannot leave a sync lane busy.
    // Submissions are never retried automatically: they may already be accepted.
    // Without options.machine a request belongs to the machine on screen: switching machines aborts its reads
    // and drops their answers (error.stale), so one machine's data never lands on another machine's screen.
    const {machine,...init}=options,own=machine===undefined,epoch=machineEpoch;
    const controller=(!init.method||init.method.toUpperCase()==='GET')?new AbortController():null;
    if(own&&controller)machineRequests.add(controller);
    const timeout=controller?setTimeout(()=>controller.abort(),15000):null;
    const stale=()=>own&&controller&&epoch!==machineEpoch?Object.assign(new Error('已切换机器'),{stale:true}):null;
    try{
      const response=await fetch(machineUrl(path,own?currentMachine:machine),{cache:'no-store',...init,...(controller?{signal:controller.signal}:{})});
      const data=await response.json(),dropped=stale();if(dropped)throw dropped;
      if(!response.ok){const error=new Error(data.error||'请求失败');error.status=response.status;error.data=data;throw error}return data;
    }catch(error){if(error.stale)throw error;const dropped=stale();if(dropped)throw dropped;if(controller?.signal.aborted)throw new Error('请求超时，请检查网络后重试');throw error}
    finally{if(timeout!==null)clearTimeout(timeout);machineRequests.delete(controller)}
  }
```

POST 没有 `controller`，所以不会被取消或丢弃：已经发出的任务照常在原来那台机器上执行。

找到：

```js
const stream=new EventSource('/api/codex/events?thread='+encodeURIComponent(id));
```

改为：

```js
const stream=new EventSource(machineUrl('/api/codex/events?thread='+encodeURIComponent(id)));
```

被丢弃的读请求不显示错误。`loadUsage` 中找到 `}catch{$('usage').title='额度暂时无法读取，点击刷新重试'}`，改为：

```js
}catch(error){if(!error.stale)$('usage').title='额度暂时无法读取，点击刷新重试'}
```

`loadModels` 中找到 `.catch(()=>modelStatus('可选模型暂时无法读取，点击模型名称重试。'))`，改为：

```js
.catch(error=>{if(!error.stale)modelStatus('可选模型暂时无法读取，点击模型名称重试。')})
```

`loadHistory` 和 `prefetchThread` 不用改：切换时 `selectedThread` 被清空，`loadHistory` 的 catch 第一句就会返回；`prefetchThread` 的 catch 本来就忽略错误。

- [ ] **Step 6: 本地数据按机器分开**

依次替换（每处的原文都要匹配，「共 N 处」的全部替换）：

| 找到 | 改为 |
|---|---|
| `localStorage.setItem('workanywhere-swr-thread',payload)` | `localStorage.setItem(machineKey('workanywhere-swr-thread'),payload)` |
| `localStorage.setItem('workanywhere-swr-projects',payload)` | `localStorage.setItem(machineKey('workanywhere-swr-projects'),payload)` |
| `localStorage.getItem('workanywhere-swr-projects')` | `localStorage.getItem(machineKey('workanywhere-swr-projects'))` |
| `localStorage.getItem('workanywhere-swr-thread')` | `localStorage.getItem(machineKey('workanywhere-swr-thread'))` |
| `Storage.getItem('working996-thread')`（共 2 处） | `Storage.getItem(machineKey('working996-thread'))` |
| `Storage.removeItem('working996-thread')`（共 3 处） | `Storage.removeItem(machineKey('working996-thread'))` |
| `Storage.setItem('working996-thread',`（1 处） | `Storage.setItem(machineKey('working996-thread'),` |

替换后检查：`grep -c "'working996-thread'" apps/mobile/index.html` 的输出等于 `grep -c "machineKey('working996-thread')" apps/mobile/index.html` 的输出。不带 `machineKey` 的都换掉了，两者才会相等。

- [ ] **Step 7: 任务跟踪记下机器**

| 找到 | 改为 |
|---|---|
| `function trackJob(id,info){trackedJobs[id]=info;saveTrackedJobs()}` | `function trackJob(id,info){trackedJobs[id]={...info,machine:currentMachine};saveTrackedJobs()}` |
| `trackedJobs[result.job_id]={threadId:target,formId:item.id};` | `trackedJobs[result.job_id]={threadId:target,formId:item.id,machine:currentMachine};` |
| `try{data=await api('/api/codex/jobs/'+id+'?after=0')}` | `try{data=await api('/api/codex/jobs/'+id+'?after=0',{machine:info.machine??(multiMachine()?machines[0].id:'')})}` |

`trackJob` 由 `pollJob` 和 `followInBackground` 调用，两者都在发送过程中执行，而发送期间 `switchMachine` 不切换，所以这时的 `currentMachine` 就是收下任务的机器。没有 `machine` 的旧记录按第一台处理。只有一台机器时传入空字符串，请求不带 `machine`。

- [ ] **Step 8: 读取列表时采用机器列表，连接状态和新建标题用机器名**

| 找到 | 改为 |
|---|---|
| `const data=await api('/api/codex/projects'),next=data.projects\|\|[];configureWorkspace(data);` | `const data=await api('/api/codex/projects'),next=data.projects\|\|[];adoptMachines(data.machines,data.machine);configureWorkspace(data);` |
| `setConnection(data.device?data.device+' 已连接':'电脑已连接','online');` | `const machineName=multiMachine()?machineLabel():data.device;setConnection(machineName?machineName+' 已连接':'电脑已连接','online');` |
| `}catch(error){setConnection('电脑未连接','offline');` | `}catch(error){if(error.stale)return;if(error.status===404&&Array.isArray(error.data?.machines)){adoptMachines(error.data.machines,null);queueSync({projects:true});return}setConnection(multiMachine()?machineLabel()+' 未连接':'电脑未连接','offline');` |
| `node.textContent=retry?'电脑未连接 · 重试':text;` | `node.textContent=retry?(multiMachine()?machineLabel()+' 未连接 · 重试':'电脑未连接 · 重试'):text;` |
| `$('newDialog').querySelector('h2').textContent=cliMode()?'新建任务':'新建 '+agentName+' 任务';` | `$('newDialog').querySelector('h2').textContent=(cliMode()?'新建任务':'新建 '+agentName+' 任务')+(multiMachine()?' · '+machineLabel():'');` |

表中的 `\|\|` 是表格转义，实际代码是 `||`。第一行和第三行在 `loadProjects` 里，第四行在 `setConnection` 里，第五行在 `configureProvider` 里。

第三行：记住的机器已经不在列表里时，云端返回 404 并附带机器列表。`adoptMachines` 改用第一台，`queueSync` 在 `finally` 释放 `projectBusy` 之后重新读取列表。

- [ ] **Step 9: 采用机器列表、切换机器、切换按钮**

找到：

```js
  async function loadProjects(background=false){
```

在它前面插入：

```js
  function adoptMachines(list,active){
    // The cloud lists this login's machines on every project answer; an older cloud lists none (one machine).
    const next=Array.isArray(list)?list.filter(m=>m&&typeof m.id==='string'):[];
    if(JSON.stringify(next)!==JSON.stringify(machines)){machines=next;try{localStorage.setItem('workanywhere-machines',JSON.stringify(next))}catch{}}
    const wanted=!multiMachine()?'':machines.some(m=>m.id===currentMachine)?currentMachine:machines.some(m=>m.id===active)?active:machines[0].id;
    // A first answer without ?machine= comes from the first machine, so it is already the right data.
    if(wanted!==currentMachine){if(wanted===active&&!currentMachine){currentMachine=wanted;saveMachineChoice()}else useMachine(wanted)}
    renderMachineSwitch();
  }
  function useMachine(id){
    // Everything on screen belongs to one machine: drop the old machine's reads, live events and state.
    machineEpoch++;for(const controller of machineRequests)controller.abort();machineRequests.clear();
    currentMachine=id;saveMachineChoice();
    ({seen:completionSeen,unread:completionUnread,runtime:lastRuntime}=loadActivity());
    eventStream?.close();eventStream=null;eventThread=null;
    selectedThread=null;selectedProject=null;pendingNewJobId=null;pendingNewThreadId=null;
    projects=[];projectFingerprint='';threadCache.clear();prefetchCache.clear();modelList=null;
    usageData=null;usageCheckedAt=0;$('usage').textContent='';$('usage').title='';$('usageBar').parentElement.classList.add('hidden');
  }
  async function switchMachine(id){
    if(id===currentMachine||!machines.some(m=>m.id===id)||directBusy)return;
    useMachine(id);sessionStorage.removeItem(machineKey('working996-thread'));
    resetChatPane();hydrateFromCache();
    if(!projects.length){renderSidebar();$('projects').textContent='正在读取 '+machineLabel()+' 的会话…'}
    renderMachineSwitch();setConnection('正在连接 '+machineLabel()+'…','pending');
    // Aborted reads of the old machine settle within a moment; wait so their busy flags do not skip this load.
    for(let i=0;i<50&&(projectBusy||usageBusy||modelRequest);i++)await new Promise(resolve=>setTimeout(resolve,20));
    await loadProjects(false);
  }
  function renderMachineSwitch(){
    const bar=$('machineSwitch');bar.classList.toggle('hidden',!multiMachine());
    bar.replaceChildren(...(multiMachine()?machines:[]).map(machine=>{
      const button=document.createElement('button'),label=document.createElement('span');label.textContent=machine.label;button.append(label);
      button.type='button';button.dataset.machine=machine.id;button.setAttribute('aria-pressed',String(machine.id===currentMachine));
      button.title=machine.label;button.setAttribute('aria-label',button.title);
      button.onclick=()=>void switchMachine(machine.id);
      return button;
    }));
  }
```

要点：

- 切换会关闭当前会话（`resetChatPane()`）。它会删掉这台机器记住的「当前会话」，所以 `hydrateFromCache()` 只画列表，不会打开会话。
- 发送进行中（`directBusy`）时不切换，避免新任务被记到另一台机器上。
- `useMachine` 用到的 `eventStream`、`directBusy`、`usageBusy` 等变量在脚本后面才声明。这些函数只在页面加载完成后的事件或异步回调里调用，不会在声明之前执行。

- [ ] **Step 10: 打开页面时先画出切换按钮**

找到：

```js
  hydrateFromCache();
  loadProjects().then(()=>{
```

改为：

```js
  renderMachineSwitch();hydrateFromCache();
  loadProjects().then(()=>{
```

- [ ] **Step 11: 确认新测试通过**

Run: `timeout 180 node scripts/test_mobile_machines.cjs`
Expected: `ok`

- [ ] **Step 12: 全部浏览器测试**

运行「开始之前」第 5 条。Expected: 全部 `ok`，包括新测试和 `test_mobile_project_fold.cjs`、`test_mobile_cli_list.cjs`。

- [ ] **Step 13: 换行规范化并提交**

运行「开始之前」第 6 条，然后：

```sh
git -c core.whitespace=cr-at-eol diff --check
git add apps/mobile/index.html scripts/test_mobile_machines.cjs
git commit -m "Switch between machines of one login in the sidebar"
```

---

### Task 3: 另一台机器的提醒

**Files:**
- Modify: `scripts/test_mobile_machines.cjs`
- Modify: `apps/mobile/index.html`
- Modify: `docs/claude-218.md`

**Interfaces:**
- Consumes（Task 2）：`machines`、`currentMachine`、`multiMachine()`、`loadActivity(id)`、`storeActivity(state, id)`、`api(path, {machine})`、`switchMachine(id)`、`renderMachineSwitch()`、`isRunning(thread)`。
- Produces：
  - `machineNotes: Map<id, {running: number, unread: number} | {offline: true}>`。
  - `applyActivity(next: Project[], state: {seen, unread, runtime}): void`：只改传入的 `state`，不保存。
  - `pollOtherMachines(): Promise<void>`：只更新 `machineNotes` 和切换按钮，不重画侧栏。
  - `renderMachineSwitch()`：其他机器的按钮上显示提醒。

- [ ] **Step 1: 写失败的测试**

在 `scripts/test_mobile_machines.cjs` 中找到：

```js
 const jobPolls=requests.filter(r=>r.path==='/api/codex/jobs/'+'b'.repeat(32));
 assert.ok(jobPolls.length&&jobPolls.every(r=>r.machine==='218'),JSON.stringify(jobPolls));
```

在这两行之后、紧接着的 `await page.close();` 之前插入：

```js
 // The other machine's activity shows on its button, without redrawing the sidebar on screen.
 await page.evaluate(()=>{document.querySelector('#projects details.project').dataset.mark='kept'});
 lists['218'].projects[0].threads[0]={...lists['218'].projects[0].threads[0],status:{type:'active'},runtime_phase:'running'};
 await page.evaluate(()=>pollOtherMachines());
 assert.equal(await switchText(page,'218'),'218 · ●1');
 lists['218'].projects[0].threads[0]={...lists['218'].projects[0].threads[0],status:{type:'idle'},runtime_phase:'idle',updated_at:500};
 await page.evaluate(()=>pollOtherMachines());
 assert.equal(await switchText(page,'218'),'218 · 1 新');
 assert.equal(await page.locator('#projects details.project').first().getAttribute('data-mark'),'kept','background polling does not redraw the sidebar');
 // Unread marks of 218 survive while 217 is on screen and its list refreshes.
 await page.evaluate(()=>queueSync({projects:true}));await page.waitForTimeout(300);
 assert.ok(JSON.parse(await page.evaluate(()=>localStorage.getItem('working996-unread:218')))[id(2)]);
 offline.add('218');await page.evaluate(()=>pollOtherMachines());
 assert.equal(await switchText(page,'218'),'218 · 离线');
 offline.delete('218');

 // Switching to 218 puts that finished session in 已结束 · 未读.
 await page.locator('#machineSwitch button[data-machine="218"]').click();
 await page.waitForFunction(()=>document.querySelector('#connection').textContent==='218 已连接');
 assert.deepEqual(await page.locator('#completedTasks .thread-title').allTextContents(),['Train on 218']);
```

- [ ] **Step 2: 确认测试失败**

Run: `timeout 180 node scripts/test_mobile_machines.cjs`
Expected: FAIL，`page.evaluate: ReferenceError: pollOtherMachines is not defined`。

- [ ] **Step 3: 提醒的颜色**

找到 Task 2 加的样式 `.machine-switch button{display:block;text-align:center}`，改为：

```css
.machine-switch button{display:block;text-align:center}.machine-switch .running{color:var(--ok)}.machine-switch .unread{color:var(--accent)}.machine-switch .offline{color:var(--muted)}
```

- [ ] **Step 4: 提醒记录**

找到 `let machines=[],currentMachine='',machineEpoch=0;const machineRequests=new Set();`，改为：

```js
let machines=[],currentMachine='',machineEpoch=0;const machineRequests=new Set(),machineNotes=new Map();
```

- [ ] **Step 5: 未读规则可以用于任何一台机器**

找到：

```js
  function updateActivity(next){
    const present=new Set();
    for(const project of next)for(const thread of project.threads){
      present.add(thread.id);const status=thread.status?.type,revision=String(thread.updated_at||'');
      if(isRunning(thread))delete completionUnread[thread.id];
      else if(status==='idle'&&(thread.desktop_unread||lastRuntime.get(thread.id)==='active')&&completionSeen[thread.id]!==revision)completionUnread[thread.id]=revision;
      if(status!=='notLoaded')lastRuntime.set(thread.id,status);
    }
    for(const id of Object.keys(completionUnread))if(!present.has(id))delete completionUnread[id];
    saveActivity();
  }
```

改为：

```js
  function applyActivity(next,{seen,unread,runtime}){
    const present=new Set();
    for(const project of next)for(const thread of project.threads){
      present.add(thread.id);const status=thread.status?.type,revision=String(thread.updated_at||'');
      if(isRunning(thread))delete unread[thread.id];
      else if(status==='idle'&&(thread.desktop_unread||runtime.get(thread.id)==='active')&&seen[thread.id]!==revision)unread[thread.id]=revision;
      if(status!=='notLoaded')runtime.set(thread.id,status);
    }
    for(const id of Object.keys(unread))if(!present.has(id))delete unread[id];
  }
  function updateActivity(next){applyActivity(next,{seen:completionSeen,unread:completionUnread,runtime:lastRuntime});saveActivity()}
```

- [ ] **Step 6: 按钮显示提醒，定时查询其他机器**

找到 Task 2 的整个 `renderMachineSwitch` 函数：

```js
  function renderMachineSwitch(){
    const bar=$('machineSwitch');bar.classList.toggle('hidden',!multiMachine());
    bar.replaceChildren(...(multiMachine()?machines:[]).map(machine=>{
      const button=document.createElement('button'),label=document.createElement('span');label.textContent=machine.label;button.append(label);
      button.type='button';button.dataset.machine=machine.id;button.setAttribute('aria-pressed',String(machine.id===currentMachine));
      button.title=machine.label;button.setAttribute('aria-label',button.title);
      button.onclick=()=>void switchMachine(machine.id);
      return button;
    }));
  }
```

改为：

```js
  function renderMachineSwitch(){
    const bar=$('machineSwitch');bar.classList.toggle('hidden',!multiMachine());
    bar.replaceChildren(...(multiMachine()?machines:[]).map(machine=>{
      // The machine on screen shows its name only; another machine also shows what is running, finished or offline.
      const button=document.createElement('button'),note=machine.id===currentMachine?null:machineNotes.get(machine.id),parts=[[machine.label,'']];
      if(note?.offline)parts.push(['离线','offline']);
      else{if(note?.running)parts.push(['●'+note.running,'running']);if(note?.unread)parts.push([note.unread+' 新','unread'])}
      for(const [index,[text,kind]] of parts.entries()){const span=document.createElement('span');span.textContent=(index?' · ':'')+text;if(kind)span.className=kind;button.append(span)}
      button.type='button';button.dataset.machine=machine.id;button.setAttribute('aria-pressed',String(machine.id===currentMachine));
      button.title=parts.map(([text])=>text).join(' · ');button.setAttribute('aria-label',button.title);
      button.onclick=()=>void switchMachine(machine.id);
      return button;
    }));
  }
  let machinePollBusy=false;
  async function pollOtherMachines(){
    // While the page is visible, read the other machines' lists to update their buttons; the sidebar is untouched.
    if(machinePollBusy||document.hidden||!multiMachine())return;
    machinePollBusy=true;
    try{
      for(const machine of machines){
        if(machine.id===currentMachine)continue;
        let note;
        try{
          const data=await api('/api/codex/projects',{machine:machine.id}),next=data.projects||[];
          if(machine.id===currentMachine)continue;
          const state=loadActivity(machine.id);applyActivity(next,state);storeActivity(state,machine.id);
          note={running:next.reduce((count,project)=>count+project.threads.filter(isRunning).length,0),unread:Object.keys(state.unread).length};
        }catch{note={offline:true}}
        machineNotes.set(machine.id,note);
      }
    }finally{machinePollBusy=false;renderMachineSwitch()}
  }
  setInterval(()=>void pollOtherMachines(),60000);
  document.addEventListener('visibilitychange',()=>{if(!document.hidden)void pollOtherMachines()});
```

要点：

- 查询其他机器用 `api(..., {machine})`，切换机器不会取消它。
- 查询期间如果用户切到了这台机器，第二个 `if(machine.id===currentMachine)continue;` 会跳过保存，避免覆盖屏幕上那台机器的记录。
- 每次只重画 `#machineSwitch`，不调用 `renderSidebar()`。

- [ ] **Step 7: 打开页面和切换后各查询一次**

找到 `switchMachine` 的最后一行：

```js
    await loadProjects(false);
  }
  function renderMachineSwitch(){
```

改为：

```js
    await loadProjects(false);void pollOtherMachines();
  }
  function renderMachineSwitch(){
```

找到：

```js
  renderMachineSwitch();hydrateFromCache();
  loadProjects().then(()=>{
```

改为：

```js
  renderMachineSwitch();hydrateFromCache();
  loadProjects().then(()=>{void pollOtherMachines();
```

- [ ] **Step 8: 确认新测试通过**

Run: `timeout 180 node scripts/test_mobile_machines.cjs`
Expected: `ok`

- [ ] **Step 9: 全部浏览器测试**

运行「开始之前」第 5 条。Expected: 全部 `ok`。

- [ ] **Step 10: 更新 218 接入文档**

在 `docs/claude-218.md` 的「待办」中找到：

```
2. 多机器路由：在 `/etc/voiceide-workspaces.json` 中把 `jontyhuang` 改为机器列表，`services/api/app.py` 按网页所选机器转发请求，网页加上 217/218 切换。另写设计文档。
```

改为：

```
2. 多机器路由：代码已完成（设计见 `docs/superpowers/specs/2026-12-05-machine-switch-design.md`），等待发布。发布 `app.py` 和网页后，由管理员把 `/etc/voiceide-workspaces.json` 中的 `jontyhuang` 改为机器列表：

   ```json
   "jontyhuang": {
     "machines": [
       {"id": "217", "label": "217", "bridge_port": 18998, "bridge_token_file": "/etc/voiceide-jonty-token"},
       {"id": "218", "label": "218", "bridge_port": 18999, "bridge_token_file": "/etc/voiceide-jonty-218-token"}
     ]
   }
   ```

   改完刷新网页，侧栏顶部出现 217/218 切换。改回原来的写法，切换就会消失。
```

- [ ] **Step 11: 换行规范化并提交**

运行「开始之前」第 6 条，然后：

```sh
git -c core.whitespace=cr-at-eol diff --check
git add apps/mobile/index.html scripts/test_mobile_machines.cjs docs/claude-218.md
git commit -m "Show on the machine switch what the other machine is doing"
```

---

## 上线（实施完成后，由用户决定何时执行）

这一部分会改动线上服务，不属于上面的任务。每一步执行前都要先征得用户同意。

1. 本分支合并进 main 后，在 217 上运行：

   ```sh
   /home/jghuang/anaconda3/bin/python3 scripts/publish_cloud.py --deploy --from-head
   ```

   这时配置里仍是一台机器，用 `jontyhuang` 登录网页，应与发布前完全一样：没有切换按钮，会话能打开，消息能发送。请管理员确认自己的页面也没有变化。

2. 请管理员一次性完成三件事（需要云端 root 权限，做法见 `docs/claude-218.md`）：
   - 建立云端 `127.0.0.1:18999` 到 218 `127.0.0.1:18998` 的隧道。
   - 把 218 的令牌复制为 `/etc/voiceide-jonty-218-token`，属主和权限与 `/etc/voiceide-jonty-token` 相同。
   - 把 `jontyhuang` 的条目改成机器列表。

3. 在手机上验证：
   - 切到 218，能看到 218 的会话，能发消息并收到回复。
   - 停在 217 时，让 218 上的一个任务开始运行再结束，一分钟内 218 的按钮上依次出现「●1」和「1 新」。

4. 回滚：请管理员把 `jontyhuang` 的条目改回原来的写法，切换按钮就会消失，不需要回滚代码。
