# 项目归档 — 实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 用户手动归档项目分组（电脑右键菜单、手机左滑），归档的分组收进侧栏底部默认收起的「已归档 · N」；归档列表按登录账号存在云端；自动收起的「更早的项目」去掉。

**Architecture:** 云端新模块 `services/api/project_archive.py` 的 `ArchiveStore` 每个账号一个 JSON 文件，`app.py` 在 `GET /api/codex/projects` 的响应里附上 `archived_projects`，新增 `POST /api/codex/archive` 修改一项。网页 `apps/mobile/index.html` 用 `archivedProjects`（`Set`）决定分组放在哪里，`pendingArchive`（`Map`）保护等待中的操作不被后台刷新覆盖；`splitProjects()` 取代 `foldProjects()`，`archivedProjectsGroup()` 取代 `olderProjectsGroup()`。右键菜单 `#projectMenu` 和左滑按钮都只调用 `setArchived(key, archived)`：先改本地并重画，再发请求，失败时撤销并提示。

**Tech Stack:** Python 3 标准库（`http.server`、`unittest`）；原生 HTML/CSS/JS；Playwright 浏览器测试。设计文档：`docs/superpowers/specs/2026-12-05-project-archive-design.md`。

## Global Constraints

- 只改 `services/api/app.py`、`apps/mobile/index.html`、`scripts/test_mobile_cli_list.cjs`；新增 `services/api/project_archive.py`、`services/api/test_project_archive.py`、`scripts/test_mobile_project_archive.cjs`；删除 `scripts/test_mobile_project_fold.cjs`。bridge 和 nginx 不改。
- 文案逐字一致：「已归档 · N」「归档项目」「取消归档」「归档」「归档失败，请重试」「取消归档失败，请重试」「归档的项目太多」。分隔符为「空格 · 空格」。
- 数值：标识 1 到 512 个字符；每个账号最多 1000 个标识；请求体最多 2048 字节；左滑按钮宽 88px；进入滑动的门槛为横向超过 10px 且横向大于纵向；松手时超过 44px 停在打开状态；失败提示 5 秒后消失；右键菜单项至少 40px 高，手机上项目行至少 44px 高。
- 标识：`codex` 为项目 `id`；CLI 工作区为文件夹分组 id `folder:<project.root || project.id>`。云端不解析、不校验标识。
- 存储：目录默认 `/var/lib/voiceide/preferences`，环境变量 `VOICEIDE_PREFERENCES` 覆盖，不存在时自动创建；文件名为账号名 UTF-8 的 SHA-256 十六进制前 32 位加 `.json`，内容 `{"archived_projects": [...]}`；持 `threading.Lock` 读改写，经同目录临时文件 `os.replace`。
- 接口：`POST /api/codex/archive` 的 403（`Origin` 存在且不是 `ALLOWED_ORIGIN`）、415（不是 JSON）、400（长度、JSON、`project`、`archived` 不合法）、409（已满 1000 且加入新标识）、401（沿用 `allow_request()`）、200 `{"archived_projects": [...]}`。`GET /api/codex/projects` 的每个响应（包括桥接离线的 503）都带 `archived_projects`。
- 页面样式只用主题变量（四套配色，对比度符合 WCAG AA）；菜单沿用模型菜单的浮层样式；左滑按钮用 `--accent` 背景、`--on-accent` 文字。
- `services/api/app.py` 和 `apps/mobile/index.html` 使用 CRLF 换行，每次提交前运行下面的「换行规范化」；新文件用 LF。
- 现有测试除 `#olderProjects` 相关断言外不改，全部通过。基线：Python 71 + 1 + 8 全部通过；浏览器测试 20 个 ok，`scripts/test_web_login.cjs` 单独运行失败（它由 `scripts/test_web_login.py` 带环境变量调用，main 上相同）。

## 开始之前

1. 在 worktree `.worktrees/project-archive`（分支 `project-archive`）中实施，不碰主目录。
2. 测试命令：

   ```sh
   /home/jghuang/anaconda3/bin/python3 -m unittest discover -s scripts -p 'test_*.py'
   /home/jghuang/anaconda3/bin/python3 -m unittest discover -s services/runner -p 'test_*.py'
   (cd services/api && /home/jghuang/anaconda3/bin/python3 -m unittest discover -s . -p 'test_*.py')
   export PLAYWRIGHT_MODULE=/tmp/workanywhere-browser-check/node_modules/playwright
   export CHROME_PATH=/home/jghuang/.cache/ms-playwright/chromium-1234/chrome-linux64/chrome
   for t in scripts/test_*.cjs; do timeout 120 node "$t" >/dev/null 2>&1 && echo "ok   $t" || echo "FAIL $t"; done
   ```

3. 换行规范化：

   ```sh
   /home/jghuang/anaconda3/bin/python3 - <<'EOF'
   from pathlib import Path
   for name in ('services/api/app.py', 'apps/mobile/index.html'):
       p = Path(name)
       p.write_bytes(p.read_bytes().replace(b'\r\n', b'\n').replace(b'\n', b'\r\n'))
   EOF
   git -c core.whitespace=cr-at-eol diff --check
   ```

---

### Task 1: 云端归档存储和接口

**Files:**
- Create: `services/api/project_archive.py`、`services/api/test_project_archive.py`
- Modify: `services/api/app.py`（常量区、`Handler` 类属性、`do_GET` 的 `/api/codex/projects`、`do_POST`）

**Interfaces:**
- Produces：
  - `project_archive.MAX_ARCHIVED = 1000`、`class ArchiveFull(Exception)`。
  - `ArchiveStore(directory)`：`get(user: str) -> list[str]`（按归档先后；文件不存在或不合法时为 `[]`）；`set(user: str, key: str, archived: bool) -> list[str]`（幂等；已满时加入新标识抛 `ArchiveFull`）；`path(user) -> Path`。
  - `app.PREFERENCES`（`Path`），`app.Handler.archive_store = ArchiveStore(PREFERENCES)`，测试中替换为临时目录。

- [ ] **Step 1: 写失败的测试** `test_project_archive.py`：`StoreTests`（加入、移除、幂等、顺序、两个账号互不影响、文件损坏、非 ASCII 账号名和文件名、1000 上限）；`ApiTests`（照 `test_web_auth.py` 启动 `app.ApiHTTPServer`，工作区 `alice` 指向测试里的假桥接，`bob` 指向未占用的端口，`carol` 未绑定电脑）：`/api/codex/projects` 的 200 和 503 都带 `archived_projects`；`POST /api/codex/archive` 的 200、400（超长、非 JSON、`project` 为空或 513 个字符或非字符串、`archived` 非布尔、非对象）、403、409、415、401。
- [ ] **Step 2: 运行，确认失败**：`(cd services/api && python3 -m unittest test_project_archive -v)`，Expected：`ModuleNotFoundError: No module named 'project_archive'`。
- [ ] **Step 3: 实现** `project_archive.py` 和 `app.py` 的改动（`do_POST` 用 `urlsplit(self.path).path` 匹配 `/api/codex/archive`；写入失败返回 503）。
- [ ] **Step 4: 运行，确认通过**，再跑一遍 `services/api` 全部测试。
- [ ] **Step 5: 换行规范化并提交**：`Store archived projects per login in the cloud API`。

### Task 2: 侧栏按归档分组，去掉自动收起

**Files:**
- Create: `scripts/test_mobile_project_archive.cjs`（先写侧栏部分）
- Delete: `scripts/test_mobile_project_fold.cjs`
- Modify: `scripts/test_mobile_cli_list.cjs`（`#olderProjects` 断言改为两种折叠组都不存在）、`apps/mobile/index.html`

**Interfaces:**
- Consumes：Task 1 的 `archived_projects` 字段。
- Produces（页面全局）：
  - `archivedProjects: Set<string>`（含乐观改动）、`pendingArchive: Map<string, boolean>`、`archivedProjectsOpen: boolean`。
  - `applyArchived(list: string[] | undefined): boolean` — 云端列表替换本地集合，等待中的标识以 `pendingArchive` 为准；返回集合是否变化；`list` 不是数组时不变。
  - `splitProjects(list: Project[]): {listed: Project[], archived: Project[]}` — 按活动排序、过滤 `hasProjectGroup`，按 `archivedProjects.has(p.id)` 分开。
  - `archivedProjectsGroup(groups: HTMLDetailsElement[]): HTMLDetailsElement` — `#archivedProjects`。
  - `persistWorkspaceSnapshot(data)` 把当前 `archivedProjects` 存为 `archived_projects`；`persistArchived()` 只更新缓存里的这一项。

- [ ] **Step 1: 写失败的测试**：模拟后端的 `GET /api/codex/projects` 返回 `archived_projects`。`codex` 和 `multi` 各跑一遍：8 个项目无归档时全部列出、两种折叠组都不存在；云端归档 2 个后直接列出 6 个，「已归档 · 2」默认收起、组内按活动排序；归档项目有新活动仍在组内；运行中会话出现在「正在运行」；搜索能找到归档项目里的会话；展开折叠组后后台刷新仍展开，重新加载后收起；缓存带归档列表时接口返回前的首次绘制已正确；手机上折叠组至少 44px。
- [ ] **Step 2: 运行，确认失败**（8 个项目只列出 5 个）。
- [ ] **Step 3: 实现**：去掉 `foldAfter`、`foldProjects()`、`olderProjectsGroup()`、`olderProjectsOpen`；`renderSidebar()` 用 `splitProjects()`；`loadProjects()` 在算指纹前 `applyArchived(data.archived_projects)`，指纹中的「被收起的分组集合」改为 `splitProjects(...).archived` 的 id 集合；`api()` 的错误带上 `data`，离线时也读入归档列表；`hydrateFromCache()` 读 `archived_projects`。
- [ ] **Step 4: 运行，确认通过**；`test_mobile_cli_list.cjs` 也通过。
- [ ] **Step 5: 换行规范化并提交**：`List archived project groups in a collapsed group instead of folding older projects`。

### Task 3: 右键菜单、左滑和生效

**Files:**
- Modify: `apps/mobile/index.html`（样式、`#projectMenu` 和 `#archiveFailure` 标记、脚本）、`scripts/test_mobile_project_archive.cjs`

**Interfaces:**
- Consumes：Task 2 的 `archivedProjects`、`pendingArchive`、`applyArchived()`、`persistArchived()`。
- Produces：
  - `setArchived(key: string, archived: boolean): Promise<void>` — 乐观更新、`POST /api/codex/archive`（15 秒超时）、成功时 `applyArchived(response)`、失败时撤销并 `showArchiveFailure(text)`；同一标识只有最后一次操作能清除等待状态。
  - `openProjectMenu(summary, event)`、`closeProjectMenu(focusRow: boolean)`；`closeSwipe()`。

- [ ] **Step 1: 写失败的测试**（两种后端）：右键出现「归档项目」，点击后移入折叠组，请求体为 `{"project": <标识>, "archived": true}`，折叠组保持收起；对已归档的项目右键出现「取消归档」；Esc（焦点回到项目行）、点击外部、滚动列表时关闭且不发请求；Shift+F10 时菜单在行下方、焦点在菜单项；靠近窗口右下角时菜单向左上展开；CDP 触摸左滑露出「归档」（或「取消归档」），点按钮生效；纵向为主的移动不进入滑动；左移不到 44px 弹回；打开一行后滑另一行，前一行收回；点打开的行只收回不展开；请求失败时回到原位并显示提示，5 秒后消失；请求未返回时后台刷新带回旧列表，项目保持用户刚设的状态；`multi` 下在 Claude 归档的文件夹切到 Codex 仍在「已归档」组。
- [ ] **Step 2: 运行，确认失败**（右键没有 `#projectMenu`）。
- [ ] **Step 3: 实现**：`#projectMenu`（`role="menu"`，一个 `role="menuitem"`）用 `position:fixed`，超出窗口时向左、向上翻；键盘打开（`pointerType === ''` 或刚按过菜单键、Shift+F10）时放在行下方。左滑：`.project>summary{touch-action:pan-y}`，在 `#projects` 上委托 `pointerdown/move/up/cancel`，只处理 `touch`；滑动时给分组加 `.swiping`（`overflow-x:clip`），在 `summary` 里临时插入 `.project-swipe` 按钮，`summary` 用 `transform` 左移；`#projects` 滚动、点别处、`renderSidebar()` 时收回。
- [ ] **Step 4: 运行，确认通过**，再跑全部测试。
- [ ] **Step 5: 换行规范化并提交**：`Archive projects from a right-click menu or a left swipe`。

### Task 4: 截图检查和收尾

- [ ] 在 `/tmp/archive-shots/` 用 Playwright 截 1280 和 390 宽度下「已归档」组、右键菜单、打开的左滑按钮，`gemini-light` 和 `gemini-dark` 两套配色，逐张查看布局和对比度。
- [ ] 运行全部测试，结果与基线比较。有改动时提交：`Polish the project archive menu and swipe button`。
