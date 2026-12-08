# 手机输入栏、逐条取消排队与会话重命名

## 用户操作

- 输入栏可用宽度不超过 480px 时，模型选择单独一行，额度、更多操作、停止和发送放在下一行。模型长名称可以换行；「…」打开「整理表达／撤销整理／清空输入」。宽屏保留原来的直接按钮。
- 首页普通会话输入栏采用相同的窄屏排版。触屏上的新操作入口、停止、发送、重命名和取消按钮采用至少 44px 的有效尺寸。
- Claude、Codex、Gemini 的网页排队指令均显示在输入框上方。每条右侧的 × 只取消这一条尚未开始的指令。当前运行任务、其他排队指令和正在编辑的草稿保留。
- 已开始执行的指令不接受「取消排队」，页面同步实际状态并说明未取消；任务仍可通过原有停止入口处理。
- 标题旁的铅笔可修改 Work Anywhere 中显示的会话名称。三个工具均支持；名称持久保存在桥接状态中，刷新、重启、原生会话重新扫描后保留。此功能不重写官方 CLI / 桌面应用的原始会话文件。

## 实现边界

桥接在每条会话上报告 `can_rename` 和 `can_cancel_queued`。前端根据实际能力展示功能，旧桥接不会出现无法使用的取消按钮；原桌面桥接保留自身的重命名和队列操作。

- `POST /threads/<id>/rename`：校验 1–200 字单行名称，在 `STATE` 中保存 `title_override`；原生扫描更新其他字段时保留自定义名称。
- `POST /jobs/<id>/cancel`：与 `claim_job()` 使用同一状态锁，只接受 waiting 状态；重复取消已撤回的指令幂等，运行中返回 409，未知指令返回 404。
- `/threads/<id>?queue=separate` 对三个工具返回独立的待执行队列；旧页面不带此参数时仍收到原来的等待消息。
- 其他页面创建的排队指令及刷新后恢复的队列也能逐条取消。响应丢失时只查询结果，不自动重发取消请求。错误信息和返回结果按原机器/会话归属处理。
- 云端已有 rename/cancel 转发路由，本次不更改云端 API 或登录逻辑。

本次从 `8bf99cd` 创建独立分支 `improve-cli-mobile-controls`，网页/API 基线与发布前线上哈希一致。合入此前已在 217/218 部署的 `fix-gemini-native-import`，保留 Gemini 完整历史接续；该合并不改变当前线上 HTML。主工作目录原有未提交改动没有纳入本次发布。

## 验证

- Python：`python3 -m unittest discover -s scripts -p 'test_*.py'`，264 项通过。新增测试覆盖逐条取消、取消与启动的先后顺序、幂等与持久化、三个工具的独立队列，以及重命名校验和原生扫描保留名称。
- `test_mobile_cli_controls.cjs`：覆盖三个工具 × 两种工作区模式 × 320/390px，四套主题，输入栏可读性与点击区域，整理/撤销/清空、其他页面的队列、刷新、取消失败与响应丢失、已启动竞争、重复点击、跨机器操作结果隔离、重命名保存与失败。
- `test_mobile_codex_queue.cjs`：原 Codex 队列顺序、历史分离、调度、停止与插入回归。
- `test_mobile_gemini_desktop.cjs`：Gemini 原会话复用、完整导入、终端恢复和桌面运行中保护回归。
- `test_mobile_rewrite.cjs`：原整理表达异步结果、编辑/切换/发送期间的草稿保护，以及手机操作入口回归。
- 更新旧测试中因首页新输入栏、近期会话重复入口而过期的定位器。浏览器检查使用 Chromium，未进行 iPhone Safari / 主屏幕应用真机验收。

浏览器命令环境：`PLAYWRIGHT_MODULE=/tmp/workanywhere-browser-check/node_modules/playwright`、`CHROME_PATH=/home/jghuang/.cache/ms-playwright/chromium-1228/chrome-linux64/chrome`。截图保存在隔离工作区的 `artifacts/cli-controls/`。

## 部署

云端仅发布已提交的 `apps/mobile/index.html`。217/218 只替换 `claude_bridge.py`，另外两份 Gemini 模块哈希已与运行版本核对一致。`scripts/deploy_bridge_patch_when_idle.py` 在独立用户服务中运行，等待连续两次没有网页运行/排队任务后备份并更新；如果运行代码被其他发布改变则停止覆盖。健康检查失败恢复代码，保留最新任务状态。

发布结果、备份路径与 217 的空闲更新状态在实际发布后补记。
