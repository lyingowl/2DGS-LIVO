from pathlib import Path
import json

ROOT = Path(__file__).resolve().parents[1]

REQUIRED_FILES = [
    ROOT / "docs" / "system_contract.md",
    ROOT / "docs" / "dataset_registry.md",
    ROOT / "docs" / "metrics_protocol.md",
    ROOT / "docs" / "stage0" / "ros_topic_tf_contract.json",
]


def test_required_files_exist():
    missing = [str(path.relative_to(ROOT)) for path in REQUIRED_FILES if not path.exists()]
    assert not missing, f"Missing required files: {missing}"


def test_required_markers_present():
    system_contract = (ROOT / "docs" / "system_contract.md").read_text(encoding="utf-8")
    assert "/rgb_img" in system_contract
    assert "/cloud_registered" in system_contract
    assert "/aft_mapped_to_init" in system_contract

    dataset_registry = (ROOT / "docs" / "dataset_registry.md").read_text(encoding="utf-8")
    assert "Dynamic01" in dataset_registry
    assert "run_002" in dataset_registry

    metrics_protocol = (ROOT / "docs" / "metrics_protocol.md").read_text(encoding="utf-8")
    assert "PSNR" in metrics_protocol
    assert "30 FPS" in metrics_protocol

    contract = json.loads((ROOT / "docs" / "stage0" / "ros_topic_tf_contract.json").read_text(encoding="utf-8"))
    assert contract["topics"]["/rgb_img"]["type"] == "sensor_msgs/Image"
    assert contract["topics"]["/aft_mapped_to_init"]["type"] == "nav_msgs/Odometry"
    assert contract["topics"]["/cloud_registered"]["type"] == "sensor_msgs/PointCloud2"


if __name__ == "__main__":
    test_required_files_exist()
    test_required_markers_present()
    print("stage0 contract files present and contain expected markers")
