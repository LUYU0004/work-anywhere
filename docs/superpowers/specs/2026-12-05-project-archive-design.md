# 项目归档 — 设计

日期：2026-12-05　范围：`services/api/`（新增归档存储和一个接口）、`apps/mobile/index.html` 及其测试。bridge 和 nginx 不变。

## 背景

有些项目这几天不做了，但以后还会用，现在只能任由它们占着侧栏。项目收纳（`2026-12-05-project-folding-design.md`）按活动时间自动把不常用的项目收进「更早的项目」，但收哪个由不得用户。

本设计改为完全由用户手动归档：归档的项目收进侧栏底部，随时可以取消。自动收起的规则同时去掉，侧栏只剩一种折叠。

两种后端（Windows + Codex 桌面版的 `provider: 'codex'`，217 + 命令行工具的 `provider: 'multi'`）都生效。Windows 用户的侧栏也会变化，Jonty 已确认可以。

## 一、侧栏规则

- 从上到下：「正在运行」「已结束 · 未读」两个分区（不变）、全部未归档的项目分组、「已归档 · N」折叠组。
- 未归档的项目分组按 `latestActivity` 降序全部列出。「只列最近 5 个、其余收进更早的项目」的规则去掉，`#olderProjects` 不再出现。
- 「已归档 · N」：N 为组内的项目数，组内同样按 `latestActivity` 降序。没有归档项目时不出现。
- 「项目分组」的含义与项目收纳相同：全部会话都已列在上面两个分区里的项目，不出现分组，也不计入 N。
- 折叠组默认收起，展开状态记在页面内存里。只有用户自己点击会改变它：打开会话、任务结束、列表刷新、归档或取消归档都不会展开或收起它。重新加载页面后回到收起。组内项目的展开状态沿用 `openProjects`。
- 归档只由用户操作改变。归档项目里有新活动、发消息、新建任务，都不会取消归档。

## 二、归档项目里的会话

- 运行中、已结束未读的会话照常出现在顶部两个分区。
- 搜索结果覆盖全部项目，包括已归档的。有搜索词时和现在一样只显示搜索结果，不显示分组和折叠组。
- 「新建任务」弹窗的项目下拉框不变，照常列出全部项目。

## 三、操作

只有项目分组那一行（`<summary>`）可以操作，「已归档」组里的分组也一样。搜索结果和会话卡片上没有归档操作。

### 电脑：右键菜单

- 在项目行上右键（`contextmenu` 事件），阻止浏览器默认菜单，在指针位置弹出 `#projectMenu`。菜单只有一项：未归档的项目为「归档项目」，已归档的为「取消归档」。
- 用键盘聚焦项目行后按菜单键或 Shift+F10，同样触发 `contextmenu`，菜单出现在该行下方，焦点移到菜单项上。
- 点击菜单项生效后关闭。按 Esc、点击菜单以外的地方、滚动列表、窗口失去焦点时关闭，不做任何操作。Esc 关闭后焦点回到项目行。
- 菜单不超出窗口：靠近右边或底部时向左或向上展开。
- 样式：沿用模型菜单的浮层样式和主题变量，菜单项高度不小于 40px，四套配色下对比度符合 WCAG AA。

### 手机：左滑

- 只处理 `pointerType === 'touch'`。项目行设置 `touch-action: pan-y`，上下滚动仍由浏览器处理。
- 手指横向移动超过 10px，且横向距离大于纵向距离时，进入滑动：项目行跟随手指左移，最多移动按钮宽度（88px），右侧露出按钮。未归档的项目为「归档」，已归档的为「取消归档」。进入滑动后不再触发展开或收起。
- 松手时左移超过按钮宽度的一半，停在打开状态；否则弹回。向右滑不做任何事。
- 同一时间只有一行打开。点击其他地方、开始滚动列表、开始滑另一行时，已打开的行收回。行打开时点它本身，只收回，不展开项目。
- 点击按钮生效。按钮高度与项目行相同（手机上至少 44px），使用强调色背景，对比度符合 WCAG AA。

### 生效

- 页面先更新本地归档集合并重画侧栏，再向云端发请求。
- 请求失败（网络错误或非 2xx）：撤销这次本地改动并重画，列表上方显示「归档失败，请重试」或「取消归档失败，请重试」，5 秒后消失。样式沿用 `.send-failure` 提示。
- 请求未返回期间，后台刷新带回的归档列表不覆盖这一项：等待中的项目以用户最后一次操作为准，其余项目以云端为准。
- 请求成功后，用响应里的完整列表替换本地集合（等待中的项目除外）。

## 四、项目标识

- 归档按侧栏实际渲染出的分组记录，标识就是分组的 id（`data-project-id`）：
  - `codex`：项目的 `id`。
  - CLI 工作区：文件夹分组的 id，即 `folder:` 加文件夹路径（`folderProjects()` 中的 `project.root || project.id`）。归档的是整个文件夹，切换 Claude、Codex、Gemini 时都是归档状态。
- 云端把标识当普通字符串保存，不解析，不检查项目是否存在。项目被删除后，它的标识留在列表里，不影响显示。
- 多机器切换（`2026-12-05-machine-switch-design.md`）合并后：列表第一台机器的标识不变，其他机器在标识前加 `<机器 id>:`，例如 `218:folder:/home/jghuang/x`。与该设计「第一台沿用原键名」的规则一致。两个分支谁后合并，谁负责加上这一条。

## 五、云端

### 存储

- 新模块 `services/api/project_archive.py`，类 `ArchiveStore(directory)`：
  - `get(user) -> list[str]`：返回该账号的归档标识，按归档先后排序。文件不存在或内容不合法时返回空列表。
  - `set(user, key, archived) -> list[str]`：加入或移除一个标识，返回修改后的完整列表。重复加入、移除不存在的标识都不报错（幂等）。
- 目录默认 `/var/lib/voiceide/preferences/`，可用环境变量 `VOICEIDE_PREFERENCES` 覆盖，不存在时自动创建。云端服务账号可写 `/var/lib/voiceide`（见 `docs/CLOUD-PUBLISH.md`）。
- 每个账号一个文件，文件名为账号名 UTF-8 编码后 SHA-256 的十六进制前 32 位加 `.json`，内容为 `{"archived_projects": ["...", ...]}`。
- 写入：持锁读出、修改、写入同目录的临时文件，再用 `os.replace` 替换。锁为进程内 `threading.Lock`（API 是单进程多线程）。

### 接口

- `GET /api/codex/projects`：在响应中加入 `"archived_projects": [...]`。桥接离线返回 503 时也带上。
- 新增 `POST /api/codex/archive`：
  - 请求体 `{"project": "<标识>", "archived": true|false}`，返回 `200 {"archived_projects": [...]}`。
  - `Origin` 存在且不是 `ALLOWED_ORIGIN`：403。`Content-Type` 不是 `application/json`：415。
  - 请求体超过 2048 字节、不是合法 JSON、`project` 不是 1 到 512 个字符的字符串、`archived` 不是布尔值：400。
  - 该账号已有 1000 个标识时再加入新的：409 `{"error": "归档的项目太多"}`。
  - 未登录：沿用 `allow_request()`，返回 401。
- 路由放在 `/api/codex/` 下：`allow_request()` 禁止非管理员账号访问 `/api/projects` 开头的路径。nginx 的 `location /api/` 已经转发所有 `/api/` 路径，不用改。

## 六、网页

- 新状态 `archivedProjects`（`Set`）和 `pendingArchive`（`Map`，标识 → 用户最后一次设的值）。
- `persistWorkspaceSnapshot()` 把 `archived_projects` 一起存进 `workanywhere-swr-projects`，`hydrateFromCache()` 读出来。打开页面第一次绘制就是正确的归档状态。
- `renderSidebar()`：把分组分成未归档和已归档两组，前者直接列出，后者放进 `<details id="archivedProjects" class="project-fold">`，`<summary>` 文字为「已归档 · N」。
- 去掉 `foldAfter`、`foldProjects()`、`olderProjectsGroup()`、`olderProjectsOpen`，改为 `archivedProjectsOpen`。
- `loadProjects()` 的重画指纹：原来的「被收起的分组集合」改为「已归档的分组集合」，规则不变（只有这个集合变化时才重画），后台刷新不因顺序变化重画。
- 搜索模式下没有分组，不提供任何归档操作。

## 七、测试

**云端**：新增 `services/api/test_project_archive.py`（`unittest`，写法沿用 `services/api/test_web_sessions.py` 和 `test_web_auth.py`），用临时目录：

- `ArchiveStore`：加入、移除、幂等、顺序、两个账号互不影响、文件损坏时返回空列表、非 ASCII 账号名。
- 接口：`/api/codex/projects` 带 `archived_projects`（含 503 时）；`POST /api/codex/archive` 的 200、400、403、409、415、401。

**网页**：新增 `scripts/test_mobile_project_archive.cjs`，沿用现有侧栏测试的模拟方式，`codex` 和 `multi` 两种后端各跑一遍：

- 8 个项目、无归档：8 个分组全部列出，没有 `#olderProjects` 和 `#archivedProjects`。
- 归档 2 个：直接列出 6 个，`#archivedProjects` 为「已归档 · 2」，默认收起，组内顺序正确。
- 右键项目行：出现「归档项目」；点击后项目移入折叠组，发出的请求体正确。对已归档的项目右键：出现「取消归档」。
- Esc 和点击外部关闭菜单且不发请求。
- 模拟触摸左滑：露出「归档」按钮，点击后生效。纵向为主的移动不进入滑动。打开一行后再滑另一行，前一行收回。
- 请求失败：项目回到原位，出现失败提示。
- 请求未返回时来一次后台刷新（返回旧列表）：项目仍保持用户刚设的状态。
- 归档项目里有运行中会话时，它出现在「正在运行」分区。搜索能找到归档项目里的会话。
- 展开折叠组后触发后台刷新，折叠组仍展开。
- `multi`：在 Claude 下归档一个文件夹，切到 Codex 后它仍在「已归档」组里。
- 本地缓存带归档列表时，首次绘制（接口返回前）就有正确的「已归档」组。

删除 `scripts/test_mobile_project_fold.cjs`。`scripts/test_mobile_cli_list.cjs` 中有关 `#olderProjects` 的断言按新规则改写。其余现有浏览器测试和 Python 测试全部通过。

## 八、开发与上线

- main 上另一个会话还有未提交的 `apps/mobile/index.html` 改动（设置按钮移到侧栏底部）。本设计在单独的 worktree 中实现，不碰它。合并前按惯例检查 `git worktree list` 和其他分支（特别是 `machine-switch`，它也改 `app.py` 和侧栏指纹）。
- 只发布网页和 `services/api/`（`scripts/publish_cloud.py --deploy`），发布前与 Jonty 确认。bridge 不改、不重启，nginx 不改。

## 不做的事

- 不自动归档，也不自动取消归档。
- 不归档单个会话。
- 不在「新建任务」弹窗里隐藏或标记归档项目。
- 不提供「撤销」提示：取消归档同样只要两步。
