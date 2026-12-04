# Runner

已有最小执行适配器 `codex_runner.py`：从服务端项目白名单读取 Git 仓库，按已确认的任务创建独立分支与 worktree，通过 stdin 向 `codex exec --json` 提交任务，把事件写到 `artifacts/<task-id>/events.jsonl`，状态写到同目录的 `status.json`。默认 30 分钟超时，终端中断可取消。任务不会自动合并或部署。Git worktree 隔离的是改动分支；正式服务还需要容器隔离执行权限和资源。

运行前，需要为本项目的运行账号单独安装 Codex CLI 并配置 OpenAI 凭据。不能复用叨咪的凭据或把手机端密钥传给 CLI。`registry.json` 应由服务端管理员维护，格式如 `{"demo": "/absolute/path/to/repo"}`；不要让手机端直接传任意文件路径。

当前云端已为 `voiceide` 账号安装官方 Codex CLI 0.173.0，路径 `/var/lib/voiceide/bin/codex`，其独立 `CODEX_HOME` 是 `/var/lib/voiceide/.codex`。已用项目所有者的 ChatGPT 账号完成设备登录。该云主机的普通进程不能创建 Codex 所需的用户命名空间，因此任务必须通过 `--container-image` 在 rootless Podman 容器内运行；不能把内建沙箱关闭后直接运行在宿主机。云端已验证容器内能读取项目 README。

本地手工试跑：

```bash
python3 services/runner/codex_runner.py \
  --registry /path/to/registry.json --project demo \
  --task-file /path/to/confirmed-task.txt \
  --runtime /path/to/voice-ide-runtime --confirmed
```

云端运行时还需设置 `HOME=/var/lib/voiceide`、`CODEX_HOME=/var/lib/voiceide/.codex`，并传入 `--codex-binary /var/lib/voiceide/bin/codex --container-image docker.io/library/ubuntu:24.04 --container-runtime-dir /var/lib/voiceide/run`。容器限制为 700 MB 内存、1 CPU 和 128 个进程；只有该项目仓库和任务 worktree 被挂载。当前宿主机只有约 2 GB 内存，此配置适合单任务验证，正式服务应使用独立执行机器。

当前缺口：移动端和 API 尚未接入；取消是本地进程中断，还没有服务端取消接口；逐步审批和持续会话应改用 Codex app-server。执行环境还需要容器级隔离和资源限额，才适合服务更多用户。
