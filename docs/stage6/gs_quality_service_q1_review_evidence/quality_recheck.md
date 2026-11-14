# GS-Q1 复核：固定40 PSNR 独立复算（只读 CPU）

来源：`measurements.csv`（primary: `output/s6/tmr_preflight/service_runtime_r1/.../terminal_fixed40/`；cross: `output/s6/tmr_preflight/kf_stop_gate/.../terminal_fixed40/`）。PSNR 公式校验：`psnr == -10·log10(mse_rgb)`，`mse_rgb == sse_rgb / n_elements`，`n_elements=230400`，全部 40 行 valid、split=test。

| 运行 | N | mean | median | pooled(SSE) | min | max | 最差5 (ordinal, PSNR) |
|---|---:|---:|---:|---:|---:|---:|---|
| service_runtime_r1 | 40 | 14.580845 | 14.357642 | 14.410901 | 12.410900 | 17.731681 | 32 12.4109; 4 12.6708; 17 12.8421; 29 12.8904; 14 13.3545 |
| kf_stop_gate | 40 | 14.192300 | 14.488604 | 13.980903 | 11.000993 | 16.150092 | 31 11.0010; 32 11.3296; 30 11.5698; 5 11.5951; 18 12.2464 |

诊断子集（131.1 s，非终点，36 张）：`diagnostic_failed_131s/per_image.csv`，mean 14.428081，median 14.285963，pooled 14.247614，SSIM mean 0.549962，median 0.570461。其 36 个 ordinal 与 `rgb_progress ≤ 131.10960125923157` 的 primary 图集合完全一致；缺的 36–39 水位 132.5–138.1 s。
