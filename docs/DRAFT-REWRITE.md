# 整理表达

已有会话的“整理表达”在输入框的按钮栏里：输入框有文字时出现“整理”按钮（窄屏只显示图标，无障碍名称为“整理表达”）。仅点击时上传当前草稿，删除口头语和重复，保留具体要求、否定、限制和不确定性。结果替换输入框内容，按钮随即变为“撤销”，直到再次编辑；不自动发送、不读取历史、不执行命令。整理过程中输入、清空、发送、切换或离开会话会取消整理，迟到结果不会覆盖新草稿；失败时保留原文，并在输入框上方简短提示。

2026-12-07 起（Jonty 的决定）CLI 工作区在已有会话中按 Enter 或发送按钮直接发送，不再弹出确认框；运行中空输入框为“■ 停止”、有文字为“排队发送”。桌面 Codex 工作区（非 multi）的回复和新任务仍经过发送确认弹窗，弹窗内保留“整理表达”与撤销。

接口：`POST /api/draft/rewrite`，JSON `{ "text": "草稿" }`。沿用工作区登录认证和 Origin 检查，输入最多 12000 字，每用户每分钟 10 次，全局最多 2 个并发。模型返回截断、空内容或错误时保留原文。

## 发布配置

此分支基于 `admin-web-login` 的线上同步版本。用户随后明确授权直接更新线上版本，已于 2026-12-07 发布并验证线上页面和真实整理 API。初次发布备份 `/opt/voice-ide-backups/draft-rewrite-20261207T105656`，弹窗调整备份 `/opt/voice-ide-backups/rewrite-dialog-20261207T105911`。配置与密钥仅保存在服务器，属主为服务账号、权限 600。

服务账号可读的 `/etc/voiceide-rewrite.json`（或环境变量 `VOICEIDE_REWRITE_CONFIG` 指定路径）：

```json
{
  "endpoint": "https://api.hop-base.com/v1/chat/completions",
  "model": "gpt-4.1-mini",
  "key_file": "/etc/voiceide-rewrite.key"
}
```

密钥文件只包含 API key，由服务器管理员配置；两个文件都设为服务账号属主、权限 600，不提交 Git。部署 `services/api/rewrite.py`、`services/api/app.py`、`apps/mobile/index.html` 后重启 API 服务。模型可通过配置替换为兼容 Chat Completions 的其他模型，无须修改前端。

2026-12-07 使用现有 HopBase 凭据和虚构草稿验证 GPT-4.1-mini 可调用；正式提示词输出“帮我加一个整理按钮，点击后整理输入框内容，但不自动发送，也不修改数据库。”。测试不保证任意草稿的语义完全保真，发送前仍可编辑和撤销。

## 验证

```sh
python3 -m unittest discover -s services/api -p 'test_*.py'
node scripts/test_mobile_rewrite.cjs
```

浏览器脚本使用 Playwright，可通过 `PLAYWRIGHT_MODULE` 和 `CHROME_PATH` 指定已安装的模块与 Chrome。测试覆盖输入框“整理”按钮的成功、撤销、服务失败、整理时编辑/清空/发送/切换会话、只整理不发送和 320/390 像素手机布局，以及桌面 Codex 工作区确认弹窗（回复和新任务）中的整理表达、撤销、失败、取消和确认发送。CLI 直接发送由 `test_mobile_cli_send.cjs` 等页面测试覆盖。

Windows 上现有会话存储测试还依赖 POSIX 600 权限和 SQLite 文件释放行为，应在 Linux 上运行完整 API 测试。

本地完整 API 测试共 20 项，其中会话存储的 POSIX 权限检查及 Windows SQLite 清理失败；整理 API 的 3 项专项测试全部通过。上传全源码到服务器跑 Linux 测试被自动审批拒绝，未进行该项检查；线上功能接口已单独实际验证。
