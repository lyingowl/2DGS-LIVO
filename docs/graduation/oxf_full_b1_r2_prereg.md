# OXF-FULL-B1-R2 — approved CPU evaluation closure

2026-11-19 UTC。用户批准[原两交件卡](oxf_full_b1_r1_planner_synthesis.md)，归属G7。交件A≤18min，交件B≤20min；仅CPU，既有480+180=660s/≤2触CUDA额度未消耗且不变，门未过不放行。


本卡已获批准，仅限CPU补齐现有工作树，不新增科学臂，不改480＋180预算/1x/360源秒/work419，不启动GPU或新录制。按两个有界交件顺序执行，避免将未验证身份链与评测后端同时假定完成。Coder/Reviewer分别独立Hydrogen，尚未派发。

**交件A：R4生产者→实际梯度名册。** 对当前CPU-FIX B1实际生产者与已交候选接口做CPU相容性核验；optimizer完成事件的参与身份必须可无歧义关联FIX train UID/时间/图像/pose，列总事件、可关联、唯一相机、缺失与冲突。覆盖多个participant、重复、空/缺失、heldout/unknown及旧replay混用反例。盘点已交prepare/train/watchdog/TLS的实际配置/import与路径。身份链不成立则停CPU，所需接口修复先Architect landing，不以GPU补证。

**交件B：评测端到端与停止验证。** 在A有效名册上接FIX本次train-only Sim3/online→TLS；prepare→eval_run→geometry完整支持>128实际梯度深度相机，同一manifest逐项核对，不静默裁切，不改官方NVS128分母。固定140s/25m ROI作历史可比分析，全窗预定25m ROI另列；GT/配准不足相应not_measured。完整评测置独立180s guard进程组，提交CPU端到端dry-run、guard及watchdog停止反例；不能验证的真实CUDA锁/运行事件明确留给已批运行期账本。原默认入口/admission/128cap条件保持。

**完成/停止与授权。** 两交件各自交产物、CPU证据、缺口，A未过不将B当已成立；到各次派发约定时限即交已有结果，不自动延长会话或触GPU。本次冻结交件A≤18min、交件B≤20min，分别到时交已有结果；不沿用或重置旧准备窗口，不自动延长。完成CPU与独审、Architect实际命令验收后，才接受宿主按未消耗480＋180额度运行；不重批时限/窗口，不补跑。用户已批准本CPU卡并登记；GPU仍须全部CPU门/独审/Architect实际命令验收通过后方可放行。

## 角色与产物

Coder与独立Reviewer分别独立Antigravity `gemini-4-hydrogen-high`新会话，尚未派发；Architect按接口/新增CLI触发landing，并在轮末checkpoint。保持现有候选工作树和旧调用。报告`docs/graduation/oxf_full_b1_r2_report.md`、独审`docs/graduation/oxf_full_b1_r2_review.md`，分A/B记录产物、命令、CPU证据及未完成项；不创建空报告。
