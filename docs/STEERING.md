# 运行中发送（steering）

网页 CLI 模式下，一轮还在运行时再发一条消息：「直接输入」把它送进正在运行的这一轮，代理在下一步就能看到，不打断；「排队」则等这一轮结束再作为新一轮执行（以前的唯一做法）。设置在网页「设置」里，只对 CLI 工作区生效。

## 可行性（2026-12-07 在 217 上实测）

实验都在 `/tmp/steer-exp/*` 的空目录里做（`allowed_root` 不收 HOME 以外的目录，所以不会出现在会话列表里），做完按 id 删掉了各自产生的会话文件。提示词都是：「把 `sleep 4` 作为三个独立的命令依次执行，三次之后回一句 "done"」；第一个命令结束后插入：「Also: at the very end of your final reply, add the word BANANA.」。

### Claude Code 2.1.301：可以

`claude -p --input-format stream-json --output-format stream-json --verbose --include-partial-messages --replay-user-messages --model haiku …`，stdin 写 `{"type":"user","message":{"role":"user","content":…},"uuid":…}`，第一条之后不关 stdin。

- 第 1 个工具结果后（6.2 s）写入第二条：回放（`isReplay`）在 11.5 s，即第 2 个工具结果之后被带进下一次请求；最终回答 `done BANANA`，只有 **1 个 `result`**（`num_turns 4`）。
- 不关 stdin 时 `result` 之后进程一直等下一条输入（20 s 无输出），所以收到 `result` 就要关 stdin。
- 在最终回答开始输出时（17.3 s）写入：第一轮照常以 `done` 结束（`result` #1），这时立刻关 stdin，Claude 仍会把已经收到的那条作为新一轮处理（再来一个 `system init`，`result` #2 `done BANANA`），然后退出。所以「收到第一个 `result` 就关 stdin、读到 EOF 为止」不会丢消息。
- 会话文件：被并入当前轮的消息记为 `type: attachment`、`attachment.type: queued_command`（`prompt`、`source_uuid` = 写入时给的 uuid），没有 `user` 行；没赶上而成为新一轮的，记为普通 `user` 行（`uuid` = 写入时给的 uuid）。两种都不会重复。

### Codex（VS Code 扩展里的 codex-cli 0.174.0-alpha.17）：可以

`codex app-server --stdio` 的协议里有 `turn/steer`（`codex app-server generate-ts` 生成的 `v2/TurnSteerParams.ts`）：`{threadId, input: UserInput[], expectedTurnId, clientUserMessageId?}`，返回 `{turnId}`。

- 第 1 个命令结束后发 `turn/steer`：立刻返回同一个 `turnId`，紧接着一个 `userMessage` 条目（`clientId` = 我们给的 id）出现在这一轮里；最终 `done BANANA`，只有 **1 个 `turn/completed`**。
- 在最终回答输出时发：也被接受，这一轮先出 `done`，再出这条 `userMessage`，再出 `done BANANA`，仍是 1 个 `turn/completed`。
- `turn/completed` 之后再发：`{"code":-32600,"message":"no active turn to steer"}`，此时改为排队。
- rollout 文件里它是普通的 `response_item` 用户消息，按时间排在这一轮中间，`codex_rollout` 原样显示。
- 实验会话用 app-server 自己的 `thread/delete` 删除（rollout 文件和 state 库里的行都没了）。

### Gemini（agy 1.5.24）：不可以，改为排队

`agy --input-format stream-json --output-format stream-json --model gemini-4-hydrogen-low …`，第 1 个命令结束后（9.3 s）再写一行 `{"event":"user",…}`：这一轮照常以 `done` 结束（`result` #1，23.4 s），然后 agy 把第二行作为**下一轮**执行（step 8 `user_input`，`result` #2 `done BANANA`）。agy 的更新说明也写明 stream-json 输入是 "runs one turn per message in a single conversation"。没有找到插入当前轮的办法，所以 Gemini 的「直接输入」按排队处理。实验会话用 `agy conversations clean -y <id>` 删除，它留下的 `brain/<id>` 目录另行删除。

