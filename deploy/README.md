# 996 私人测试版部署

- 源码：`/opt/voice-ide`，运行账号 `voiceide`。
- 工作台：`voiceide.service`，仅监听 `127.0.0.1:18996`。
- 公网入口：`996.oridock.com`，由 Nginx 终止 HTTPS 并做 Basic Auth。
- 访问账号：`lipengwan267`。密码只在运行检查时经标准输入传递；服务器的 `/etc/nginx/voiceide.htpasswd` 只保存哈希，不提交到 Git。
- 项目白名单：`/var/lib/voiceide/registry.json`；当前仅有 `voice-ide`。
- 任务与事件：`/var/lib/voiceide/runtime`，不放在公开静态目录。
- Codex：`/var/lib/voiceide/bin/codex`，凭据在独立 `CODEX_HOME`。单任务容器限额 700 MB、1 CPU、128 个进程。
- 本机 Codex 会话：Windows 上 `desktop_bridge.py` 只监听 `127.0.0.1:18997`，使用受限 SSH 用户 `voiceidebridge` 建立到云端同端口的反向隧道。云端 API 使用 `/etc/voiceide-bridge-token` 调用本机桥接服务；电脑离线时返回 503。
- 输入和回复均为文字；语音转文字由手机输入法完成，996 服务不接收录音。

`check_site.py` 检查页面、只读接口和确认门槛，密码从标准输入读取；`check_task.py` 是旧云端任务执行检查，不用于当前手机界面。运行检查时不要向终端输出密码。

这是单用户测试环境。公开给更多用户前，需要用户身份与项目授权、独立计费凭据、执行机器以及取消与审批界面。

## Workspace routing

The shared API now requires X-WorkAnywhere-User, overwritten by Nginx after Basic Auth. Keep the API bound to loopback. /etc/voiceide-workspaces.json maps authenticated names to a workspace; unknown/missing identities fail closed. Each connected workspace needs its own bridge_port and bridge_token_file. An account without a bridge gets a waiting-for-device page and no access to projects, sessions, jobs or events. Legacy cloud runner and download routes are owner-only. Never reuse the owner bridge or token for another account. The current schema supports one bridge per account; multi-device routing is not implemented yet. Password hashes remain in the server htpasswd file, not Git.
