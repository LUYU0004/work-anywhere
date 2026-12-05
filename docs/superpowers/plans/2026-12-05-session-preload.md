# 会话预加载 — 实施计划

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 切回网页时内容已在，或在一个网络来回内出现；点开最近、运行中、未读的会话时不出现占位条。

**Architecture:** 217 的 bridge 对 Claude 会话改为增量解析（只读新增的完整行，保存精简节点表），并由一个后台线程在 `native_monitor()` 每轮之后提前读活跃会话。网页把会话内容存进 IndexedDB，切回和重新打开时把请求与实时通道、项目列表并行发出，列表刷新后在后台预取运行中、未读和最近的会话。

**Tech Stack:** Python 3 标准库（`unittest`、`threading`、`weakref`）；原生 HTML/JS（IndexedDB）；Playwright 浏览器测试。设计文档：`docs/superpowers/specs/2026-12-05-session-preload-design.md`。

## Global Constraints

- 只改 `services/bridge/native_sessions.py`、`services/bridge/claude_bridge.py`、`apps/mobile/index.html`，测试加在 `scripts/test_native_sessions.py`、`scripts/test_claude_bridge.py`，新增 `scripts/test_mobile_preload.cjs`。云端 API、nginx、`desktop_bridge.py` 不改。
- 增量解析的结果必须与 `_read_history()` **完全一致**；`_read_history()` 保留，作为测试的对照。
- bridge 缓存上限：32 个会话、64MB（`HISTORY_CACHE_LIMIT = 32`、`HISTORY_CACHE_BYTES = 64 * 1024 * 1024`）。
- 提前读的条件：有 `native_path`；文件签名与上次提前读时不同；有运行中的任务，或文件在 10 分钟内修改过。解析时不持有 `LOCK`。
- IndexedDB：数据库 `workanywhere`，对象仓库 `threads`，值为 `{id, messages, nextCursor, updatedAt, usedAt}`；最多 20 个会话；序列化后超过 1MB 不存；`pending` 消息不写入；不可用时静默跳过。
- 内存缓存 `maxCachedThreads` 从 12 改为 20。`workanywhere-swr-thread` 保留。
- 后台预取：每轮最多 8 个，同时最多 2 个请求，顺序为「运行中、未读、最近 5 个」，页面不可见时不发新请求。
- 网页改动只限会话加载、缓存和同步相关的代码，不重排无关的行（项目归档在并行修改侧栏）。
- 现有测试不改，全部通过（`scripts/test_web_login.cjs` 需要 `test_web_login.py` 提供的真实 Nginx 环境，单独运行在 main 上也失败，不算回归）。
- `apps/mobile/index.html`、`services/bridge/native_sessions.py`、`services/bridge/claude_bridge.py` 使用 CRLF 换行，每次提交前运行「换行规范化」；测试文件用 LF。

## 开始之前

1. 在 worktree `.worktrees/session-preload`（分支 `session-preload`）中实施，不合并、不推送、不部署。
2. Python 测试：

   ```sh
   /home/jghuang/anaconda3/bin/python3 -m unittest discover -s scripts -p 'test_*.py'
   /home/jghuang/anaconda3/bin/python3 -m unittest discover -s services/runner -p 'test_*.py'
   ```

3. 浏览器测试：

   ```sh
   export PLAYWRIGHT_MODULE=/tmp/workanywhere-browser-check/node_modules/playwright
   export CHROME_PATH=/home/jghuang/.cache/ms-playwright/chromium-1234/chrome-linux64/chrome
   for t in scripts/test_*.cjs; do timeout 120 node "$t" >/dev/null 2>&1 && echo "ok   $t" || echo "FAIL $t"; done
   ```

4. 换行规范化：

   ```sh
   /home/jghuang/anaconda3/bin/python3 - <<'EOF'
   from pathlib import Path
   for name in ('apps/mobile/index.html', 'services/bridge/native_sessions.py', 'services/bridge/claude_bridge.py'):
       p = Path(name)
       p.write_bytes(p.read_bytes().replace(b'\r\n', b'\n').replace(b'\n', b'\r\n'))
   EOF
   git -c core.whitespace=cr-at-eol diff --check
   ```

---

### Task 1: Claude 会话增量解析和新的缓存上限

**Files:**
- Modify: `services/bridge/native_sessions.py`（`history()` 及新增的增量解析函数）
- Test: `scripts/test_native_sessions.py`

**Interfaces:**
- Produces: `native_sessions.history(item)` 对 Claude 会话增量解析，返回值与 `_read_history(item)` 相同；`HISTORY_CACHE` 中 Claude 会话的条目是带 `lock`、`weight` 的解析状态对象，Codex 条目仍是 `(stamp, messages, weight)`。

- [ ] **Step 1: 写失败的测试**。新增一个对照函数：每次改动文件后断言 `native.history(item) == native._read_history(item)`。用例覆盖：逐行追加、一次追加多行、末尾有不完整的行（写一半的 JSON，以及没有换行的完整 JSON）、回退分支（`parentUuid` 指向较早的节点）、同一 `uuid` 重复出现、`isSidechain` 和 `isMeta` 行；文件被截断、被替换成新文件（inode 改变）时从头读；文件没变时不调用读取函数（用 `patch.object(..., wraps=...)` 计数），只追加时只读新增的字节（记录 `seek` 的位置）；33 个会话时最早的被淘汰、上限为 32 和 64MB；Claude 条目的权重按节点表文字量估算（把 `HISTORY_CACHE_BYTES` 临时调小验证淘汰）；随机生成的追加序列与整份重读一致。
- [ ] **Step 2: 运行，确认失败**（`python -m unittest scripts.test_native_sessions -v`，新用例因缺少增量状态和新上限而失败）。
- [ ] **Step 3: 实现**。
  - `HISTORY_CACHE_LIMIT = 32`，`HISTORY_CACHE_BYTES = 64 * 1024 * 1024`。
  - 新增 `_ClaudeHistory` 状态：`ident=(st_dev, st_ino)`、`offset`（已读完整行的末尾）、`tail`（`offset` 前最多 64 字节，用来发现原地重写）、`nodes`（`uuid -> (parentUuid, type, isMeta, text, stop_reason)`，`text` 只为非 `isMeta` 的 `user`/`assistant` 行计算 `text_parts()[:30000]`）、`last`、`stamp`、`messages`、`weight`，以及每个会话自己的 `threading.Lock`。
  - 同一会话只有一个状态对象：用 `weakref.WeakValueDictionary` 记录仍在使用的状态，缓存淘汰后正在解析的线程和新请求仍共用同一把锁。
  - 每次调用：签名（`dev, ino, size, mtime_ns, ctime_ns`）没变就直接返回 `messages`；`ident` 变了或文件比 `offset` 短就从头读；否则从 `offset - len(tail)` 读到文件末尾，`tail` 对不上也从头读。只把以 `\n` 结尾的部分并入节点表（按原规则跳过 `isSidechain` 和没有 `uuid` 的行，后出现的覆盖先出现的），用 `bytes.splitlines()` 分行、严格按 UTF-8 解码（与文本模式整份读取一致）。末尾不完整的部分不并入状态，但如果它本身能解析成 JSON，就像整份重读那样临时叠加（`ChainMap`）后再拼消息，保证结果一致。拼消息沿父链从 `last` 往回走，规则与 `_read_history()` 相同。
  - 更新中出错时丢弃状态再抛出，下次从头读。读完后文件大小与已读字节一致才记住签名，否则下次再检查。
  - 权重：每个节点 `4 * len(text) + 常数`（常数按实测的内存占用定），超过 `HISTORY_CACHE_BYTES` 的不放入缓存。淘汰按条数和总权重，从最久未用的开始。
- [ ] **Step 4: 运行，确认通过**，并运行全部 Python 测试。
- [ ] **Step 5: 换行规范化后提交**：`Parse Claude session files incrementally and keep more histories cached`。

### Task 2: bridge 提前读活跃会话

**Files:**
- Modify: `services/bridge/claude_bridge.py`（`native_monitor()`、新增提前读队列和线程、`__main__` 启动线程）
- Test: `scripts/test_claude_bridge.py`

**Interfaces:**
- Consumes: Task 1 的 `native_sessions.history(item)`。
- Produces: `queue_preread()`（选出会话放进队列）、`preread_next(block=True)`（取出一个会话提前读，队列为空且 `block=False` 时返回 `False`）、`preread_worker()`（后台循环）。

- [ ] **Step 1: 写失败的测试**：建四个会话——10 分钟内修改过的、很久以前修改但有运行中任务的、很久以前修改且空闲的、没有 `native_path` 的；`queue_preread()` 只放进前两个，再调用一次不重复加入；`preread_next(block=False)` 依次调用 `history()`，调用时不持有 `LOCK`；读过后文件没变不再加入，追加内容后再加入；`history()` 抛错时只打印一行 `Session pre-read failed: <异常名>`，其余会话照常读；`native_monitor()` 每轮在 `refresh_native()` 之后调用 `queue_preread()`，即使 `refresh_native()` 出错。
- [ ] **Step 2: 运行，确认失败**（函数不存在）。
- [ ] **Step 3: 实现**。`PREREAD_WINDOW = 600`。`queue_preread()` 在 `LOCK` 内只复制会话的 `id/provider/native_id/native_path/cwd` 和运行中任务的会话集合，出锁后 `stat` 文件、比较 `(dev, ino, size, mtime_ns)` 与上次提前读的签名；只挑 `history()` 会缓存的 Claude 和 Codex 会话（Gemini 每次都整份读，提前读没有用处）；队列用 `deque` 加集合去重，`threading.Condition` 唤醒。`preread_next()` 先记签名再调用 `native_sessions.history()`，成功后保存签名，最后把会话移出去重集合。`native_monitor()` 每轮在 `refresh_native()` 之后单独 `try` 调用 `queue_preread()`。`__main__` 启动 `preread_worker` 线程。
- [ ] **Step 4: 运行，确认通过**，并运行全部 Python 测试。
- [ ] **Step 5: 换行规范化后提交**：`Pre-read active sessions in the background after each native refresh`。

### Task 3: 网页切回和重新打开时并行请求

**Files:**
- Modify: `apps/mobile/index.html`（`visibilitychange`/`pageshow` 监听、启动流程、`loadProjects()` 中的 `hydratedFromSwr` 分支）
- Create: `scripts/test_mobile_preload.cjs`

**Interfaces:**
- Produces: `resumeEvents()`（可见时：断开过就先 `queueSync({projects:true,history:true,jobs:true})`，再 `startEvents()`）；`bootHistory`（重新打开时提前发出的会话请求的 Promise）。

- [ ] **Step 1: 写失败的测试**。可控的假 `EventSource`（记录实例，测试里手动 `open()`），请求日志按顺序记录。场景一：打开会话、通道连上；改 `document.hidden` 并派发 `visibilitychange` 隐藏再显示；断言会话内容请求在新通道 `open` 之前就已发出，`open` 后又有一次请求。场景二：打开会话后，挂起 `/api/codex/projects` 并 `page.reload()`；断言列表还没返回时会话内容请求已发出；放行后等待，断言重新加载后该会话只请求一次。
- [ ] **Step 2: 运行，确认失败**。
- [ ] **Step 3: 实现**。`visibilitychange` 变为可见和 `pageshow` 改为调用 `resumeEvents()`；`syncOnConnect` 保持不变（`streamNeedCatchup` 仍为真，连上后再排一次同步；已有请求在进行时由 `dirty` 标记合并）。启动时 `hydrateFromCache()` 之后，如果 `hydratedFromSwr`，立即 `bootHistory=loadHistory(false,true)`；`loadProjects()` 的 `hydratedFromSwr` 分支改为 `await (bootHistory||loadHistory(false,true))`，不再重复请求。
- [ ] **Step 4: 运行新测试和全部浏览器测试，确认通过**。
- [ ] **Step 5: 换行规范化后提交**：`Sync right away when the page comes back and request the reopened session with the list`。

### Task 4: IndexedDB 会话缓存和退出登录时删除

**Files:**
- Modify: `apps/mobile/index.html`（缓存常量、新增 IndexedDB 函数、`prefetchThread()`/`loadHistory()` 成功后写入、启动时读入、`#signOut`）
- Test: `scripts/test_mobile_preload.cjs`

**Interfaces:**
- Produces: `threadDb()`（打开数据库的 Promise，不可用时为 `null`）、`storeThread(id)`（把内存缓存里该会话已确认的消息写入，并记下 `updatedAt`）、`threadDbLoaded`（启动时读入内存完成的 Promise）、`dropThreadDb()`（关闭连接并删除数据库，最多等 1.5 秒）、`listedTime(id)`（列表上该会话的 `activityTime()`）。

- [ ] **Step 1: 写失败的测试**（每个场景新建浏览器上下文）：打开会话后 IndexedDB 里有该会话；加一条未确认的待发消息再同步，写入的内容里没有它；先后打开 B、A，重新加载，等 B 读入内存后打开 B（B 的请求挂起），不出现 `.skeleton-list`，显示缓存的内容；连续预取 22 个会话，库里只剩 20 个，最早的两个被淘汰；一个超过 1MB 的会话不写入；退出登录后 `indexedDB.databases()` 里没有 `workanywhere`，localStorage 照旧被清理。
- [ ] **Step 2: 运行，确认失败**。
- [ ] **Step 3: 实现**。`maxCachedThreads=20`。数据库版本 1，`threads` 以 `id` 为键，建 `usedAt` 索引用于淘汰；`onversionchange` 时关闭连接。写入：`{id,messages:已确认的消息,nextCursor,updatedAt,usedAt}`，`JSON.stringify` 后超过 1048576 个字符就删除旧记录不写；写后按 `usedAt` 索引淘汰到 20 个；`usedAt` 单调递增。`loadHistory()` 成功（三种请求）和 `prefetchThread()` 成功后，先把 `updatedAt=listedTime(id)` 记到内存条目上再 `storeThread(id)`。启动时读入：按 `usedAt` 从旧到新插入，内存里已有的会话不覆盖且保持更新的位置，最后截到 20 个。`#signOut` 清理 localStorage 后 `await dropThreadDb()` 再跳转。所有 IndexedDB 操作出错都静默忽略。
- [ ] **Step 4: 运行新测试和全部浏览器测试，确认通过**。
- [ ] **Step 5: 换行规范化后提交**：`Keep recent sessions in IndexedDB and delete them on sign-out`。

### Task 5: 网页后台预取

**Files:**
- Modify: `apps/mobile/index.html`（`prefetchThread()` 增加刷新模式、新增 `prefetchRecent()`/`pumpPrefetch()`、`loadProjects()` 成功后调用）
- Test: `scripts/test_mobile_preload.cjs`

**Interfaces:**
- Consumes: Task 4 的 `threadDbLoaded`、`storeThread()`、`listedTime()`。
- Produces: `prefetchThread(id,refresh=false)` 返回请求的 Promise（不请求时返回 `null`）；`prefetchRecent()`。

- [ ] **Step 1: 写失败的测试**：列表里有 2 个运行中、2 个未读（`desktop_unread`）和 10 个空闲会话；加载后预取的顺序为运行中（按最近）、未读、最近，共 8 个，同时进行的请求不超过 2 个；再刷新一次列表，未过期的不再取，第 9 个最近的会话被取；把一个会话的 `updated_at` 调大后只重取它，并且它缓存里未确认的待发消息保留；打开的会话不被预取；一轮进行中页面变为不可见后不再发出新的预取请求。
- [ ] **Step 2: 运行，确认失败**。
- [ ] **Step 3: 实现**。`prefetchThread(id,refresh)`：刷新模式跳过「已有缓存」检查，改为跳过打开的会话和未过期的缓存（`threadCache.get(id)?.updatedAt>=listedTime(id)`）；成功后若该会话已被打开则不动缓存，否则 `reconcilePending()` 后用新内容加上剩下的待发消息替换缓存，再 `storeThread()`。`prefetchRecent()` 等 `threadDbLoaded` 后，在 `visibleThreadEntries()` 中按 `activityTime` 排序去重，依次取运行中、`completionUnread`、最近 5 个，去掉打开的和未过期的，取前 8 个替换队列；`pumpPrefetch()` 在页面可见时最多保持 2 个请求。`loadProjects()` 成功处理完列表（包括打开会话的请求）后调用 `prefetchRecent()`。悬停和按下时的预取不变。
- [ ] **Step 4: 运行新测试和全部测试，确认通过**。
- [ ] **Step 5: 换行规范化后提交**：`Prefetch running, unread and recent sessions in the background`。

### Task 6: 实测

- [ ] 在 217 上用 worktree 里的 `native_sessions`（只读）：取 `~/.claude/projects/*/*.jsonl` 最大的 3 个，复制到 `/tmp`，记录第一次 `history()` 的耗时；在副本末尾追加几行它自己的内容后，记录第二次的耗时，并与 `_read_history()` 对照结果是否一致。原文件不改。

## 实施中的调整

- **会话文件保持打开**：217 装有 Trend Micro 的实时扫描（`vls_agent`），大文件每次改动后的第一次 `open()` 要 0.35–0.5 秒，与解析无关。增量解析的状态因此一直持有文件句柄，只在从头读（inode 改变、变短、原地重写）、会话被移出缓存或文件被删除时关闭。追加 5 行后的读取从约 0.5 秒降到 0.5 毫秒。
- **打开未过期的缓存即算已读**：后台预取后，打开运行结束的未读会话时直接显示缓存。缓存的 `updatedAt` 不小于列表上的活动时间时，它已包含结束的那一轮，所以立即清除未读标记，不等同步返回（`scripts/test_activity_popup.cjs` 依赖这一点）。
- **提前读只挑 Claude 和 Codex 会话**：Gemini 的历史每次都整份读、不缓存，提前读没有用处。
- **与多机器切换合并后**：提前请求、切回时的立即同步和预取都经 `api()` 发给当前机器，切换机器后旧机器的请求被中止、迟到的回答被丢弃，不写入内存缓存。`useMachine()` 另外清空预取队列（否则旧机器剩下的会话会被发到新机器），复位 `hydratedFromSwr`/`bootHistory`，并把 IndexedDB 重新读入内存（按 UUID 存，两台机器不会冲突）。新机器的列表读到后照常开始一轮预取。
