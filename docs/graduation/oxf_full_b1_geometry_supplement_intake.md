# 待审：B1既有产物CPU几何补充测量

2026-11-22 UTC（2026-11-23 已获用户批准并完成执行：参见[几何补充评测报告](oxf_full_b1_geometry_supplement_report.md)）。依据[宿主结果](oxf_full_b1_r4_host_result.md)及[Neon裁决](oxf_full_b1_r4_host_result_review.md)。

## Goal / question

G5（支持G7）：能否仅用真实宿主已落盘的248份梯度深度/alpha，在有限CPU预算内获得原冻结双ROI几何基线，并定位各计算阶段耗时？

## Frozen inputs / arms / metrics

只复用20261122T_oxf_full_b1_r4真实248份深度/alpha、对应真实梯度名册和已冻结的360s全窗/140s历史ROI参考资产、train-only配准与原几何算法。分别报告两个固定ROI，保持原分母、F1/阈值/单位和原算法；不替换成稀疏CPU fixture或改变采样以促成通过。无新训练、渲染或数据下载。

## Budget / evidence / pass criterion

单次纯CPU整包≤20min，含分段耗时采集与结果落盘；记录加载、现有几何计算各阶段及总墙钟、实际命令/退出码/回收证据，不能伪造未采样子阶段耗时。正常退出且原算法双ROI完整指标/分母、输入追溯与独审闭合后，结果单列为额外预算下的离线补充测量。若不能完成，缺项记not_measured并保留已落盘分段证据，不自动续跑。

原R4的180s评测exit124、双ROI未测和PARTIAL裁定永远保留；后续离线结果不重裁原180s、不能当原预算内实时成功。

## Boundaries / roles / artifacts

不GPU、不ROS、不重训、不渲染、不下载，不覆盖原宿主产物；仅读既有248深度与冻结资产，将补充日志/JSON存独立新诊断目录。Neon独立审核与托管、Coder执行、Architect落点门继续；若需改变算法、指标或预算先停用户。拟交独立补充报告、分段耗时/完整指标JSON及正式独审；批准前不派发、不登记active/INDEX。
