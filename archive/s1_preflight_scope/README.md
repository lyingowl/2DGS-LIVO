# S1-preflight 改动范围独立验证报告（2026-08-16）

## 背景问题

commit `fecbbfe` 首次将 `train_slam.py`（2702 行）纳入 git 追踪，此前该文件一直是未提交的 `??` 文件。因此无法用 `git diff fecbbfe^ fecbbfe` 独立验证 plan.md §6.3 的边界要求："本步骤不修改动态 mask、滑动窗口、体素删除或优化器逻辑"。

## 独立基线来源

磁盘上存在改动前独立编译产物：

| 文件 | 生成时间 | 说明 |
|---|---|---|
| `__pycache__/train_slam.cpython-39.pyc` | 2026-08-01 00:08 | 内嵌源文件 mtime 2026-07-30 10:25，早于本次会话所有修改 |
| `__pycache__/train_slam.cpython-38.pyc` | 2026-08-16 21:58 | 本次会话 `py_compile` 生成的当前版本（对照用） |

## 验证方法

1. **逆向重建**：`archive/s1_preflight_scope/reverse_s1_edits.py` 将会话中的 8 处编辑操作逐一逆向（每个编辑的 old/new 串均来自会话编辑记录），重建出改动前源文件 `archive/s1_preflight_scope/train_slam.pre_s1.py`（2580 行 vs 当前 2702 行，差 122 行 = 本次新增量）。
2. **字节码比对**：`archive/s1_preflight_scope/verify_pre_s1_bytecode.py` 用 Python 3.9（gs_env）编译重建文件，与独立旧 pyc 做递归 code-object 比对。
3. **diff 范围核验**：`diff train_slam.pre_s1.py train_slam.py` 逐块检查变更区域，并统计变更行中是否含动态 mask / 滑动窗口 / 体素删除 / 优化器相关关键词。

## 验证结果

### 1. 字节码比对

重建文件编译后与 2026-08-01 的独立 pyc **指令层面完全一致**：

```
instruction-level code objects identical: True
```

比对覆盖：co_argcount/co_posonlyargcount/co_kwonlyargcount/co_nlocals/
co_stacksize/co_flags/co_code/co_names/co_varnames/co_freevars/co_cellvars
以及所有嵌套 co_consts（函数体/推导式/lambda）。41 个公共函数全部匹配。

行号元数据（co_firstlineno/co_lnotab）有 delta 1/3/5 的偏移——这是 pyc
（07-30 源）与重建文件在空行/注释上的差异，不影响任何指令。**结论：重建
文件与改动前逻辑等价**，且该等价性由独立磁盘产物（旧 pyc）背书，不依赖
"Implementer 声称"。

### 2. diff 范围核验

`diff train_slam.pre_s1.py train_slam.py` 共 8 个变更区域、126 个变更行：

| 区域 | 变更 | 性质 |
|---|---|---|
| L84 | +1 行 | import `utils.calib_utils` |
| L272 | +25 行 | 新增 `_peek_replay_input_size`（CPU 读 keyframe 尺寸） |
| L985 | 1 行改 | `prepare_output_and_logger` 签名加 `calibration=None` |
| L1010 | +10 行 | 落盘时用 `build_slam_cfg_payload` 覆盖有效内参 |
| L1021 | +24 行 | 新增 `_rewrite_slam_cfg_calibration`（online 首帧后回填） |
| L1095 | +34 行 | `training()` 中 yaml 覆盖后构造标定记录 |
| L1111 | 1 行改 | `prepare_output_and_logger` 调用传入 `calibration` |
| L1268 | +27 行 | online 首帧到达后回填实际输入尺寸并重写配置 |

**变更行关键词统计**（`dynamic_mask|dynamic_voxel|prune_dynamic|opacity_decay|
sliding|window_size|_window|recent_sampling|mixed_batch|merge_close|densif|
optimizer|MaskedAdam|reset_opacity|exclude_dynamic|robust_rgb|lambda_normal|
lambda_dist`）：**0 命中**。

### 3. 结论

- 本次 commit 对 `train_slam.py` 的全部改动 = 上述 8 处标定记录相关变更。
- 动态 mask、滑动窗口、体素删除、优化器逻辑等区域 **零字节码改动**，
  由独立 pyc 比对 + diff 关键词统计双重背书。
- 边界要求（plan.md §6.3.5）满足。

## 复现命令

```bash
# 1. 重建改动前文件（输出 train_slam.pre_s1.py）
python3 archive/s1_preflight_scope/reverse_s1_edits.py

# 2. 字节码比对（需要 gs_env，Python 3.9）
conda run -n gs_env python archive/s1_preflight_scope/verify_pre_s1_bytecode.py

# 3. 查看 diff 范围
diff archive/s1_preflight_scope/train_slam.pre_s1.py train_slam.py
```

前提：`__pycache__/train_slam.cpython-39.pyc` 未被清理（可重新从 git 恢复
的验证脚本不会重新生成它；如丢失，可依据本报告的 diff 表复核）。

## 剩余风险

- pyc 内嵌源 mtime 为 07-30，若 07-30 至 08-16 会话前之间发生过其他 agent
  的"仅改注释/空行"类修改，行号偏移中可能混入此类差异；但任何指令级改动
  都会被字节码比对捕获（未捕获到），即该区间不存在逻辑变更。
- 重建文件基于会话编辑记录，若会话记录与真实编辑存在未察觉偏差，逆向可能
  不精确；字节码比对已将此风险消除（比对对象是独立磁盘产物）。
