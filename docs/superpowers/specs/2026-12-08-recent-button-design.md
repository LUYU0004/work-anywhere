# 会话右上角的「最近」— 设计

日期：2026-12-08　范围：仅 `apps/mobile/index.html` 及其浏览器测试。

Jonty 要在会话里方便地跳到别的会话，并要求两种界面（他的 CLI 工作区、管理员的桌面页）都有。

- 标题栏右上角原有的「运行中 N」按钮（桌面页才有，CLI 工作区隐藏）改为「最近」：时钟图标 +「最近」，有任务在跑时加「· 运行 N」，有新消息的会话数仍是右上角角标。两种界面都显示。
- 点开仍是「近期会话」弹窗：有新消息的、待回答的、运行中的在前，然后是最近 10 条（原来 5 条），当前会话高亮；点一条就跳过去并关闭弹窗。只列当前机器的会话。
- 测试：新增 `test_mobile_recent_button.cjs`；`test_activity_popup.cjs`、`test_mobile_cli_list.cjs`、`test_mobile_cli_admin_features.cjs` 按新文字和条数更新；`test_desktop_matches_admin.cjs` 与管理员 1c726df 逐画面比对时，把这个按钮和弹窗条数列为有意的差别，其余照旧比对。
