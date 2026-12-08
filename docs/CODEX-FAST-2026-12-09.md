# Codex Fast 速度选择

在 Codex CLI 工作区，输入框模型名称旁的 ⚡ 按钮打开速度选择：跟随 Codex、标准、Fast。首页普通会话和新建任务也支持。Fast 是原生推理服务的输出速度选项，会增加额度消耗；不改变推理强度设置。

浏览器按服务器和模型保存偏好，刷新后保留。按钮表示下一条消息的选择，不能用来判断已经运行的任务速度。默认跟随 Codex；不会改写机器的全局配置。

## 参数与兼容性

- 原生模型目录的 `service_tiers` / `additional_speed_tiers` 决定模型是否支持 Fast；本机 app-server 的 JSON schema 必须支持 `serviceTierForTurn`，网页才显示入口。探测按二进制修改时间缓存，升级后重新检测。
- 每条任务保存发送时的 `speed`。Fast 在 `turn/start` 映射到模型提供的 `priority` 或 `fast`；标准显式发送 `default`，覆盖机器的全局 Fast；跟随 Codex 时不发送此字段。
- 默认模型在 `thread/start` / `thread/resume` 解析后再次检查，不能开启 Fast 时给出明确错误。
- 运行中切换速度会排队到下一轮；当前轮无法改服务速度。插入消息因停止而重新排队时保留原速度。
- 不支持的模型、旧 CLI / 旧桥接、原桌面桥接隐藏入口，不给其他工具发送速度参数。
- 云端 API 已转发完整任务正文，本次不修改或部署 API。

## 验证

- `test_claude_bridge.py`：111 项通过，含三种速度、实际解析模型、参数校验、速度变化排队和插入重排。
- `test_native_sessions.py`：73 项通过，含旧 schema 不显示能力、不同模型支持范围、探测缓存与二进制更新失效。
- `test_mobile_codex_speed.cjs`：回复、新任务、首页普通会话的实际请求参数；刷新记忆、不同服务器隔离、旧桥接隐藏、键盘焦点；320 / 390 / 1280px 和四套主题的尺寸、溢出检查。
- `test_mobile_model_menu.cjs`、`test_mobile_steer.cjs`、`test_mobile_codex_message_sync.cjs` 通过。浏览器使用 Chromium，未进行 iPhone Safari / 主屏幕应用真机验收，也未测量 Fast 的实际加速倍数。
- 全量脚本测试有 20 个加载错误：当前主分支 API 引用了未入库的 `machine_names.py`，桌面桥接引用了未入库的 `text_preview.py`。这两处导入和缺失在本次修改前已经存在，本次不覆盖线上 API 或桌面桥接。
- 218 的现有桥接含项目管理功能，与主分支不同。以主分支为共同基线三方合并后，仅追加本次 30 行增加 / 6 行删除的 Fast 补丁；该版本的两项 Fast 执行测试通过。没有用主分支覆盖它的项目管理代码。

测试日志及截图位于隔离工作区 `/tmp/workanywhere-codex-fast-20261209/artifacts/codex-fast/`。主工作目录原有未提交修改保持原样。

## 发布与回滚

网页仅通过受限发布通道更新已提交的 `apps/mobile/index.html`，比对已审核基线哈希，检查登录返回码和 API 哈希不变。

217 / 218 分别暂存 `claude_bridge.py` 与 `native_sessions.py`，通过独立用户服务运行 `deploy_bridge_patch_when_idle.py`。连续两次确认无运行 / 排队任务后才备份并重启。上线前复核原文件哈希，检测到其他发布则停止。健康检查验证原控制能力和 `/models` 的 Fast 能力；失败只回滚代码，保留最新任务状态。

每台机器的暂存目录保留 manifest、实际安装文件、更新脚本和成功后的 `result.json`；备份路径以该结果为准。回滚应在空闲时恢复备份中的两份代码并重启桥接，不使用旧任务状态覆盖新任务。
