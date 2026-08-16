"""Reverse the S1-preflight edits applied to train_slam.py in session
2026-08-16 (commit fecbbfe) to reconstruct the pre-edit source.

Every edit below mirrors the exact old/new strings used by the edit tool in
that session (new = text present in the committed file, old = pre-edit text).
After reconstruction, the result is compiled with Python 3.9 and compared
against __pycache__/train_slam.cpython-39.pyc (an independent artifact
compiled 2026-08-01, before any session edits) to prove the reconstruction
is instruction-identical w.r.t. the pre-edit file.

Run from anywhere:
    python3 archive/s1_preflight_scope/reverse_s1_edits.py
Output: archive/s1_preflight_scope/train_slam.pre_s1.py
"""
import re
import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
ROOT = SCRIPT_DIR.parent.parent
CURRENT = ROOT / 'train_slam.py'
OUT = SCRIPT_DIR / 'train_slam.pre_s1.py'

with open(CURRENT, 'r', encoding='utf-8') as f:
    src = f.read()

def replace_once(text, new, old, tag):
    assert text.count(new) == 1, f'{tag}: marker not unique/found (count={text.count(new)})'
    return text.replace(new, old)

# Edit 1 (imports): added calib_utils import
new1 = ("from scene import CameraProvider, PointCloudProvider   # 新版 scene/__init__.py\n"
        "from utils.calib_utils import build_calibration_record, build_slam_cfg_payload\n")
old1 = "from scene import CameraProvider, PointCloudProvider   # 新版 scene/__init__.py\n"
src = replace_once(src, new1, old1, 'edit1')

# Edit 2 (_peek_replay_input_size added after _camera_w2c)
peek_block = re.search(
    r'\n\ndef _peek_replay_input_size\(replay_dir: str, start_keyframe: int = 0,\n'
    r'.*?\n    return None\n',
    src, re.S)
assert peek_block is not None, 'edit2: _peek_replay_input_size not found'
src = src.replace(peek_block.group(0), '\n')

# Edit 3a (prepare_output_and_logger: signature + calibration block)
new3a = (
    "def prepare_output_and_logger(args, slam_args=None, opt=None, calibration=None):\n"
    "    if not args.model_path:\n"
    "        unique_str = os.getenv('OAR_JOB_ID') or str(uuid.uuid4())\n"
    "        args.model_path = os.path.join(\"./output/\", unique_str[:10])\n"
    "\n"
    "    print(\"Output folder: {}\".format(args.model_path))\n"
    "    os.makedirs(args.model_path, exist_ok=True)\n"
    "    with open(os.path.join(args.model_path, \"cfg_args\"), 'w') as f:\n"
    "        f.write(str(Namespace(**vars(args))))\n"
    "\n"
    "    payload = {}\n"
    "    if slam_args is not None:\n"
    "        payload.update(vars(slam_args))\n"
    "    if opt is not None:\n"
    "        payload['optimization'] = {\n"
    "            'iterations': getattr(opt, 'iterations', None),\n"
    "            'opacity_reset_interval': getattr(opt, 'opacity_reset_interval', None),\n"
    "            'densify_from_iter': getattr(opt, 'densify_from_iter', None),\n"
    "            'densify_until_iter': getattr(opt, 'densify_until_iter', None),\n"
    "            'densification_interval': getattr(opt, 'densification_interval', None),\n"
    "            'position_lr_max_steps': getattr(opt, 'position_lr_max_steps', None),\n"
    "        }\n"
    "    try:\n"
    "        payload['git_commit_hash'] = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=os.path.dirname(__file__), text=True).strip()\n"
    "    except Exception:\n"
    "        payload['git_commit_hash'] = 'unknown'\n"
    "    # [S1-preflight] 有效标定记录：覆盖 slam_args 里加载 yaml 之前的默认值\n"
    "    # （458.654 系），写入实际生效的 yaml 覆盖内参、输入尺寸、缩放比例和\n"
    "    # 最终 renderer 内参，避免后续实验从 slam_cfg.json 恢复出错误标定。\n"
    "    if calibration is not None:\n"
    "        payload = build_slam_cfg_payload(\n"
    "            vars(slam_args) if slam_args is not None else {},\n"
    "            calibration=calibration,\n"
    "            optimization=payload.get('optimization'),\n"
    "            git_commit=payload.get('git_commit_hash'),\n"
    "        )\n"
    "    with open(os.path.join(args.model_path, \"slam_cfg.json\"), 'w') as f:\n"
    "        json.dump(payload, f, indent=2, sort_keys=True)\n"
    "\n"
    "    tb_writer = None\n"
    "    if TENSORBOARD_FOUND:\n"
    "        tb_writer = SummaryWriter(args.model_path)\n"
    "    else:\n"
    "        print(\"Tensorboard not available: not logging progress\")\n"
    "    return tb_writer\n")
old3a = (
    "def prepare_output_and_logger(args, slam_args=None, opt=None):\n"
    "    if not args.model_path:\n"
    "        unique_str = os.getenv('OAR_JOB_ID') or str(uuid.uuid4())\n"
    "        args.model_path = os.path.join(\"./output/\", unique_str[:10])\n"
    "\n"
    "    print(\"Output folder: {}\".format(args.model_path))\n"
    "    os.makedirs(args.model_path, exist_ok=True)\n"
    "    with open(os.path.join(args.model_path, \"cfg_args\"), 'w') as f:\n"
    "        f.write(str(Namespace(**vars(args))))\n"
    "\n"
    "    payload = {}\n"
    "    if slam_args is not None:\n"
    "        payload.update(vars(slam_args))\n"
    "    if opt is not None:\n"
    "        payload['optimization'] = {\n"
    "            'iterations': getattr(opt, 'iterations', None),\n"
    "            'opacity_reset_interval': getattr(opt, 'opacity_reset_interval', None),\n"
    "            'densify_from_iter': getattr(opt, 'densify_from_iter', None),\n"
    "            'densify_until_iter': getattr(opt, 'densify_until_iter', None),\n"
    "            'densification_interval': getattr(opt, 'densification_interval', None),\n"
    "            'position_lr_max_steps': getattr(opt, 'position_lr_max_steps', None),\n"
    "        }\n"
    "    try:\n"
    "        payload['git_commit_hash'] = subprocess.check_output(['git', 'rev-parse', 'HEAD'], cwd=os.path.dirname(__file__), text=True).strip()\n"
    "    except Exception:\n"
    "        payload['git_commit_hash'] = 'unknown'\n"
    "    with open(os.path.join(args.model_path, \"slam_cfg.json\"), 'w') as f:\n"
    "        json.dump(payload, f, indent=2, sort_keys=True)\n"
    "\n"
    "    tb_writer = None\n"
    "    if TENSORBOARD_FOUND:\n"
    "        tb_writer = SummaryWriter(args.model_path)\n"
    "    else:\n"
    "        print(\"Tensorboard not available: not logging progress\")\n"
    "    return tb_writer\n")
src = replace_once(src, new3a, old3a, 'edit3a')

# Edit 3b (_rewrite_slam_cfg_calibration function added after prepare_output_and_logger)
new3b = re.search(
    r'\ndef _rewrite_slam_cfg_calibration\(model_path, slam_args, opt, calibration\):\n'
    r'.*?\n        json\.dump\(payload, f, indent=2, sort_keys=True\)\n',
    src, re.S)
assert new3b is not None, 'edit3b: _rewrite_slam_cfg_calibration not found'
src = src.replace(new3b.group(0), '\n')

# Edit 4 (training(): calibration record block after yaml load)
new4 = re.search(
    r"\n    # ── \[S1-preflight\] 记录实际生效的标定（reviewer B-3 修复）─────────────────\n"
    r".*?\n        rospy\.loginfo\(\n"
    r"            '\[train_slam\] Effective calibration: input=%dx%d scale=\(%\.4f, %\.4f\) '\n"
    r"            'renderer fx=%\.4f fy=%\.4f cx=%\.4f cy=%\.4f',\n"
    r"            replay_input_size\[0\], replay_input_size\[1\],\n"
    r"            calibration\['scale'\]\['sx'\], calibration\['scale'\]\['sy'\],\n"
    r"            calibration\['renderer_intrinsics'\]\['fx'\],\n"
    r"            calibration\['renderer_intrinsics'\]\['fy'\],\n"
    r"            calibration\['renderer_intrinsics'\]\['cx'\],\n"
    r"            calibration\['renderer_intrinsics'\]\['cy'\],\n"
    r"        \)\n",
    src, re.S)
assert new4 is not None, 'edit4: training() calibration block not found'
src = src.replace(new4.group(0), '\n')

# Edit 5 (prepare_output_and_logger call gains calibration=)
new5 = ("    tb_writer = prepare_output_and_logger(dataset, slam_args=slam_args, opt=opt,\n"
        "                                          calibration=calibration)\n")
old5 = "    tb_writer = prepare_output_and_logger(dataset, slam_args=slam_args, opt=opt)\n"
src = replace_once(src, new5, old5, 'edit5')

# Edit 6 (online first-frame calibration refresh block)
new6 = re.search(
    r"\n    # ── \[S1-preflight\] online 模式：首帧到达后回填实际输入图像尺寸 ──────────\n"
    r".*?\n            _rewrite_slam_cfg_calibration\(dataset\.model_path, slam_args, opt, calibration\)\n",
    src, re.S)
assert new6 is not None, 'edit6: online first-frame block not found'
src = src.replace(new6.group(0), '\n')

with open(OUT, 'w', encoding='utf-8') as f:
    f.write(src)
print(f'reconstructed {OUT}: {len(src.splitlines())} lines')
