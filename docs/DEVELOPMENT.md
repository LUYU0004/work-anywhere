# Work Anywhere 开发手册

适用对象：在本仓库开发、测试、发布 Work Anywhere（996 主站、Linux/Windows 桥接、个人版与 Connect）的开发者。  
最后更新：2026-12-27。文档中的设备 IP、路径、账号以 217 开发机为准。

> 相关文档各管一块，本手册是入口：
> - 测试与回归：[RELEASE-CHECKS.md](RELEASE-CHECKS.md)
> - 云端发布：[CLOUD-PUBLISH.md](CLOUD-PUBLISH.md)、[deploy/README.md](../deploy/README.md)
> - 桥接热更新/空闲重启：[BRIDGE-HOT-UPDATES.md](BRIDGE-HOT-UPDATES.md)
> - 自动更新与安装包：[AUTOMATIC-UPDATES.md](AUTOMATIC-UPDATES.md)、[PERSONAL-INSTALL.md](PERSONAL-INSTALL.md)
> - 个人版与 Connect：[PERSONAL-INSTALL.md](PERSONAL-INSTALL.md)、[CONNECT.md](CONNECT.md)
> - 三台设备接入：[claude-217.md](claude-217.md)、[claude-218.md](claude-218.md)、[claude-130.md](claude-130.md)
> - 历史变更记录：[DEVELOPMENT-217.md](DEVELOPMENT-217.md)（按日期追加的日志，**不要当成操作手册**）

## 核心开发原则（一页速查）

1. **任务隔离**：一任务一分支一 worktree；主工作区只做协调，不在里面直接开发。同一轮多个小修放同一分支、各自提交。
2. **显式变更**：只 `git add <明确文件>`；禁止 `git add -A` / `git add .` / `git commit -a` / `git reset --hard` / `git clean -fd`。提交前看 `git status --short` 与 `git diff --cached`，确认没有夹带他人改动、密钥、token、客户数据或备份。
3. **验证闭环**：先写会失败的测试，再修实现；开发中跑最小相关检查，交付前跑完整回归。发布/部署是否成功以**实际结果**（哈希、健康检查、真实调用）判定，不只看退出码或 HTTP 200。
4. **生产安全**：生产操作先只读/dry-run、先备份，并准备回滚办法；不可逆操作、生产写和删除操作先确认。敏感内容不进 Git。
5. **完成即清理**：合并后立即清理 worktree、分支、临时目录和测试产物；不长期保留 stash 或脏工作树。

## 1. 代码结构与职责

| 目录 | 内容 | 修改时的注意点 |
| --- | --- | --- |
| `apps/mobile/` | 手机/桌面网页工作台。`index.html` 是单页应用（约 1.7 万行，内联 CSS/JS），另有 `meetings.*`、`org.*`、`vendor/` 静态库 | `index.html` 是 **CRLF/LF 混合**行尾，且经常被多个会话同时修改；见 §6 |
| `services/api/` | 云端 API（入口 `app.py`），包括网页登录/会话（`web_auth.py`、`web_sessions.py`）、账号偏好（`user_preferences.py`）、会议/组织（`meetings.py`、`orgs.py`）、推送、Forward、Sprout 等。由 Nginx 反代到 `127.0.0.1:18996` | 只能经发布通道上线；路由、认证、Cookie 边界见 `docs/WEB-LOGIN.md` |
| `services/bridge/` | 设备桥接。`claude_bridge.py` 是多工具（Claude / Codex / Gemini）入口；`desktop_bridge.py` 是 Windows 桌面桥接；`native_sessions.py`、`codex_native.py`、`gemini_*` 读取/驱动各 CLI；`relays.py` 负责内网设备中转；`bridge_updates.py`、`agent_updates.py`、`release_*` 负责在线升级 | 运行目录是**扁平的** `~/.local/share/workanywhere/`，不是包目录；改动共享模块必须整组同步 |
| `services/personal/` | 个人版服务与路由（`__main__.py`、`personal_web.py`、`workspace_routes.py`） | 安装包构建见 `scripts/build_installer.py` |
| `services/connect/` | 自助接入版（VPS 端）及静态页面、账号、设备绑定 | 依赖版本在 `services/connect/requirements.txt` 严格固定，见 §3 |
| `services/hosted/` | 主站端到端加密扩展（`wa_hosted_v2` 包） | 热更新有独立目录切换规则，见 `docs/HOSTED-E2EE.md` |
| `services/runner/` | 早期云端 runner（`codex_runner.py`），保留历史测试 | 一般不需要改 |
| `deploy/` | Nginx 模板 `996.nginx`、发布器 `publish_server.py`、`voiceide.service`、检查脚本 | Nginx 模板需管理员同步安装，仓库修改不自动生效 |
| `scripts/` | 所有 `test_*.py` / `test_*.cjs`、`check_release.py`、`publish_cloud.py`、`deploy_bridge_patch_when_idle.py`、构建脚本 | 新增测试要能被 `check_release.py` 收录或用统一命名 |
| `docs/`、`artifacts/`、`dist/`、`build/` | 文档、私有产物（已 gitignore）、构建产物 | 不提交密钥、备份、用户数据、截图产物 |

关键入口速查：

- 网页：`apps/mobile/index.html`（动态 bundle 拆分后，大块 CSS/JS 由 API 在 `/assets/bundle-<hash>.css|js` 提供，源码仍内联在 HTML 中）
- 云端路由：`services/api/app.py`（约 2400 行）、`services/api/web_auth.py`、`services/api/web_sessions.py`
- 217/218/130 桥接：`services/bridge/claude_bridge.py`；桌面桥接 `services/bridge/desktop_bridge.py`
- 账号与额度：`services/bridge/account_details.py`、`claude_account.py`
- 网页登录编程工具：`services/bridge/cli_login.py` + `apps/mobile/index.html` 的 `canLogin()`/`beginLogin()`

## 2. 运行拓扑（2026-12-27）

```
浏览器/手机 ──HTTPS──> 996.oridock.com (Nginx)
                              │
                              ├─ /api/* ──> voiceide.service 127.0.0.1:18996（services/api/app.py）
                              │                 │  X-WorkAnywhere-User（由 Nginx 校验 Cookie 后写入）
                              │                 └─ /etc/voiceide-workspaces.json 映射账号 → 设备端口/令牌
                              │
                              ├─ 127.0.0.1:18998（SSH 隧道）──> 217 桥接（jghuang）
                              └─ 127.0.0.1:18999（SSH 隧道）──> 218 桥接（jghuang）

217 桥接 ── relays.py + SSH 转发 ──> 130 桥接（jianguo，cron + flock，无 systemd user）
```

| 机器 | 别名 / 地址 | 登录用户 | 桥接运行方式 | 关键路径 |
| --- | --- | --- | --- | --- |
| 217 | `cil-ami-gpu1` / `100.81.183.30` | `jghuang` | `systemctl --user` 服务 `workanywhere-claude.service`，监听 `127.0.0.1:18998` | 代码 `~/.local/share/workanywhere/`；配置/令牌/状态 `~/.config/workanywhere/`；默认项目 `/home/jghuang/mat_llm` |
| 218 | `cil-ami-gpu2` / `10.96.176.218` | `jghuang` | 同 217，服务 `workanywhere-claude.service` | 同上；217 可免密 SSH 登录 218 |
| 130 | `hpc-boan-gpu1` / `10.96.184.130` | `jianguo` | 无 D-Bus/systemd user；`run-bridge.sh` + cron 守护，`restart-bridge.sh` 重启 | 同上；217 可 SSH 登录 130，在网页里经 217 中转访问 |
| 云端 | `47.250.220.160` / `996.oridock.com` | 发布用受限账号 `workanywhere-publisher`（仅固定协议） | `voiceide.service`（API）、`workanywhere-jonty-tunnel.service`（217）、`workanywhere-jonty-218-tunnel.service`（218） | 线上代码 `/opt/voice-ide`，备份 `/opt/voice-ide-backups/`，Nginx 模板由管理员维护 |

注意：

- 桥接令牌、`/etc/voiceide-*.json`、Cloudflare/SSH 私钥、账号数据不提交仓库，也不在日志/工单里打印。
- 网页登录能力目前只支持 Codex（设备码）和 Gemini/Antigravity（Google 授权码）；Claude Code 只展示状态和官方登录说明，登录必须在目标机器终端执行 `claude`（原因见 `docs/CLI-LOGIN.md`）。
- 设备通过 `relays.json`/`POST /relays` 配置内网设备；130 的记录在 217 上，**每台 Linux 桥接的部署都必须带 `relays.py`**。

## 3. 本地开发环境

在 217 的仓库目录 `/home/jghuang/work-anywhere`：

- Python：`/home/jghuang/anaconda3/bin/python3`（3.13）
- Node：v22
- Playwright（本机已有）：
  ```sh
  export PLAYWRIGHT_MODULE=/tmp/workanywhere-browser-check/node_modules/playwright
  export NODE_PATH=/tmp/workanywhere-browser-check/node_modules
  export CHROME_PATH=/home/jghuang/.cache/ms-playwright/chromium-1234/chrome-linux64/chrome
  ```
- 浏览器测试也可以通过 `PREVIEW_CDP_URL` 连接真实浏览器。
- Connect / 个人版测试的依赖与系统 Python 不同（`services/connect/requirements.txt` 固定 `aiohttp==3.14.5`、`argon2-cffi==25.1.0`、`websockets==15.0.1`）。**不要直接改系统 Python**，用独立虚拟环境并传给 `check_release.py`：
  ```sh
  python3 -m venv .venv-connect
  .venv-connect/bin/python -m pip install -r services/connect/requirements.txt
  python3 scripts/check_release.py --suite all --connect-python .venv-connect/bin/python --output /tmp/wa-release-$(date +%s)
  ```
  （`.venv-connect/` 已在 `.gitignore` 中。）

## 4. 测试与验证

统一入口（详见 `docs/RELEASE-CHECKS.md`）：

```sh
python3 scripts/check_release.py --suite backend     --jobs 4 --output /tmp/wa-backend-$(date +%s)
python3 scripts/check_release.py --suite browser     --jobs 4 --output /tmp/wa-browser-$(date +%s)
python3 scripts/check_release.py --suite integration --jobs 4 --output /tmp/wa-integration-$(date +%s)
python3 scripts/check_release.py --suite all         --jobs 4 --output /tmp/wa-all-$(date +%s)
```

- `backend`：`scripts/`、`services/api/`、`services/runner/` 下可独立运行的 Python 测试。
- `browser`：`scripts/check_release.py` 中 `BROWSERS` 列表的 26 个关键浏览器回归（发送、队列、草稿、同步、分屏、预览、设置等）。完整 JS 测试多于这 26 个，其余脚本按需单独跑。
- `integration`：真实 Nginx 容器登录、验收实验室、Connect 浏览器流程（需要 Docker 与 openssl）。
- `--match 'scripts/test_claude_bridge.py'` 可定向复验；筛选后的通过不能代替全量检查。
- 输出目录必须是新目录；结果在 `results.json` 与各日志中。CI 在 `.github/workflows/release-checks.yml`，PR 与 main 推送时运行同一入口。

常用定向命令：

```sh
python3 -B scripts/test_claude_bridge.py
python3 -B scripts/test_perf_overhaul.py
python3 -B scripts/test_user_preferences.py
node scripts/test_mobile_cli_send_failure.cjs
node scripts/test_mobile_preferences.cjs
node scripts/test_mobile_multiplatform_sync.cjs
```

写测试的约定（踩过的坑）：

- 先写失败测试，再修实现；修复后单独再跑一次相关回归。
- `scripts/test_mobile_preferences.cjs` 等 VM 测试要求：不要给 `<html>` 加/删 class（`document.documentElement.className` 有断言）；VM 环境可能没有 `document.body`，访问前判空；不要无条件调用 `clearTimeout`/使用未定义变量。
- 浏览器测试脚本使用 `type="module"`/普通脚本都可以，但依赖 `PLAYWRIGHT_MODULE`、`NODE_PATH`、`CHROME_PATH` 三个环境变量。
- 涉及 `killpg`/子进程的 Python 测试在 217 上不要被 `MagicMock` 的假 pid 误伤（历史事故：`killpg(MagicMock pid)` 触发 `kill(-1)`）；如写这类测试请用真实子进程或用 `unshare -Ufp --map-root-user --mount-proc` 隔离运行。
- 不向测试环境提供真实模型、SMTP 或生产凭据；测试使用临时 HOME 和模拟 CLI。
- 当前环境的已知“环境型”失败：未装匹配 Connect 依赖时 `test_connect*.py` 会因 `scripts/build_connect.py` 的版本检查失败；`test_preview_routing.py` 的浏览器子测需要设置上面的 Playwright 环境变量。这两类不是产品 bug。

## 5. Git 工作流（多会话并行）

本仓库**同时有多个 Claude/Codex/Gemini 会话在改并自动提交到 main**。规则：

1. **一任务一分支一 worktree**。动手前先 `git fetch origin` 并看 `git status --short --branch`、`git worktree list`。主工作区只做协调，不从主工作区直接开发：
   ```sh
   git worktree add .worktrees/<topic> -b <topic> origin/main
   ```
   同一轮的多个小修放同一分支、各自一个提交；不同任务不要共用一个 worktree。完成后立即清理：
   ```sh
   git worktree remove .worktrees/<topic>
   git branch -d <topic>          # 未合并分支不要删
   ```
   不要留下长期脏工作树。
2. **禁止笼统 git 操作**：只 `git add <文件1> <文件2>`；禁止 `git add -A` / `git add .` / `git commit -a` / `git reset --hard` / `git clean -fd`。提交前检查：
   ```sh
   git status --short
   git diff --cached            # 逐个确认没有夹带别人的改动、密钥、token、客户数据或备份
   ```
3. **同一文件尤其 `apps/mobile/index.html` 不要两个会话同时改**。改动前 `git log -1 -- apps/mobile/index.html` 与 `git status` 确认最新状态；提交前看 diff 是否夹带别人的改动。
4. `index.html` 行尾是 CRLF/LF 混合：用 Edit 工具或二进制读写；不要用 Python 文本模式整文件重写（会全变 LF）。修改后检查：
   ```sh
   file apps/mobile/index.html            # 应仍包含 CRLF, LF line terminators
   git diff --stat -- apps/mobile/index.html   # 改动行数应与实际改动相符
   ```
5. **提交前先跑最小相关测试**，合并前 rebase/merge 到最新 `origin/main` 并跑对应回归；交付前按 §4 跑完整检查（必要时 `check_release.py --suite all`）。有 PR 或 CI 时不得绕过检查；直接推 `origin main` 也只做已完成验证的提交。
6. 提交信息写清动机、用户可见变化与验证结果；需要部署的改动注明部署目标（云端 / 217 / 218 / 130 桥接模块）。沿用仓库现有提交风格。
7. 不提交：密钥、token、备份目录、个人产物、敏感商务/客户资料、`artifacts/`、`dist/`、`.worktrees/` 等（见 `.gitignore`）。发现误提交：未推送就撤出并移到仓库外；已推送立即通知并走凭据轮换/清理流程。
8. 远端只有 `origin`（GitHub `wanli-max/work-anywhere`），主要分支 `main`。历史功能分支不再使用时，确认未合并提交已归档（再删除），不要堆在本地。
9. 任务结束时清理工作树、临时分支、`/tmp` 暂存和测试产物；`git stash list` 应为空（确需暂存时先确认归属并尽快处理）。

## 6. 发布与部署

### 6.1 云端主站（页面、API、runner）

流程见 `docs/CLOUD-PUBLISH.md` 与 `deploy/README.md`。要点：

- 发布脚本要求工作区干净且 **HEAD 等于 `git ls-remote origin refs/heads/main`**；先在干净工作区合并并推送。
- 只读查看线上摘要（不写入）：
  ```sh
  python3 scripts/publish_cloud.py
  ```
  输出每文件 SHA-256，`null` 表示线上不存在该文件。把它与 `git show origin/main:<path>` 的哈希对照，确认差异用途。
- 发布前保存私有备份与 `manifest.json`（含 ZIP 路径和 SHA-256），然后：
  ```sh
  python3 scripts/publish_cloud.py --prepare
  python3 scripts/publish_cloud.py --deploy --from-head --backup-manifest <私有 manifest 路径> --only apps/mobile/index.html
  ```
  一次最多 30 个文件，写入选定的文件；写完后服务端会健康检查，失败自动回滚。
- **发布范围限制**：受限发布通道只接受 `apps/mobile/index.html`、`apps/mobile/vendor/*`、`services/api/*.py`、`services/runner/*.py`、`services/api/requirements*` 等白名单路径。`apps/mobile/meetings.*`、`apps/mobile/org.*` 等新增静态文件不在发布通道内，需要管理员单独发布（见记忆 `publisher-static-assets`）。发布前先确认 `publish_cloud.py` 的 scope 是否包含目标文件。
- 修改 API 会重启 `voiceide.service`，网页需重连，设备上正在跑的任务不受影响。
- **Nginx 模板**：改 `deploy/996.nginx` 不会自动更新线上或发布器保存的模板。必须由管理员同时替换 `/etc/nginx/sites-available/voiceide-996` 与 `/usr/local/share/workanywhere-publisher/996.nginx`，`nginx -t` 后 reload；否则下一次发布会用旧模板覆盖回去。保留线上的 `/connect/`、`/updates/` 等路由。
- 公开的 `/updates/` 只读白名单制品，不挂整个目录。
- **发布后验收以实际结果为准，不只看退出码或 HTTP 200**：
  1. `python3 scripts/publish_cloud.py` 重新读取线上哈希，与 `origin/main` 逐文件一致（`null` 应为空）；
  2. `voiceide.service` 为 active，`/api/health` 返回 `ok`，`https://996.oridock.com/login` 正常；
  3. 实际登录/刷新页面，检查会话读取、发送、移动/桌面布局和本次改动相关的真实路径；
  4. 记录源提交、文件清单、云端备份目录和验证结果。CI/脚本显示成功但线上验收不通过时，按失败处理并先回滚。

### 6.2 设备桥接（217 / 218 / 130）

桥接运行目录是扁平模块目录，**`services/bridge/*.py` 中 `claude_bridge.py` 的依赖闭包必须整体同步**（约 33 个模块，含 `native_sessions.py`、`codex_native.py`、`account_details.py`、`relays.py`、`bridge_updates.py`、`claude_account.py`、`gemini_*`、`queue_*`、`release_*` 等）。不要只拷单个文件。

推荐方式：在目标机器上以运行桥接的同一用户、在桥接服务进程组之外用 `deploy_bridge_patch_when_idle.py`（先在私有目录做语法检查并构造 manifest）：

```sh
python3 scripts/deploy_bridge_patch_when_idle.py /path/to/stage --mode auto --result /path/to/result.json
```

它会在空闲时热更新或重启并备份；失败会回滚代码，但**不会恢复 state.json**。`claude_bridge.py` 启动代码或共享状态格式变化、或手工发布时使用 idle 重启。

部署是否成功以 `result.json` 的 `"result": "deployed"`、回读的模块 SHA-256、重启后的 `/projects`/`/usage` 健康检查和实际会话为准；不要只看命令退出码。失败时保留 `backup-*` 与日志，先确认服务恢复再排查。

手工发布/重启步骤（以 217 为例）：

```sh
# 1. 确认没有正在运行或排队中的网页任务（避免中断任务）
# 2. 备份当前运行文件到私有目录
~/.local/share/workanywhere/backup-... 或 deploy 脚本自动备份
# 3. 同步模块（rsync 排除 __pycache__）
rsync -a --exclude __pycache__ services/bridge/*.py ~/.local/share/workanywhere/
# 4. 语法检查
python3 -m py_compile ~/.local/share/workanywhere/claude_bridge.py
# 5. 空闲时重启用户服务
systemctl --user restart workanywhere-claude.service
# 6. 验证：/projects、/usage、/models 和一条最小会话；检查日志无异常
```

**重要**：网页会话是桥接启动的 `claude -p` 子进程。在网页会话里直接重启桥接会把自己和当前会话一起杀掉；清理/部署请在服务进程组外用 `systemd-run --user` 或 `at now` 执行。服务配置 `KillMode=control-group`，重启会结束桥接启动的所有 AI 进程。

各机器差异：

- **217**：`workanywhere-claude.service`；配置 `~/.config/workanywhere/config.json`；日志用 `journalctl --user -u workanywhere-claude`。作为中继还维护到 130 的 SSH 转发（`relays.py`）。
- **218**：`ssh jghuang@10.96.176.218`；同样 `systemctl --user restart workanywhere-claude.service`；确认 `relays.py` 已同步；重启前确认 `state.json` 无运行/排队任务。
- **130**：`ssh jianguo@10.96.184.130`；没有 systemd user，用 `~/.local/share/workanywhere/restart-bridge.sh`（cron + flock 守护，不会结束 AI 子进程）；日志 `~/.local/share/workanywhere/bridge.log`；Python 3.12（uv 安装）。
- 修改 `services/bridge/relays.py` 时三台都要部署，且 217 的中继转发依赖对 130 的免密 SSH。

回滚：恢复备份的代码文件，确认 `state.json` 仍是当前状态（不要用旧备份覆盖新消息），空闲时重启，再验证。

### 6.3 个人版 / Connect / 客户端

- 个人安装包：`python3 scripts/build_installer.py` 生成 `dist/workanywhere-install.sh`；测试 `python3 scripts/test_personal_install.py -v`（用匹配的 Connect 依赖环境）。
- Connect：用 `services/connect/requirements.txt` 的 venv 构建 `python3 scripts/build_connect.py`，部署/重启规则见 `docs/CONNECT.md`；静态资源可在服务运行中原子替换，服务端 Python 首次需重启。
- Windows 桌面桥接更新与发布见 `docs/WINDOWS-BRIDGE-RELEASE.md`、自动更新见 `docs/AUTOMATIC-UPDATES.md`。

## 7. 运行时运维与排查

```sh
# 217 桥接状态与日志
systemctl --user status workanywhere-claude
journalctl --user -u workanywhere-claude -n 50 --no-pager

# 云端线上摘要（只读）
python3 scripts/publish_cloud.py

# 218 / 130 状态
ssh jghuang@10.96.176.218 'systemctl --user status workanywhere-claude --no-pager | head -8'
ssh jianguo@10.96.184.130 'pgrep -af workanywhere/claude_bridge.py; tail -5 ~/.local/share/workanywhere/bridge.log'

# 桥接 HTTP 快速检查（本机）
curl -fsS -H "Authorization: Bearer $(cat ~/.config/workanywhere/token)" http://127.0.0.1:18998/projects | head -c 300
```

- 桥接令牌、配置、state 在 `~/.config/workanywhere/`，权限 0700/0600；运行目录 `~/.local/share/workanywhere/`。
- 生产操作先只读或 dry-run；写操作先确认归属、先备份，并准备好回滚办法。不要打印或提交令牌、OAuth 凭据、短信/邮件内容。
- 云端发布账号只有固定协议权限，不能任意 SSH/SFTP/端口转发。
- 失败的用户 systemd 单元（`systemctl --user list-units 'workanywhere*'`）如果是历史部署遗留，用 `systemctl --user reset-failed <unit>` 或清理对应的 `.service` 文件；确认没有正在运行的部署任务后再动。

## 8. 代码约定与常见坑

- **`apps/mobile/index.html`**：单页源码、CRLF/LF 混合、体积大；改前先看 diff 是否包含并行会话的改动。新增 CSS/JS 超过 8 KB 的内联 `<style>/<script>` 会被 `_load_index_bundled` 自动抽成 `/assets/bundle-<hash>.{css,js}`，因此不要依赖内联脚本的实际位置或假设 `</script>` 不会出现在字符串里（字面量必须写 `<\/script>`）。脚本 `id` 会被保留，`test_perf_overhaul.py` 有断言。
- **行为开关**：网页的 `sendMode`/`runningSend`/`fastDelivery` 等偏好由服务端 `user_preferences.py` 与 `apps/mobile/index.html` 的 `syncAccountPreferences()` 同步。首次初始化有并发竞态，已加 `workspaceReady` 等待；改偏好默认值要同时跑 `test_user_preferences.py`、`test_mobile_preferences.cjs`、`test_mobile_multiplatform_sync.cjs`。
- **桥接 HTTP**：桥接和云端 API 都已切 HTTP/1.1 + keep-alive 连接池；`app.py` 的 `_bridge_http_exchange` 只对 GET 做复用连接重试（POST 可能已在桥接执行，不能自动重试）。`/events` SSE 响应必须带 `Connection: close` 并关闭连接。
- **进程与测试**：不要在测试里对 `MagicMock` 得到的 pid 调 `killpg`；在 217 上跑可能误杀所有用户进程。
- **账号登录**：网页登录仅支持 codex/gemini，Claude Code 需要本机终端登录；前端 `canLogin()` 与桥接 `CLI_LOGIN` 必须一致。
- **发布前提**：发布窗口只接受干净且等于 `origin/main` 的 HEAD；`meetings/org` 等新静态文件需管理员发布，不在自动发布白名单。

## 9. 整洁与清理规范

定期（建议每月或大功能合并后）做一次：

1. **工作树与分支**：`git worktree list` 中已合并/废弃的工作树及时 `git worktree remove`；本地分支只保留正在进行的；`git stash list` 通常为空（临时备份不要长期堆叠）。
2. **主工作区**：保持干净；不要把其他工作树的文件手工拷进主目录后不提交（会与新增的 origin/main 文件重名/冲突）。
3. **桥接运行目录**：保留最近 10 个 `backup-*` 即可（2026-12-27 清理前 217 有 82 个、218 62 个、130 32 个目录，合计约 440 MB；更早的已打包到各机器 `~/.local/state/workanywhere/backup-archive-20261227-*.tar.gz`）；删除残留的 `claude_bridge.next.py`、`claude_bridge.parallel.py` 等旧补丁文件（确认没有对应服务单元引用）。
4. **systemd**：`systemctl --user reset-failed` 清理失败的历史部署单元，删除对应的临时 `.service` 文件（2026-12-27 已清理 217 的 6 个失败单元）。
5. **云端对账**：发布前用 `publish_cloud.py` 对照线上哈希与 `origin/main`，不要盲目 `--prepare` 覆盖未知差异；把线上漂移记录到发布记录里。
6. **测试产物**：`/tmp/wa-*` 可定期清理，仓库内 `artifacts/`、`dist/`、`build/` 不提交。

## 10. 2026-12-27 巡检快照（易变）

- 本地（2026-12-27 整理后）：`main` 与 `origin/main` 同步（`94bdc08`）；主工作区干净；`.worktrees/` 已清理（旧分支 `fix-cloud`、`fix-tests`、`new-task-while-sending`、`org-meetings` 已打包到 `~/.local/state/workanywhere/git-archive-20261227/` 后删除）；stash 已清空。
- GitHub：只有 `main` 分支。
- 云端线上（2026-12-27 覆盖后）：42 个受管文件全部等于 `origin/main`，发布基线已用 `publish_cloud.py --prepare` 重新接受。此前 `/opt/voice-ide` 是旧 `voice-ide` 独立仓库（`f132358`）加手工同步，live-only 的 `team_work.py`、`team_plan_distribution.py`、`team-work.html` 与 `/opt/wa-preview` 缩略图逻辑已备份后移除；覆盖前完整备份在云端 `/opt/voice-ide-backups/overwrite-20261227/pre-overwrite-product.tar.gz`，live 快照在 `~/.config/workanywhere/cloud-backups/live-snapshot-20261227.tar.gz`。若以后仍需线上独有的 team-work/缩略图功能，需从备份或旧记录中移植回 main，不要直接只改线上。
- 130 桥接：已部署到 `94bdc08`（`claude_bridge.py`、`claude_account.py` 等）。
- 217 桥接：已安排 `94bdc08` 空闲部署（等运行/排队任务清空后自动备份、重启；当前会话结束前不会重启）。218 桥接同样安排了 `94bdc08` 空闲部署（被现有运行任务阻塞）。部署结果看 `~/.local/state/workanywhere/deploy-main-94bdc08-217.log` 和 218 的 `~/.cache/wa-stage-main-94bdc08-218/deploy.log`。
