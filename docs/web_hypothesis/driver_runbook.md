# 网页端 Claude 猜想轮 —— 驱动手册（给 opencode computer_use / mimo-v2.6-flash-free）

## 适用范围
只用于**不涉及本地修改与审查**的环节：Haiku 独审完成之后、Planner 整合之前的“独立猜想”。网页端 Claude 不读本地文件，不跑代码，产物只是一份 Markdown 建议，最终由 Planner 选择性采纳、由用户审批。

## 固定参数
- 站点：https://claude.ai ；模型：**Claude Sonnet（最新版）**，思考强度 **Medium**（若界面只有 Extended thinking 开关则打开它）。
- 账户顺序：**Padlo → maryam**。Padlo 额度用尽才切 maryam；不跨账户复用对话。
- 复用规则（脚本自动判断）：同账户最近一次对话累计收发 ≤150,000 字符且 <4 轮 → 复用并只发增量包；否则新建对话并发送“静态上下文 + 增量包”。
- 所有命令在仓库根目录 `/home/zcyf/Project/2d-gaussian-splatting` 执行，系统 python3 即可。

## 步骤
1. **生成上下文包**（`<r>` 为刚完成独审的轮次，如 `a8`）：
   `python3 scripts/build_web_hypothesis_pack.py build --round <r>`
   读取输出的 JSON：`mode`（new/reuse/none）、`account`、`conversation_url`、`pack_file`、`save_answer_to`。`mode=none` → 两个账户额度都用尽，停止并报告用户。
2. **切到指定账户**：在 Chrome 打开 claude.ai，左下角账户菜单确认当前登录为 `account`（映射见 `docs/web_hypothesis/registry.json` 的 `chrome_profile`）；不是则切换 Chrome 用户或在账户菜单切换。
3. **打开对话**：`mode=reuse` → 打开 `conversation_url`；`mode=new` → 点 “New chat”。确认模型为 Sonnet、思考强度 Medium。
4. **复制上下文包到剪贴板**（后台持有 300 s）：
   `python3 scripts/build_web_hypothesis_pack.py clip-set --file <pack_file> --hold 300 &`
   点击输入框，Ctrl+V（长文本会显示为“Pasted”附件，属正常），回车发送。
5. **等待完成**：直到停止按钮消失、回复末尾出现 “总结” 段且复制按钮可点。超过 15 分钟无进展：刷新页面查看是否已完成；仍无输出则在同一对话发送“请继续完成上次的输出”一次。
6. **保存回复**：点击该条回复下方的 Copy 按钮，然后：
   `python3 scripts/build_web_hypothesis_pack.py clip-get --out <save_answer_to>`
   打开文件确认非空且以中文 Markdown 开头；若内容是上下文包本身（复制错了），重新点 Copy 再保存。
7. **登记用量**（`new` 时从地址栏复制对话 URL）：
   `python3 scripts/build_web_hypothesis_pack.py record --round <r> --account <account> --mode <mode> --url <对话URL> --sent-chars <pack_chars> --received-chars <保存的字符数>`
8. **向用户/Planner 报告**：账户、mode、对话 URL、保存路径、回复字符数、是否发生异常。

## 异常处理
- **额度用尽**（出现 “usage limit / out of messages / 额度” 等提示，或要求升级）：记下提示中的恢复时间，执行
  `python3 scripts/build_web_hypothesis_pack.py exhaust --account <account> --until <YYYY-MM-DDTHH:MM>`（无时间则填 5 小时后），然后**回到步骤 1 重新 build**（会自动选 maryam 并新建对话）。
- **长对话警告**（界面提示对话过长/开始新对话）：在 registry 中把该对话视为关闭——直接重新 build 前先执行一次 `record ... --mode reuse --sent-chars 999999 --received-chars 0` 使其超阈值，再从步骤 1 开始。
- **验证码/登录失效/网络错误**：停止，不重复提交，报告用户人工处理。
- 禁止：修改 `plan.md`、源码、报告、审查文件；在网页端上传本地文件或截图；把网页回复当作独审结论。

## 产物命名
`docs/stage_sota/gs_<r>_hypotheses_web.md`（与现有本地猜想 `gs_<r>_hypotheses.md` 区分；Planner 消费时视为独立猜想来源）。
