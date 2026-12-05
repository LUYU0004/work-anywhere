# 从 217 发布 Work Anywhere

Jonty 已获得 Work Anywhere 专用云端发布权限。进入 `/home/jghuang/work-anywhere`，检查改动并完成测试后执行：

```sh
/home/jghuang/anaconda3/bin/python3 scripts/publish_cloud.py --deploy
```

只发布已提交的 HEAD：

```sh
/home/jghuang/anaconda3/bin/python3 scripts/publish_cloud.py --deploy --from-head
```

命令会发布手机页面、静态依赖及 API/runner Python 文件；不会同步 `.git`、密钥、用户数据或其他项目。API 变更会重启 `voiceide.service`，手机连接会自动重连，217 本机桥接任务不会被重启。

## 权限范围

- 云端账号：`workanywhere-publisher`，只能使用固定发布协议，不能运行任意 SSH 命令、SFTP、端口转发或管理员命令。
- 可发布位置：`/opt/voice-ide/apps/mobile/index.html`、`apps/mobile/vendor/` 下的 JS/CSS，以及 `services/api/`、`services/runner/` 下的 Python 文件。
- Nginx 只能应用管理员安装的 Work Anywhere 模板，包含实时事件专用路由；仓库中的任意 Nginx 修改不会获得 root 执行权限。
- 云端运行账号通过 systemd 限制为系统只读、主目录不可见，仅允许写入 Work Anywhere 的 `/var/lib/voiceide` 和隔离临时目录。发布账号不能修改其他项目。
- 专用私钥保存在 217 的 `~/.ssh/workanywhere_publish`，不要提交到仓库。它不是云端管理员私钥。

## 版本冲突及回滚

发布使用上次成功发布时保存的云端文件哈希。如果其他开发者已经更新线上文件，发布会拒绝覆盖。先读取最新代码并合并，再执行以下命令接受当前线上基线，然后重新发布：

```sh
python3 scripts/publish_cloud.py --prepare
python3 scripts/publish_cloud.py --deploy
```

不要用 `--prepare` 跳过代码合并。无参数执行脚本仅查看在线版本，不修改基线。

每次发布自动备份到 `/opt/voice-ide-backups/jonty-*`，Python 语法、Nginx 配置或服务健康检查失败时自动恢复文件。自定义回滚和扩大可发布路径仍由管理员处理。

`deploy/publish_server.py` 是管理员安装到 `/usr/local/sbin/workanywhere-publish` 的发布服务端源码；修改仓库里的这个文件不会更新服务端或扩大权限。
