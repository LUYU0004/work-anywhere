# 手机通知 — 设计

日期：2026-12-08　范围：`services/api/push.py`（新）、`services/api/app.py`、`apps/mobile/index.html` 及测试。

AI 等你批准、任务跑完时，手机收到通知，点一下打开那条会话。

- **标准 Web Push**：安卓 Chrome 直接可用；iPhone（iOS 16.4+）要先在 Safari「添加到主屏幕」，从主屏幕打开再开启（苹果只给主屏幕网页应用推送）。`/manifest.webmanifest`（standalone）由云端提供，页面以 `crossorigin="use-credentials"` 引用。
- **云端**：每个登录的订阅存在 `preferences/push/`（0600），VAPID 密钥同目录。后台线程每 20 秒读一次有订阅的登录的各台机器（含内网设备）的 `/projects`：会话的 `approvals_pending` 增加 →「需要你批准」；运行中/排队变为空闲 →「任务已结束」。首次读取只作基线；机器没回应时不比较。
- **推送不带内容**：只用 VAPID（P-256 ECDSA，纯 Python，测试里用 cryptography 验签）发空推送；Service Worker（`/sw.js`）收到后从 `/api/push/notices?endpoint=…` 取这台设备的通知文字（取一次即清）。页面在屏幕上时不弹。点通知：已开的页面收到消息打开会话，否则打开 `/?thread=…&machine=…`。
- **页面**：设置里「手机通知」开关（CLI 工作区；管理员的桌面页不显示）。iPhone 未加到主屏幕时提示怎么做；通知被禁止时提示去系统设置。已订阅的设备每次打开页面会把订阅再交给云端一次。

测试：`test_push.py`（签名、存储、通知判定、失效订阅）、`test_api_machines.py`（路由）、`test_mobile_push.cjs`（开关、iPhone 提示、从通知打开）。
