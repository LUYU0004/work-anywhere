# 218 Claude、Codex、Gemini 接入

- 设备：`cil-ami-gpu2`，局域网地址 `10.96.176.218`，Linux 用户 `jghuang`。217 可用密钥免密 SSH 登录。
- 状态：桥接已安装，在 218 本机验证通过，还没有连到云端。网页上暂时看不到 218。

## 运行方式

218 上的用户服务 `workanywhere-claude.service` 运行 `~/.local/share/workanywhere/claude_bridge.py`，只监听 `127.0.0.1:18998`。桥接文件 `claude_bridge.py`、`native_sessions.py`、`claude_account.py` 取自提交 `d32012a`，与 217 当前运行的版本一致。配置、令牌和会话记录在 `~/.config/workanywhere/`，目录权限 0700。令牌是新生成的，与 217 的不同。该用户已启用 systemd linger。

和 217 的差别：

- **Python**：使用 uv 安装的 3.13，路径 `~/.local/share/uv/python/cpython-3.13-linux-x86_64-gnu/bin/python3.13`，Python 补丁版本升级后路径不变。系统自带 Python 3.8 没有 `Path.is_relative_to`，不能运行桥接。
- **Claude**：`~/.npm-global/bin/claude`（2.1.337），用 `npm install -g --prefix ~/.npm-global` 安装，没有改 npm 全局设置。沿用 218 上已有的 Claude 登录。218 登录的组织与 217 不同，两台机器的额度会分开显示。
- **Codex**：与 217 一样，自动使用 VS Code 扩展附带的 CLI。
- **Gemini**：`~/.gemini/bin/agy`，但 218 上的 CLI 还没有登录，`agy usage` 返回 “Please sign in”。在 218 的终端运行一次 `~/.gemini/bin/agy` 完成登录，然后重启桥接。登录前，Gemini 额度显示为过期，在 Gemini 中发消息很可能失败。
- **默认项目**：主目录 `/home/jghuang`。218 上最近的 Claude 会话就在这里，其他项目从已有会话中自动导入。如需更换，修改配置中的 `project_root` 后重启服务。

## 已验证（2026-12-05）

- 不带令牌的请求返回 403。
- `/projects`：设备名为 `218`，三个工具均可用。导入了已有会话：Claude 11 个、Codex 2 个、Gemini 6 个。
- `/models`：Claude 14 个、Codex 9 个、Gemini 15 个模型。
- `/usage`：Claude 与 Codex 额度正常，Gemini 因 CLI 未登录标为过期。
- 通过桥接新建了 Claude 会话和 Codex 会话，各发送一条“只回复 ok”，两轮都完成并回复 `ok`。这两条测试会话保留在 218 主目录项目中。

## 待办

1. 在 218 登录 `agy`（见上文 Gemini）。
2. 云端隧道：把云端 `127.0.0.1:18999` 转发到 218 的 `127.0.0.1:18998`。这一步需要管理员操作，有两种做法：
   - 218 登录 Tailscale 后由云端直连，与 217 的做法相同。218 已安装 Tailscale 但未登录，`tailscale up` 需要 sudo。
   - 经 217 跳转：`ssh -J jghuang@100.81.183.30 jghuang@10.96.176.218`。不需要在 218 登录 Tailscale，但 217 关机时 218 也会断开。

   两种做法都需要：把云端隧道私钥对应的公钥加入 218 的 `~/.ssh/authorized_keys`；把 218 的令牌 `~/.config/workanywhere/token` 通过安全途径复制到云端的一个 root 专属文件中。令牌不得提交到仓库。
3. 多机器路由：在 `/etc/voiceide-workspaces.json` 中把 `jontyhuang` 改为机器列表，`services/api/app.py` 按网页所选机器转发请求，网页加上 217/218 切换。另写设计文档。

## 维护

- 查看状态：`ssh jghuang@10.96.176.218 systemctl --user status workanywhere-claude`
- 查看日志：`ssh jghuang@10.96.176.218 journalctl --user -u workanywhere-claude -n 50`
- 更新桥接：把上述三个文件复制到 218 的 `~/.local/share/workanywhere/`，在没有运行或排队的任务时重启服务。服务为 `KillMode=control-group`，重启会结束桥接启动的全部 AI 进程。
