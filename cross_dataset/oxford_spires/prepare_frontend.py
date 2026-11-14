"""Prepare the independent Oxford FAST-LIVO2 frontend copy (CPU, no ROS run).

* copies rpg_vikit next to the cloned official `ori-drs/FAST-LIVO2`
  branch `config-used-OSD` (the configuration used by the dataset authors)
* adds a read-only source-state bypass log (same mechanism as R0-T; the
  published odometry/TF contract is untouched)
* writes the Oxford config with the actual released-bag image topic and the
  official calibration
* precomputes the frozen virtual 320x240 -> source-fisheye remap tables
* writes the training-side calibration YAML (virtual pinhole + IMU/lidar chain)

Everything is written under output/cross_dataset/oxford_spires/.
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "output" / "cross_dataset" / "oxford_spires"
WS = OUT / "source" / "ws"
FL2 = WS / "src" / "FAST-LIVO2"
PROD = Path("/home/zcyf/Project/FAST_LIVO2_ws/src")

sys.path.insert(0, str(ROOT))
from cross_dataset.oxford_spires import projection  # noqa: E402

BYPASS_INCLUDE = """#include "LIVMapper.h"
// CROSS-D1 source-state bypass (independent experiment copy only).
#include <cmath>
#include <cstdint>
#include <cstdlib>
#include <fstream>
#include <iomanip>
#include <mutex>
"""

BYPASS_BODY = """
  // CROSS-D1 source-state bypass. One row per actually published LIO state.
  // The published odometry and TF keep their original publication-time stamp;
  // this only records the state identity and the source clock for offline pairing.
  {
    static std::ofstream cds_os;
    static std::mutex cds_mtx;
    static std::once_flag cds_open_once;
    static uint64_t cds_state_id = 0;
    std::call_once(cds_open_once, []() {
      const char *path = std::getenv("CROSS_D1_STATE_LOG");
      if (path && path[0] != '\\0') {
        cds_os.open(path, std::ios::out | std::ios::trunc);
        if (cds_os.is_open()) {
          cds_os << "state_id,source_state_stamp,publication_stamp,sim_time,"
                    "last_lio_update_time,meas_lio_time,meas_vio_time,"
                    "delta_source_minus_meas,imu_need_init,meas_imu_count,"
                    "lio_vio_flg,propagation_valid,state_phase,frame_id,"
                    "child_frame_id,pos_x,pos_y,pos_z,qx,qy,qz,qw\\n";
          cds_os.flush();
        } else {
          ROS_ERROR("[CROSS_D1] cannot open CROSS_D1_STATE_LOG=%s", path);
        }
      }
    });
    if (cds_os.is_open()) {
      std::lock_guard<std::mutex> lk(cds_mtx);
      const bool has_measure = !LidarMeasures.measures.empty();
      const double last_lio = LidarMeasures.last_lio_update_time;
      const double meas_lio = has_measure ? LidarMeasures.measures.back().lio_time : std::nan("");
      const double meas_vio = has_measure ? LidarMeasures.measures.back().vio_time : std::nan("");
      const size_t imu_count = has_measure ? LidarMeasures.measures.back().imu.size() : 0;
      const double delta = has_measure ? (last_lio - meas_lio) : std::nan("");
      const bool propagation_valid = (!p_imu->imu_need_init) && has_measure &&
                                     (imu_count > 0) && std::isfinite(delta) &&
                                     (std::fabs(delta) < 1e-6);
      cds_os << cds_state_id++ << "," << std::setprecision(15)
             << last_lio << "," << cds_pub_stamp.toSec() << ","
             << (ros::Time::isSimTime() ? 1 : 0) << ","
             << last_lio << "," << meas_lio << "," << meas_vio << ","
             << delta << "," << (p_imu->imu_need_init ? 1 : 0) << ","
             << imu_count << "," << static_cast<int>(LidarMeasures.lio_vio_flg) << ","
             << (propagation_valid ? 1 : 0) << ",LIO_pre_VIO,"
             << odomAftMapped.header.frame_id << ","
             << odomAftMapped.child_frame_id << ","
             << odomAftMapped.pose.pose.position.x << ","
             << odomAftMapped.pose.pose.position.y << ","
             << odomAftMapped.pose.pose.position.z << ","
             << odomAftMapped.pose.pose.orientation.x << ","
             << odomAftMapped.pose.pose.orientation.y << ","
             << odomAftMapped.pose.pose.orientation.z << ","
             << odomAftMapped.pose.pose.orientation.w << "\\n";
      cds_os.flush();
    }
  }
"""


def patch_mapper():
    src = FL2 / "src" / "LIVMapper.cpp"
    txt = src.read_text()
    if "CROSS-D1 source-state bypass" in txt:
        return "already_patched"
    if '#include "LIVMapper.h"' not in txt:
        raise RuntimeError("unexpected LIVMapper.cpp header")
    txt = txt.replace('#include "LIVMapper.h"', BYPASS_INCLUDE, 1)
    # take the publication clock once, exactly like R0-T
    old = """void LIVMapper::publish_odometry(const ros::Publisher &pubOdomAftMapped)
{
  odomAftMapped.header.frame_id = "camera_init";
  odomAftMapped.child_frame_id = "aft_mapped";
  odomAftMapped.header.stamp = ros::Time::now(); //.ros::Time()fromSec(last_timestamp_lidar);"""
    new = """void LIVMapper::publish_odometry(const ros::Publisher &pubOdomAftMapped)
{
  const ros::Time cds_pub_stamp = ros::Time::now();
  odomAftMapped.header.frame_id = "camera_init";
  odomAftMapped.child_frame_id = "aft_mapped";
  odomAftMapped.header.stamp = cds_pub_stamp; //.ros::Time()fromSec(last_timestamp_lidar);"""
    if old not in txt:
        raise RuntimeError("publish_odometry context changed")
    txt = txt.replace(old, new, 1)
    old2 = """  br.sendTransform( tf::StampedTransform(transform, odomAftMapped.header.stamp, "camera_init", "aft_mapped") );
  pubOdomAftMapped.publish(odomAftMapped);"""
    new2 = """  br.sendTransform( tf::StampedTransform(transform, odomAftMapped.header.stamp, "camera_init", "aft_mapped") );
""" + BYPASS_BODY + """  pubOdomAftMapped.publish(odomAftMapped);"""
    if old2 not in txt:
        raise RuntimeError("publish tail context changed")
    txt = txt.replace(old2, new2, 1)
    src.write_text(txt)
    return "patched"


def copy_vikit():
    dst = WS / "src" / "rpg_vikit"
    if dst.exists():
        return "already"
    shutil.copytree(PROD / "rpg_vikit", dst, symlinks=True)
    return "copied"


def write_configs():
    cfg = (FL2 / "config" / "oxford_spires.yaml").read_text()
    if "img_topic:" not in cfg:
        raise RuntimeError("unexpected official config")
    # released HuggingFace bag exposes the debayered compressed stream; the
    # launch republishes it raw under this topic.
    lines = []
    for line in cfg.splitlines():
        if line.strip().startswith("img_topic:"):
            lines.append('  img_topic: "/oxford/cam0/image_raw"')
        else:
            lines.append(line)
    (FL2 / "config" / "oxford_keble04.yaml").write_text("\n".join(lines) + "\n")
    shutil.copyfile(FL2 / "config" / "camera_fisheye.yaml", FL2 / "config" / "camera_fisheye_oxford.yaml")

    launch = f"""<launch>
  <!-- CROSS-D1 independent frontend copy: official config-used-OSD parameters,
       no RViz, private master supplied by the run script. -->
  <arg name="rviz" default="false" />
  <param name="/use_sim_time" value="true" />
  <rosparam command="load" file="$(find fast_livo)/config/oxford_keble04.yaml" />
  <node pkg="fast_livo" type="fastlivo_mapping" name="laserMapping" output="screen">
    <rosparam file="$(find fast_livo)/config/camera_fisheye_oxford.yaml" />
    <remap from="/rgb_img" to="/fastlivo/rgb_img" />
  </node>
</launch>
"""
    (FL2 / "launch" / "mapping_oxford_keble04.launch").write_text(launch)


def write_virtual_maps_and_calib():
    fish = projection.fisheye_from_sensor()
    uv, valid = projection.virtual_to_fisheye(fish)
    if not valid.all():
        raise RuntimeError(f"virtual FOV not fully valid: {int((~valid).sum())} px")
    maps_dir = OUT / "projection"
    maps_dir.mkdir(parents=True, exist_ok=True)
    np.savez(maps_dir / "virtual_to_fisheye_maps.npz",
             map_x=uv[:, 0].reshape(projection.VIRT_H, projection.VIRT_W).astype(np.float32),
             map_y=uv[:, 1].reshape(projection.VIRT_H, projection.VIRT_W).astype(np.float32),
             valid=valid.reshape(projection.VIRT_H, projection.VIRT_W))
    # training calibration: virtual pinhole + T_lidar_camera + T_imu_lidar
    c = projection.load_sensor_cam0()
    def T(tq):
        t = tq[:3]
        q = tq[3:]
        M = np.eye(4)
        M[:3, :3] = projection.quat_xyzw_to_R(q)
        M[:3, 3] = t
        return M
    T_cam_lidar = T(c["T_cam_lidar_t_xyz_q_xyzw"])
    T_cam_imu = T(c["T_cam_imu_t_xyz_q_xyzw"])
    T_imu_lidar = np.linalg.inv(T_cam_imu) @ T_cam_lidar
    T_lidar_cam = np.linalg.inv(T_cam_lidar)
    def block(M):
        return "\n".join("  - [" + ", ".join(f"{v:.15g}" for v in row) + "]" for row in M)
    y = f"""intrinsics:
  fx: {projection.VIRT_FX}
  fy: {projection.VIRT_FY}
  cx: {projection.VIRT_CX}
  cy: {projection.VIRT_CY}
  width: {projection.VIRT_W}
  height: {projection.VIRT_H}

T_lidar_camera:
{block(T_lidar_cam)}

T_imu_lidar:
{block(T_imu_lidar)}
"""
    (OUT / "config").mkdir(parents=True, exist_ok=True)
    (OUT / "config" / "oxford_virtual.yaml").write_text(y)
    meta = {
        "schema": "cross-d1-frontend-config-v1",
        "source_repo": "https://github.com/ori-drs/FAST-LIVO2 branch config-used-OSD",
        "frontend_config": str(FL2 / "config" / "oxford_keble04.yaml"),
        "frontend_camera": str(FL2 / "config" / "camera_fisheye_oxford.yaml"),
        "training_calib": str(OUT / "config" / "oxford_virtual.yaml"),
        "virtual_maps": str(maps_dir / "virtual_to_fisheye_maps.npz"),
        "T_imu_lidar": T_imu_lidar.tolist(),
        "T_lidar_camera": T_lidar_cam.tolist(),
        "sensor_yaml_values": {k: c[k] for k in ("fx", "fy", "cx", "cy", "k1", "k2", "k3", "k4")},
        "official_fastlivo_camera": {k: v for k, v in _parse_simple_yaml(FL2 / "config" / "camera_fisheye.yaml").items()},
        "virtual_valid_pixels": int(valid.sum()),
    }
    (OUT / "config" / "frontend_config_provenance.json").write_text(json.dumps(meta, indent=2))
    return meta


def _parse_simple_yaml(path: Path) -> dict:
    d = {}
    for line in path.read_text().splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            try:
                d[k.strip()] = float(v.strip())
            except ValueError:
                d[k.strip()] = v.strip()
    return d


def main():
    res = {"patch": patch_mapper(), "vikit": copy_vikit()}
    write_configs()
    res["config_meta"] = write_virtual_maps_and_calib()
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
