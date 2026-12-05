# 命令输出折叠设计

日期：2026-12-05　范围：`apps/mobile/index.html` 及其测试。桥接和云端不变。

## 一、背景

会话里每次工具调用都显示成一个深色代码块（`.bubble.command`）。Bash 类命令的块里是「$ 命令」加输出的最后 2000 个字符，最高 240px，块内滚动；读文件、改文件等是一行「▶ Read · app.py」。Claude 一轮常连跑十几条命令，满屏都是这种块。Jonty 基本不看命令输出，希望默认折叠。

近期 Claude 会话的工具调用中，Bash 约 6100 次，Edit、Read、Write 各几百次；Codex 的命令基本都是 `exec`。

## 二、规则

对所有会话生效：Claude、Codex、Gemini，以及 Windows 用户的 Codex 桌面版会话。所有后端的工具调用到网页上都是 `role: 'command'` 的消息，只改网页即可。

**分组**：消息区里连续的命令消息为一组。任何其他消息（用户消息、文字回复、Claude 在命令之间的说明、状态消息、轮次分隔）都会结束一组。

**收起（默认）**：每组只显示一行摘要，浅色小字，左侧一个折叠箭头，不是深色块。历史记录和正在运行的任务都默认收起。摘要只列出数量不为零的类别，顺序固定：

- 「运行了 N 条命令」：首行以 `$ ` 开头，或工具名是 `Bash`、`bash`、`shell`、`exec`、`exec_command`、`run_command`（Claude 流式输出时，命令块先显示「▶ Bash」，之后才换成「$ 命令」）。
- 「读了 N 个文件」：工具名是 `Read`、`read_file`、`view_file`、`NotebookRead`。
- 「改了 N 个文件」：工具名是 `Edit`、`MultiEdit`、`Write`、`NotebookEdit`、`fileChange`、`apply_patch`、`replace_file_content`、`multi_replace_file_content`、`write_to_file`。
- 「其他 N 项」：其余工具，如子任务、搜索、网页查询。

读文件、改文件按「▶ 工具 · 文件名」中的文件名去重，同一个文件改 5 次只算 1 个；没有文件名的每次都算 1 个。各类别之间用「 · 」连接，例如「运行了 5 条命令 · 读了 2 个文件 · 改了 1 个文件 · 其他 2 项」。

**运行中**：如果当前会话在运行（`isRunning(selectedThread)`），且这一组是消息区的最后一项，或组里有正在流式输出的命令，摘要改为左侧绿色跳动圆点加「正在运行 · <该组最后一项的首行>」，过长截断。会话停止或组后出现了文字回复，就变回计数摘要。

**展开**：

- 点摘要行：这组展开，每项显示一行（该消息的首行，例如「$ git status」「▶ Read · app.py」），过长截断。再点摘要行收起。
- 点展开后的某一行：这一项变成现在的深色块，显示完整命令和输出（最高 240px，块内滚动）。再点一次变回一行。点击时如果页面上有选中的文字，则不切换，方便复制输出。
- 已展开的组里新增的项，按一行显示，不自动打开。
- 展开状态按消息 id 记在内存里：同一会话内的自动同步和重新渲染不会把它收回；切换会话或刷新页面后全部收起。

**不变的**：文字回复照常显示；命令消息的内容、桥接传来的输出长度不变；不区分命令成功或失败（消息里没有退出码）。

## 三、实现

**DOM 结构不变**：命令气泡仍是 `#messages` 的直接子元素。现有的同步代码靠 `[...box.children]` 和 `data-message-id` 查找、更新、替换气泡，把命令包进分组容器会破坏这些逻辑。改为：

- 每组第一项前插入一个摘要按钮：`<button class="command-group" type="button" aria-expanded="false">`。它没有 `data-message-id`，现有代码按 id 查找时自然跳过。
- 每个命令气泡用 `data-fold` 表示状态：`hidden`（组收起）、`line`（组展开、本项收起）、`open`（本项展开）。不能用 class，因为 `updateBubble()` 每次都会重写 `className`。

**折叠计算 `foldCommands()`**：按顺序扫描 `#messages` 的子元素，切出连续命令组；对每组复用或新建紧挨在前面的摘要按钮，删除不再对应任何组的摘要按钮；写入每项的 `data-fold` 和摘要文字。只在值有变化时写 DOM，所以重复调用不会产生新的变化。

**触发时机**：

- `#messages` 上的 `MutationObserver`（`childList`）：覆盖所有新增、替换、删除、向前加载更早消息的路径。回调里运行 `foldCommands()`，结束后调用 `takeRecords()` 丢掉它自己产生的变更记录。
- `updateBubble()` 更新命令消息时：内容变化会影响摘要（「▶ Bash」→「$ 命令」）。用微任务合并，同一轮只算一次。
- `renderActivity()`：会话开始或停止运行时，更新「正在运行」状态。

**展开状态**：`expandedCommandGroups`（组内任一项的 id 在集合里即为展开；展开时加入组内全部 id，收起时全部移除）和 `openCommands` 两个 `Set`。打开另一条会话时清空。消息 id 在流式结束时可能被换成最终 id，这时这一项的展开状态会丢失，按收起处理，可以接受。

**交互**：在 `#messages` 上做事件委托。摘要是原生按钮；`line`、`open` 状态的命令气泡加 `role="button"`、`tabindex="0"`、`aria-expanded`，回车和空格可切换；`hidden` 状态的不可聚焦。

**样式**：

- `[data-fold=hidden]`：`display:none`。
- `[data-fold=line]`：透明背景、等宽 12px、次要文字颜色，不显示「命令输出」标签，只显示首行，单行截断（`white-space:pre`、`overflow:hidden`、`text-overflow:ellipsis`，高度一行）。
- `[data-fold=open]`：沿用现在 `.bubble.command` 的深色块样式。
- `.command-group`：一行，左侧箭头（展开时旋转 90°）；运行中时用现有 `stream-pulse` 动画的绿色圆点。最小点击高度 32px，手机上 44px。

**滚动位置**：折叠会改变内容高度。`foldCommands()` 有改动时：如果 `stickToBottom`，结束后滚到底部；否则改动前记下视口内第一条消息的位置，改动后把 `scrollTop` 补回同样的偏移（Safari 不支持 `overflow-anchor`，不能依赖浏览器自动锚定）。向前加载更早的消息、展开或收起组时，视口内容不跳动。

## 四、测试

新增 `scripts/test_mobile_command_fold.cjs`（Playwright，假后端，手机和桌面两种视口）：

- 历史为「文字、3 条命令、文字、读 1 个文件加改同一文件 2 次」时，出现两个摘要，分别是「运行了 3 条命令」和「读了 1 个文件 · 改了 1 个文件」；命令气泡不可见，文字回复可见。
- 点摘要后每项一行，只显示首行；点一项后完整输出可见；选中输出文字时点击不收回；再点一次收回；再点摘要全部收起。
- 会话运行中，流式新增「▶ Bash」再变为「$ pytest -q」时，加入最后一组，摘要为「正在运行 · $ pytest -q」；会话停止后变回计数。
- 自动同步重新渲染后，展开状态保留；切换会话后全部收起。
- 向前加载更早的消息时，视口内第一条消息的位置不变（误差 2px 内）；在底部时，折叠后仍在底部。
- `provider: 'codex'`（Windows 桌面版）和 `provider: 'multi'` 两种后端都折叠。
- 摘要按钮和命令行可用键盘切换，`aria-expanded` 正确。

现有测试全部通过。`test_mobile_streaming.cjs` 检查命令气泡的 class 和 `textContent`，不受隐藏影响。

## 五、开发与上线

- 在 `.worktrees/command-fold`（分支 `command-fold`，从 main 开出）开发。`machine-switch`、`project-archive`、`session-preload` 也改 `index.html`，后合并的一方解决冲突。本功能只碰消息区，预计冲突很小。
- 只发布网页。发布前询问 Jonty。
