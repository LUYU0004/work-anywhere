# 「24 小时内」代替 jev 的「待继续」— 设计

日期：2026-12-07　范围：`apps/mobile/index.html`、`services/api/app.py` 及测试。

## 背景

「待继续」用 hop-base 的 jev 判断会话是否还需要用户（`2026-12-07-followup-judge-design.md`），只做了一半上线。Jonty 改主意：不接 jev，最近 24 小时内有活动的会话默认放在顶部就好。

## 设计

- 标准：会话最后活动时间（`updated_at`，用户消息或 AI 回复写入）在 24 小时内。只改网页，桥接不变。和「用户最后发消息」只在 AI 连续运行很久时有差别，那种会话会先出现在「已结束 · 未读」。
- 列表顶部：运行中 → 已结束 · 未读 → **24 小时内 · N** → 各项目。按时间新到旧，每行带项目名；不在项目里重复（与其他顶部分组一致），项目里只剩更早的会话，全部在上方时这个项目暂不显示。超过 24 小时，下次刷新列表时回到项目。
- 只在 CLI 工作区（`cliMode()`）；桌面工作区（管理员）不变。
- 列表指纹带上每个会话是否在 24 小时内，时间越过边界或终端里有新活动时会重画。
- 去掉 jev：页面的待继续分组、标签、「完成」；`app.py` 的判定钩子和 `/followup` 接口；`followup.py` 及其测试。217 上测试用的 key 文件删除。云端 `/etc/voiceide-judge.json` 请管理员删除。

## 测试

新增 `scripts/test_mobile_recent.cjs`（删除 `test_mobile_followup.cjs`）；`test_desktop_matches_admin.cjs` 改为检查桌面端没有「24 小时内」；`test_mobile_project_archive.cjs` 的会话改为一天以前，避免被移到顶部。

## 上线

只发布网页：`publish_cloud.py --deploy --from-head --only apps/mobile/index.html`。线上 `app.py` 是管理员的版本，这次不发布后端。
