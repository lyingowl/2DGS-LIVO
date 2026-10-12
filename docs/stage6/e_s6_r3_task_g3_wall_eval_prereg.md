# E-S6-R3 Task-G3 预注册：`--exact-vectorized-dedup` 墙钟对齐质量补测

状态：**已冻结（2026-10-12，用户批准"调整的补测方案批准冻结，开始运行"）**。补的是 G2 未评估的质量守卫。不入 `paper_evidence.md`。

## 1. 新增机制（默认 OFF）
- `train_slam.py --eval_wall_sec S1 S2 ...`：以第一次完成的迭代为 t0，墙钟经过每个 Si 后的那次迭代做一次评测，逐帧写 `wall_eval_frames.csv`（tag、split、uid、header_ts、psnr、ssim、lpips、n_gaussians）。墙钟含评测耗时，两臂在同样时刻承受同样的中断。
- runner `--eval-wall-sec` 透传；`--disable-iter-eval` 传 `--test_iterations 999999999`，关掉 iter1000 评测，否则它会在两臂不同墙钟时刻插入约 10 s 中断。
- replay 冒烟（400 iter，`--eval_wall_sec 10 5`）：两个 tag 都触发，逐帧行写出，exit 0。

## 2. 臂与顺序
B-A-B-A 串行，seed 0，`rb_g3_001`–`004`：
`s6_run_online.py --mode full --clock-mode sim --verbose-logs --render-breakdown --epoch-dedup --timing-detail --eval-wall-sec 40 80 120 --disable-iter-eval --seed 0`，B 臂加 `--exact-vectorized-dedup`。

## 3. 指标
- 主指标：tag `wall120`、split `test`，各 run 全部测试帧 PSNR 的均值。若任一 run 缺 `wall120`，四个 run 一律改用 `wall80`（事前声明，不看结果择优）。
- 辅助：同 tag 下两臂测试帧按 `header_ts` 一对一最近邻配对，容差 20 ms，只在配对子集上算 ΔPSNR，并报告配对数。
- 描述：各 tag 的测试帧数、n_gaussians、iter_total 中位数。

## 4. 判据
- 有效性：每个 run 的主 tag 存在，且测试帧数 ≥ 8；B 臂 `use_exact_vectorized_dedup=true`，A 臂 false。
- 质量：两对 ΔPSNR(B−A) 均值 ≥ −0.171 dB（沿用 S1/G2 守卫）。
- 结合 G2 速度结论（已满足）：质量也满足，则建议把 `--exact-vectorized-dedup` 设为默认值；否则只登记。
- 测试帧数两臂相差 > 30% 时，在报告中标注，以配对子集结果作为解释依据，但判据仍按主指标。

## 5. 停止条件
4 个 run 跑完即停，不追加。
