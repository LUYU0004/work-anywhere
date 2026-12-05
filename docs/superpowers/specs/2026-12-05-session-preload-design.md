# 会话预加载 — 设计

日期：2026-12-05　范围：`apps/mobile/index.html`、`services/bridge/native_sessions.py`、`services/bridge/claude_bridge.py` 及其测试。云端 API、nginx 和 Windows 的 `desktop_bridge.py` 不变。

## 背景

Jonty 反映两个时刻要等：从别的 App 切回网页时，当前会话的新输出要等一会儿才出来；点开另一个会话时，要看着灰色占位条加载。

按代码梳理，原因有三层：

1. **网页里一个等一个**：切回网页时先重连实时通道（`startEvents()`），通道的 `open` 事件触发后才请求新内容（`syncOnConnect` → `queueSync`），两个网络来回串在一起。网页被 iPhone 清掉后重新打开，要先等 `/api/codex/projects` 返回，才请求当前会话（`loadProjects()` → `loadHistory(false,true)`）。
2. **网页本地存得少**：内存只缓存 12 个会话（`maxCachedThreads`），重新加载后只剩 `workanywhere-swr-thread` 里最后打开的那一个。预取只在鼠标悬停或手指按下时开始（`threadButton()` 的 `pointerenter`/`pointerdown`）。
3. **217 每次整份重读**：`native_sessions.history()` 按文件签名缓存，会话文件一变就整份重新解析。2026-12-05 在 217 实测最近 12 个 Claude 会话，每次 0.02–0.55 秒，最大的 27MB 会话 0.55 秒。任务运行时文件不断变化，几乎每次请求都要重读。缓存最多 8 个会话（`HISTORY_CACHE_LIMIT`），会话多时被挤掉。

网页在后台时 iOS 会冻结它，网页里无法真正在后台运行。本设计的目标是：切回时内容已在，或在一个网络来回内出现；点开最近、运行中、未读的会话时不出现占位条。

## 一、网页

### 切回网页

- `visibilitychange` 变为可见、或 `pageshow` 时，如果期间断开过实时通道（`streamNeedCatchup` 为真），**立即** `queueSync({projects:true,history:true,jobs:true})`，同时调用 `startEvents()` 重连，两者不互相等待。
- 通道这次连上（`open` 或 `ready`）后，再排一次 `queueSync({projects:true,history:true})`。立即请求和通道建立之间如果有新内容，这一次补上。已有请求还在进行时，沿用 `dirty` 标记的规则，等它结束再发，不会并发重复。
- 现有的「通道出错后重连」路径（`onerror` 设置 `streamNeedCatchup`）行为不变。

### 重新打开网页

- `hydrateFromCache()` 找到上次打开的会话并画出缓存后，立即请求该会话的新内容（与 `loadHistory(false,true)` 相同的请求），与 `loadProjects()` 并行。
- `loadProjects()` 返回后，如果这次提前请求已经发出，不再重复请求该会话。
- 列表返回后发现该会话已不存在时，处理方式与现在相同。

### 本地会话缓存

- 存在 IndexedDB：数据库 `workanywhere`，对象仓库 `threads`，键为会话 id，值为 `{id, messages, nextCursor, updatedAt, usedAt}`：
  - `messages`、`nextCursor`：最近一次取到的那一页，原样保存，不截断，保证「加载更早的消息」的游标仍然正确。
  - `updatedAt`：取内容时列表上该会话的 `activityTime()`，用于判断缓存是否过期。
  - `usedAt`：最后一次打开或写入的时间，用于淘汰。
- 最多 20 个会话，超出时淘汰 `usedAt` 最早的。单个会话序列化后超过 1MB 不存（打开时照旧显示占位条）。
- 写入时机：会话内容请求成功后（打开、自动同步、预取）。只保存已确认的消息，未确认的本地待发消息（`pending`）不写入。
- 打开网页时异步读入内存缓存，内存上限 `maxCachedThreads` 从 12 改为 20。读入前用户就点开的会话按现有逻辑处理，读入时不覆盖内存里已有的更新内容。
- `workanywhere-swr-thread`（localStorage，同步读取）保留，仍负责首次绘制最后打开的那个会话。
- 退出登录（`#signOut`）时删除整个 `workanywhere` 数据库，与现在清理 localStorage 的做法一起进行。
- IndexedDB 不可用（如隐私模式）时静默跳过，行为与现在相同。
- 多机器切换合并后：会话 id 是 UUID，不同机器不会冲突，缓存不用按机器分开。

### 后台预取

- 每次项目列表刷新（`loadProjects()` 成功）后，在 `visibleThreadEntries()` 范围内挑选：
  - 运行中的会话（`isRunning`）；
  - 已结束未读的会话（`completionUnread`）；
  - 按 `activityTime` 最近的 5 个会话。
- 去掉当前打开的会话（它有自己的同步），再去掉缓存未过期的（缓存的 `updatedAt` 不小于列表上的 `activityTime`）。
- 剩下的按「运行中、未读、最近」的顺序预取，每轮最多 8 个，同时最多 2 个请求。页面变为不可见时，不再发新的预取请求。
- 预取用现有的 `prefetchThread()` 请求（`limit=initialHistoryLimit`）。已有缓存的会话，用新内容替换缓存，但保留未确认的本地待发消息。
- 悬停和按下时的预取保留。

## 二、217 的 bridge

### Claude 会话只读新增部分

- `native_sessions.history()` 对 Claude 会话改为增量解析。每个会话保存：
  - 文件的 `st_dev`、`st_ino` 和已读到的字节位置（只算完整的行，末尾不完整的一行留到下次）；
  - 精简节点表：`uuid` → `(parentUuid, type, isMeta, text, stop_reason)`。`text` 只为 `user`/`assistant` 且非 `isMeta` 的行计算（`text_parts()`，截断到 30000 字符），其余为空。不保存工具输出等原始内容；
  - 最后一个 `user`/`assistant` 行的 `uuid`；
  - 上次拼出的消息列表。
- 每次调用：
  - 设备号或 inode 变了，或文件比已读位置短：丢弃状态，从头读。
  - 文件变长：只读新增的完整行，按原规则（跳过 `isSidechain` 和没有 `uuid` 的行，后出现的同 `uuid` 覆盖先出现的）更新节点表和最后一行，再沿父链重新拼出消息。
  - 文件没变：直接返回上次的消息列表。
- 结果必须与整份重读（现有 `_read_history()`）**完全一致**。`_read_history()` 保留，作为测试的对照。
- Codex 和 Gemini 会话仍按现有方式整份读取，按文件签名缓存。

### 缓存

- 缓存上限从 8 个会话、8MB 改为 32 个会话、64MB。Claude 会话的大小按精简节点表的文字量估算，其他会话沿用现有估算。
- 同一会话的增量更新加锁，请求线程和提前读线程不会同时解析同一个会话，也不会把状态写乱。

### 提前读

- `native_monitor()` 每轮（4 秒）结束后，挑出满足以下条件的会话：有 `native_path`；文件签名与上次提前读时不同；会话有运行中的任务，或文件在 10 分钟内修改过。
- 放进一个单独的后台线程依次调用 `native_sessions.history()`，不持有 `LOCK`。队列中已有的会话不重复加入。
- 提前读出错时只记一行日志（与现有监控线程的写法相同），不影响其他会话。

## 三、测试

**Python（`scripts/test_native_sessions.py` 中新增用例）**：

- 增量解析与 `_read_history()` 一致：逐步追加行、一次追加多行、末尾有不完整的行、出现回退分支（`parentUuid` 指向较早的节点）、同一 `uuid` 重复出现、`isSidechain` 和 `isMeta` 行。
- 文件被截断、被替换成新文件（inode 改变）时从头读，结果正确。
- 文件没变时不读文件（可通过计数或打桩验证）。
- 缓存淘汰按新上限进行。
- 提前读只挑选有运行中任务或 10 分钟内修改过的会话，队列不重复。

**浏览器（新增 `scripts/test_mobile_preload.cjs`，沿用现有模拟方式）**：

- 切回网页：会话内容请求在实时通道连上之前发出；通道连上后再请求一次。
- 重新打开网页：会话内容请求和 `/api/codex/projects` 同时发出，列表返回后不重复请求。
- 本地缓存：请求成功后写入 IndexedDB；重新加载后点开缓存过的会话，不出现 `.skeleton-list`；超过 20 个时淘汰最早的；超过 1MB 不存；未确认的待发消息不写入。
- 后台预取：挑选的会话和顺序正确；每轮不超过 8 个、同时不超过 2 个；缓存未过期的不取；页面不可见时不取。
- 退出登录后 `workanywhere` 数据库被删除。

现有的 Python 测试和浏览器测试全部通过。

## 四、上线

1. 先发布网页（`scripts/publish_cloud.py --deploy`），发布前与 Jonty 确认。网页改动对 Windows 用户同样生效，不依赖 bridge 的改动。
2. 再更新 217 的 bridge：确认 `state.json` 里没有运行中或等待中的任务，备份到 `~/.local/share/workanywhere/backup-<时间>-<名称>/`，复制提交后的文件，`systemctl --user restart workanywhere-claude.service`。重启前与 Jonty 确认。
3. 上线后在 217 用同样的方法复测：对正在写入的大会话连续调用 `native_sessions.history()`，第二次起应明显快于整份重读。
4. 218 的 bridge 在多机器切换上线时一起更新。

## 五、与项目归档的关系

两者都改 `apps/mobile/index.html`，但位置不同：归档改侧栏分组，本设计改会话加载和缓存。各自在单独的 worktree 中开发，依次合并，后合并的一方负责解决冲突。

## 不做的事

- 不做浏览器推送通知，不在网页关闭时运行任何代码。
- 不在云端保存会话内容。
- Codex 和 Gemini 会话不做增量解析。
- 不改 Windows 的 `desktop_bridge.py`。
