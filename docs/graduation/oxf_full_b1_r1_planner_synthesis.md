# B1-R1 CPU_NO_GO收口与评测闭环待审卡

2026-11-19 UTC。[报告](oxf_full_b1_r1_report.md) · [独审](oxf_full_b1_r1_review.md) · [Architect](../arch/oxf_full_b1_r1_checkpoint.md)。

OXF-FULL-B1-R1 closed_limited / CPU_NO_GO，非训练失败。prepare/train/watchdog/TLS准备及eval_prepare的b1-grad-roster/b1-fit候选已存在，但producer→真实梯度名册未验证；eval_run三个参数仅声明未接线，run/geometry的128训练深度cap仍在，独立180s评测入口与CPU闭环测试未交。语法检查仅证明语法，不标可运行；保留实际工作树，不回退。

实际独立Hydrogen Coder85313约16min、25271约9min均限时exit3；原CPU准备窗口约12:00→12:26 UTC。独立Hydrogen80921 exit0完成审查；审查时未包含后到的梯度名册候选/参数声明，Architect随后已补记这些实物。当前无后台、0 CUDA，未训练，480＋180=660s/≤2阶段GPU预算未消耗。

## 下一CPU评测闭环卡 · G7 · 待用户审批，未登记

本卡只申请CPU补齐现有工作树，不新增科学臂，不改480＋180预算/1x/360源秒/work419，不启动GPU或新录制。按两个有界交件顺序执行，避免将未验证身份链与评测后端同时假定完成。Coder/Reviewer分别独立Hydrogen，尚未派发。

**交件A：R4生产者→实际梯度名册。** 对当前CPU-FIX B1实际生产者与已交候选接口做CPU相容性核验；optimizer完成事件的参与身份必须可无歧义关联FIX train UID/时间/图像/pose，列总事件、可关联、唯一相机、缺失与冲突。覆盖多个participant、重复、空/缺失、heldout/unknown及旧replay混用反例。盘点已交prepare/train/watchdog/TLS的实际配置/import与路径。身份链不成立则停CPU，所需接口修复先Architect landing，不以GPU补证。

**交件B：评测端到端与停止验证。** 在A有效名册上接FIX本次train-only Sim3/online→TLS；prepare→eval_run→geometry完整支持>128实际梯度深度相机，同一manifest逐项核对，不静默裁切，不改官方NVS128分母。固定140s/25m ROI作历史可比分析，全窗预定25m ROI另列；GT/配准不足相应not_measured。完整评测置独立180s guard进程组，提交CPU端到端dry-run、guard及watchdog停止反例；不能验证的真实CUDA锁/运行事件明确留给已批运行期账本。原默认入口/admission/128cap条件保持。

**完成/停止与授权。** 两交件各自交产物、CPU证据、缺口，A未过不将B当已成立；到各次派发约定时限即交已有结果，不自动延长会话或触GPU。具体CPU派发时限由Planner随审批冻结，本草案不沿用已结束准备窗口自动开工。完成CPU与独审、Architect实际命令验收后，才接受宿主按未消耗480＋180额度运行；不重批时限/窗口，不补跑。未获本卡批准前不登记、不执行。
