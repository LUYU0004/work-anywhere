# 会话「待继续」判定（jev）设计

2026-12-07，Jonty 提出并确认：做成整个 Work Anywhere 平台的功能，在云端做，不放在各台机器的 bridge 里。

## 目标

会话这一轮结束后，用 hop-base 的 jev 模型判断它是否还需要用户接着处理。需要的会话即使看过了也留在列表顶部的「待继续」分组，不收回项目里；已完成的照旧。

## 判定（云端，`services/api/followup.py`）

- 接口：`POST {base_url}/v1/systemone`，`Authorization: Bearer <key>`，模型 `jev-1.14.0`。请求体只能有 `model`、`state`、`questions`（`assets` 不用）：
  ```json
  {"model": "jev-1.14.0",
   "state": {"last_user_message": "…", "assistant_final_reply": "…"},
   "questions": {"kind": {"type": "choice", "instructions": "这一轮助手回复结束时处于哪种状态？",
                          "criteria": {"question": "在问用户问题，或请用户在几个方案里选择",
                                       "confirm": "等用户确认后才执行某个操作（部署、删除、发布等）",
                                       "blocked": "报告失败、出错或卡住，需要用户处理",
                                       "unfinished": "说明还有没做完的工作需要用户决定或提供信息",
                                       "done": "任务已完成并汇报结果，最多附带可选建议"}}}}
  ```
  回答在 `answers.kind.choice`（还有 `probabilities`）。实测约 1.5 秒，约 0.0002 元一次。
- 配置：`VOICEIDE_JUDGE_CONFIG`（默认 `/etc/voiceide-judge.json`），内容 `{"base_url": …, "api_key": …, "model": "jev-1.14.0"}`，只有服务账号能读。文件不存在就整个功能关闭，页面和现在一样。key 绝不进仓库。
- 判定什么：一轮结束（列表里 `status` 为 idle）且 `updated_at` 在 7 天内、还没按这个 `updated_at` 判过的会话。
- 输入：从该机器 bridge 的 `/threads/<id>?limit=20` 取最近消息。最后一条用户消息取前 2000 字；它之后助手的最后一条回复（优先 `final_answer`）取末尾 4000 字。
- 不调用模型的情况：
  - 最后的系统提示是 `turn_failed`，直接记为 `blocked`；
  - 是 `turn_interrupted`（用户停的），记为 `done`；
  - 取不到回复，不记录。
- 触发：`GET /api/codex/projects` 拿到列表后，把要判的会话放进一个后台队列，单线程逐个处理，不拖慢列表请求。
  - 队列有上限，同一会话不重复排队。
  - 调用失败的会话 10 分钟内不再重试。
- 存储：`/var/lib/voiceide/followups/`。
  - 判定结果按「机器 + 会话」存：`{rev, kind, at}`，超过 30 天的清掉。
  - 「完成」按登录用户存：`{机器/会话: rev}`，写法同 `project_archive.py`（锁、临时文件、`os.replace`）。

## 接口

- `GET /api/codex/projects`：每个会话如果需要继续、且这个用户没有对同一个 `rev` 点过「完成」，就带上 `followup: {"kind": …, "rev": …}`。
- `POST /api/codex/threads/<id>/followup?machine=…`，body `{"rev": …}`：记「完成」，返回 200。
  - 校验和归档接口一样：Origin、JSON、长度、未知机器返回 404。

## 页面

- 顶部分组：正在运行 → 已结束 · 未读 → **待继续 · N** → 各项目。
- 待继续：有 `followup`、没在运行、不在未读里的会话；它们不再出现在项目分组里，`listedAbove` 要算上它们。
- 行上的标签：question「等你回答」、confirm「等你确认」、blocked「出错了」、unfinished「还没做完」。未读分组里有 `followup` 的会话也显示这个标签。
- 每行有「完成」按钮：
  - 点了先在页面上移走，再调接口；
  - 接口失败就恢复，并提示。
- 再发消息后会话进入运行中，跑完会重新判定。
- 手机 390px、电脑宽度下都不能挤坏行布局。

## 部署前提（需要管理员）

1. 线上的 `services/api/app.py`（c4edb3d2…）和 `apps/mobile/index.html`（8ff26df5…）是管理员自己的版本，不在仓库里。要先请他提交进仓库，再把本功能合上去，否则发布会覆盖他的网页登录。
2. 请他在云端建 `/etc/voiceide-judge.json`，放入 Jonty 的 hop-base key，权限 600、属主为 API 服务账号。

## 测试

- `services/api/test_followup.py`（假的 jev 服务，不联网）：
  - 请求体格式；
  - 5 类结果；
  - 失败和停止的轮次；
  - 截取长度；
  - 去重；
  - 失败 10 分钟内不重试；
  - 7 天、30 天；
  - 「完成」的存储和并发；
  - 没有配置文件时功能关闭。
- app.py 接入：列表带 `followup`，「完成」接口的校验。
- 页面测试 `scripts/test_mobile_followup.cjs`：
  - 分组和标签；
  - 看过后留在顶部；
  - 「完成」及失败恢复；
  - 运行中不显示；
  - 390px 布局。
- 真实数据：用 217 上的 key（`~/.config/workanywhere/judge.json`，上线后删除），对 217、218 最近 7 天的会话各判一遍，人工抽查准确度。
