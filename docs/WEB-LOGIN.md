# iPhone 网页保持登录

Safari 和“添加到主屏幕”的网页入口使用同一套网页登录。首次输入现有账号和密码，默认勾选“在这台设备上保持登录 30 天”。设置中可退出登录。取消勾选时使用浏览器会话 Cookie，服务端最长 8 小时；浏览器的恢复会话功能可能保留这种 Cookie，因此公用设备用完应主动退出。

两个入口可能有独立的 Cookie 存储，需要各登录一次。清除网站数据、无痕浏览及系统清理可能使登录提前失效，不能保证任何设备始终保留满 30 天。Safari 17.2 起添加到主屏幕时可以复制已有 Cookie，但以后两边不会持续共享登录数据：[WebKit 官方说明](https://webkit.org/blog/14787/webkit-features-in-safari-17-2/)。

## 当前发布状态（2026-12-05）

登录实现提交 `70fc7a1`、主屏幕登录页快捷入口补充提交 `8f7433d` 已发布到云端，发布门禁的 API 健康检查通过。**Nginx 仍是旧配置，保持登录尚未启用**：公网匿名访问 `/` 和 `/login` 均仍为 401。下一步只需管理员按下面步骤应用两份 Nginx 配置。

- 本次改动之前的云端备份：`/opt/voice-ide-backups/jonty-20261205T182104-d58de8`。
- 快捷入口补充发布前的备份：`/opt/voice-ide-backups/jonty-20261205T182230-71a251`。
- 已通过 8 项会话/API 单元测试、真实 Nginx 容器路由测试、Chromium/WebKit 浏览器测试和现有配色设置回归。主屏幕图标如果保存了 `/login`，有效 Cookie 也会自动回到工作区。未绑定电脑的账号也可以退出。
- 217 CLI 桥接进程未重启。主工作区原有的设置按钮位置调整仍保留为未提交改动，未混入本次 `--from-head` 发布；原手机页面工作副本另保存在 `/tmp/workanywhere-before-remember-login-20261205.html`。

## 设计与权限

- 现有 Nginx `/etc/nginx/voiceide.htpasswd` 继续验证密码；API 不读取密码文件。登录页面只在一次 HTTPS 登录请求中发送 Basic Authorization，不存储密码。
- 服务端签发 256 位随机 Cookie，使用 `Secure; HttpOnly; SameSite=Lax; Path=/` 和 `__Host-` 前缀。SQLite `/var/lib/voiceide/auth-sessions.sqlite3`（0600）只保存令牌 SHA-256、账号和过期时间，API 重启不丢失会话。
- 30 天为固定有效期，不因访问自动续期。退出撤销当前入口的会话，其他设备继续使用各自会话；重新登录会替换当前凭证。移除工作区账号会立即使后续请求失效。
- `auth_request` 校验 Cookie 后由 Nginx 覆盖账号头，继续沿用每用户桥接端口及 owner-only API 限制。内部验证端点不能从公网访问。SSE 保留关闭缓冲和长超时设置。
- 已使用网页登录的浏览器获得一个不含身份信息的模式 Cookie；它防止旧 Basic 缓存绕过退出。该 Cookie 自身不授予访问权限。尚未使用网页登录、主动发送 Basic Authorization 的客户端保持兼容。依赖首次 401 弹窗挑战的原生壳现在会先看到网页登录页；本次不修改原生 iOS App。
- 登录和退出校验同源 Origin，登录入口限制请求频率。客户端只有收到新版 Nginx 的 `X-WorkAnywhere-Login-Page` 标志才在 401 时跳转，方便先发布 API/页面、再切换 Nginx。
- 修改 htpasswd 密码不会自动注销既有 Cookie。必要时管理员可通过 Python `sqlite3` 执行带参数的 `DELETE FROM sessions WHERE username = ?`，撤销该账号全部浏览器会话。不要输出数据库令牌摘要或复制数据库到公共目录。

## 上线步骤

现有发布账号只能发布页面和 API，无法更新 root 管理的 Nginx 模板，具体边界见 [CLOUD-PUBLISH.md](CLOUD-PUBLISH.md)。上线分两步：

1. 在 217 完成测试并提交后，执行 `python3 scripts/publish_cloud.py --deploy --from-head`。这会先部署页面和 API；旧的 Basic 登录仍然有效，此时保持登录功能尚未启用。API 服务会重启，手机连接会重连，电脑上的任务和 CLI 桥接不重启。
2. **云端管理员**把本次已审阅的 `deploy/996.nginx` 和 `deploy/install_web_login_nginx.sh` 放到云端同一目录，然后执行：

   ```sh
   sudo bash ./install_web_login_nginx.sh ./996.nginx
   ```

   脚本同时更新 `/etc/nginx/sites-available/voiceide-996` 和 `/usr/local/share/workanywhere-publisher/996.nginx`。后者必须一起更新，否则以后的普通发布会把旧模板装回去。脚本先备份、检查已部署 API，再执行 `nginx -t`、reload 和三个 HTTPS 状态检查；失败自动恢复配置。它不修改发布白名单，也不重启电脑桥接。

3. 手机用普通 Safari 打开 `https://996.oridock.com`，确认看到网页表单。登录、关闭重开、退出后重新打开；主屏幕图标入口单独重复验证。不要把测试账号密码写进工单或命令日志。

脚本会打印 `/opt/voice-ide-backups/web-login-*` 配置备份目录。回滚时管理员将其中的 `active.nginx` 和 `publisher.nginx` 分别恢复到上述两个位置，执行 `nginx -t && systemctl reload nginx`。新版 API/页面可以保留在旧 Nginx 下，新的登录会话不会被旧 Nginx 接受。

## 验证

```sh
python3 -m unittest discover -s services/api -p 'test_web_*.py' -v
python3 scripts/test_web_login.py
```

第二项需要 Docker 的 `nginx:stable-alpine` 和 openssl，仅创建本地临时服务与合成账号，并在退出时删除容器与测试凭证。覆盖账号隔离、伪造头拒绝、Unicode 账号、退出失效、旧 Basic 兼容及不能由旧缓存绕过退出。

设置 `PLAYWRIGHT_MODULE` 为已安装的 Playwright 模块路径后，同一命令还会运行浏览器测试；可用 `LOGIN_TEST_BROWSER=webkit` 切换引擎。覆盖 320/390px 页面、错误密码、关闭整个浏览器后恢复、退出清缓存、撤销凭证重放、非持久登录及到期跳转。`CHROME_PATH` 可指定 Chromium 可执行文件。

本地 Chromium、WebKit 检查不能替代真实 iPhone/主屏幕入口验收；当前测试环境的 Ubuntu 20.04 WebKit 是 Playwright 提供的冻结版本。
