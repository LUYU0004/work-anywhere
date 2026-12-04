# 初版技术边界

手机端：录音、编辑转写、确认任务、查看文件与差异、处理执行中需要的决定。语音输入与任务提交分开；不做语音播报。

现有会话：Windows 桌面桥接读取用户本地 Codex 状态数据库及 app-server 的会话列表/历史，确认后以原会话 ID 调用 `codex exec resume`。本机通过受限 SSH 反向隧道连到云服务器的回环端口。电脑离线时只显示离线状态，不在云端伪造接续。当前非交互式 `exec resume` 尚不能提供完整的逐步审批 UI。

API：用户身份、项目授权、任务状态、增量事件和审计记录。移动端不持有服务器 SSH 私钥或模型密钥。

Runner：每个任务绑定明确的项目与工作区，Codex 在隔离进程/容器中运行。仅将该项目所需文件和权限交给任务；保留可取消、超时、重连和失败恢复能力。初版可用 `codex exec` 验证闭环，持续会话与审批界面再评估 Codex SDK 或 app-server。

凭据和部署：本项目独立于叨咪的 `/etc/knowyou.env`、`knowyou.service` 和 `/opt/knowyou`。私人测试版的 `voiceide.service` 仅监听本机，Nginx 在 `996.oridock.com` 提供 HTTPS 和独立访问口令。Codex 以 `voiceide` 身份在 rootless Podman 中运行，当前使用项目所有者的 ChatGPT 登录做单任务验证。未来多用户执行资源与叨咪服务分开规划。
