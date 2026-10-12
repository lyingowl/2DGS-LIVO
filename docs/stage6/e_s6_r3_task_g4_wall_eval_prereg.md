# E-S6-R3 Task-G4 预注册：`--exact-vectorized-dedup` 单点墙钟质量补测

状态：**已冻结（2026-10-12，依据用户"按照以上建议……并进行补测"；设计即上轮回复中提出的修正方案，用户未另行审阅本文件）**。修正 G3 的设计缺陷。不入 `paper_evidence.md`。

## 1. 相对 G3 的修正
- 只设一个评测点：`--eval-wall-sec 90`。G3 中训练循环从首次迭代到 runner 停止约 141 s，留出约 50 s 余量。
- 新增 `--eval-wall-fast`（默认 OFF）：墙钟评测只算 test、不算 LPIPS。replay 冒烟：4 个测试帧，评测 0.92 s（G3 同类冒烟约 10 s）。
- 只采用完整做完的评测：必须同时有 `tag=wall90 elapsed` 和 `tag=wall90 eval_dur` 两行。
- 其余同 G3：`--disable-iter-eval`、B-A-B-A、seed 0。

## 2. 臂与顺序
`rb_g4_001`(B) → `002`(A) → `003`(B) → `004`(A)：
`s6_run_online.py --mode full --clock-mode sim --verbose-logs --render-breakdown --epoch-dedup --timing-detail --eval-wall-sec 90 --eval-wall-fast --disable-iter-eval --seed 0`，B 臂加 `--exact-vectorized-dedup`。

## 3. 指标
- 主指标：tag `wall90`、split `test`，各 run 全部测试帧 PSNR 均值；Δ = B − A，两对取均值。
- 辅助：按 `header_ts` 20 ms 容差一对一配对后的 ΔPSNR 与配对数；SSIM 均值差。
- 描述：测试帧数、n_gaussians、eval_dur、iter_total 中位数。

## 4. 判据
- 有效性：每个 run 都有完整的 wall90 评测（§1），测试帧 ≥ 8；B 臂 `use_exact_vectorized_dedup=true`，A 臂 false。任一 run 无效则整组不判定，不补跑。
- 质量：两对 ΔPSNR 均值 ≥ −0.171 dB。
- 质量满足 + G2 速度已满足 → 建议把 `--exact-vectorized-dedup` 设为默认值（由用户裁定）；否则只登记。
- 两臂测试帧数相差 > 30% 时在报告中标注，判据仍按主指标。

## 5. 停止条件
4 个 run 跑完即停，不追加，不改评测点。
