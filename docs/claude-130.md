# 130 Claude、Codex、Gemini 接入

- 设备：`hpc-boan-gpu1`，局域网地址 `10.96.184.130`，Linux 用户 `jianguo`（在 sudo 组，密码不在这里）。217 可用密钥免密 SSH 登录。Ubuntu 22.04，4×H100 NVL，多人共用（约 45 个登录），根分区已用 98%。
- 状态（2026-12-07）：桥接已安装并在本机验证通过；217 上的转发已建好，云端连接方式定为经 217 中转。等管理员做下面「方式二」的三步，网页上才会出现 130。

## 运行方式

和 217/218 不同，这台机器没有 D-Bus（`/run/dbus` 不存在），`systemctl --user`、`loginctl` 都连不上，也就不能用用户级 systemd 服务。修复要 root，而且是多人共用的机器，所以没动系统，改用 cron 守护：

- `~/.local/share/workanywhere/run-bridge.sh`：用 `flock` 保证只有一份，循环运行桥接，退出 3 秒后重启；日志 `bridge.log`（超过 10MB 轮转一次）。
- crontab：`@reboot` 和每 5 分钟各调用一次，已有的 resmon 任务保留不变。
- 重启桥接：`~/.local/share/workanywhere/restart-bridge.sh`（结束桥接进程，3 秒内自动重启）。只在没有运行或排队的网页任务时执行。和 systemd 的 `KillMode=control-group` 不同，它不会结束桥接启动的 AI 进程。
- Python：uv 安装的 3.12，`~/.local/share/uv/python/cpython-3.12-linux-x86_64-gnu/bin/python3.12`。
- 桥接文件取自 main `05e3361`（与 217 当前一致），只监听 `127.0.0.1:18998`。配置、令牌、会话记录在 `~/.config/workanywhere/`（0700）；令牌是新生成的。
- Claude：`~/.local/bin/claude`（2.1.302，原生安装，机器上没有 node）。Codex：VS Code 扩展附带的 CLI。Gemini：`~/.gemini/bin/agy`，**未登录**，需要在 130 的终端里运行一次 `~/.gemini/bin/agy` 登录，然后重启桥接。
- 默认项目：主目录 `/home/jianguo`，设备名 `130`。

## 已验证（2026-12-07）

- 不带令牌返回 403。`/projects`：设备 `130`，Claude、Codex 可用，Gemini 未登录；导入 19 个项目，Claude 36、Codex 23、Gemini 4 个会话。
- `/models`：Claude 14、Codex 9、Gemini 15。`/usage`：Claude 5 小时 51%、周 88%；Codex 周 26%；Gemini 提示未登录。
- 在主目录项目里用 Claude、Codex 各新建一个会话发送「只回复 ok」，都完成并回复 `ok`（两条测试会话保留）。

## 云端如何连到 130

130 在实验室自己的 Tailscale 网络里，不在 Jonty 的网络中。采用方式二：经 217 中转。

217 上已经准备好的中转：

- 217 上的用户服务 `workanywhere-130-relay.service`（已启用）：`ssh -N -L 127.0.0.1:19000:127.0.0.1:18998 jianguo@10.96.184.130`，断开 5 秒后重连。217 上 `curl 127.0.0.1:19000/projects` 返回 403，说明已通。
- 云端已有到 217（Tailscale `100.81.183.30`）的隧道，用的是密钥 `workanywhere-jonty-6h100`。

### 方式一：Tailscale 直连（未采用；2026-12-07 实验室发来过 130 的共享邀请，Jonty 决定不用）

- 130 的 Tailscale 地址 `100.111.175.89`，属于实验室网络（`zhangwent963@gmail.com`，标签 `tag:gpu`）。云端在管理员的网络里，所以邀请要由管理员账号 `lipengwan267@gmail.com` 在浏览器里接受（邀请链接只发给他，不写进仓库）。打开时应显示「共享了 hpc-boan-gpu1」；如果是「加入某个 tailnet」，不要用云端账号接受，请实验室改发设备共享。
- 云端隧道密钥 `workanywhere-jonty-6h100` 已在 130 的 `~/.ssh/authorized_keys` 里（指纹 `SHA256:Frq3ViyMg48228lqPTTZWP6sicwK3ubm+V/YtwclNIQ`），sshd 监听所有地址。

接受后管理员在云端按顺序做：

1. `tailscale ping 100.111.175.89` 能通。
2. 隧道服务（如 `workanywhere-jonty-130-tunnel`）：`ssh -N -L 127.0.0.1:19000:127.0.0.1:18998 jianguo@100.111.175.89`，用和 218 相同的密钥和参数。
3. 令牌：`ssh jianguo@100.111.175.89 cat .config/workanywhere/token` 写入 `/etc/voiceide-jonty-130-token`，属主和权限与 `/etc/voiceide-jonty-token` 相同。
4. `/etc/voiceide-workspaces.json` 的 `jontyhuang.machines` 加：`{"id": "130", "label": "130", "bridge_port": 19000, "bridge_token_file": "/etc/voiceide-jonty-130-token"}`。

判断隧道是否建立：在 130 上 `ss -tn state established "( sport = :22 )"` 看有没有来自 `100.99.240.24` 的连接。直连通了以后，217 上的中转可以停掉（`systemctl --user disable --now workanywhere-130-relay`）。

### 方式二：经 217 中转（采用，Jonty 2026-12-07 决定）

管理员要做（按顺序）：

1. 云端新建隧道服务（例如 `workanywhere-jonty-130-tunnel`），和 217 的隧道一样连 `jghuang@100.81.183.30`，转发 `-L 127.0.0.1:19000:127.0.0.1:19000`（云端端口若被占用可换，第 3 步保持一致）。
2. 令牌：在云端执行 `ssh jghuang@100.81.183.30 'ssh jianguo@10.96.184.130 cat .config/workanywhere/token'`，写入 `/etc/voiceide-jonty-130-token`，属主和权限与 `/etc/voiceide-jonty-token` 相同。令牌不得提交到仓库。
3. 在 `/etc/voiceide-workspaces.json` 的 `jontyhuang.machines` 里加一项：`{"id": "130", "label": "130", "bridge_port": 19000, "bridge_token_file": "/etc/voiceide-jonty-130-token"}`。

## 维护

- 状态：`ssh jianguo@10.96.184.130 'pgrep -af workanywhere/claude_bridge.py; tail -5 ~/.local/share/workanywhere/bridge.log'`
- 更新桥接：把三个文件复制到 130 的 `~/.local/share/workanywhere/`（先在私有目录 `mktemp -d ~/.cache/wa-deploy-XXXX` 里检查语法），确认 `state.json` 没有运行或排队的任务，备份后执行 `restart-bridge.sh`。
- 中转：`systemctl --user status workanywhere-130-relay`（在 217 上）。
