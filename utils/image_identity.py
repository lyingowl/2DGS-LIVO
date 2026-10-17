"""Canonical RGB image identity for every measurement path (plan.md 12.8.23.0).

Cross-run pairing of physical frames is done ONLY on this digest, never on UID or
publish header time (audit 12.2: the same image gets a different publish stamp in
each replay).  Three code paths must agree byte-for-byte or the frozen UID sets in
docs/stage6 stop matching: the online keyframe dict, the offline replay NPZ, and a
Camera object's normalised ``original_image`` tensor.

``original_image`` is built as ``uint8 / 255`` by both providers, so rounding the
tensor back to uint8 reproduces the original bytes exactly (no resize, no gamma).
"""

import hashlib

import numpy as np


_ENCODING_CHANNELS = {'bgr8': 3, 'rgb8': 3, 'bgra8': 4, 'rgba8': 4}


def ros_image_channels(encoding):
    """Explicit channel count for supported ROS encodings (no guesswork)."""
    try:
        return _ENCODING_CHANNELS[str(encoding)]
    except KeyError:
        raise ValueError('unsupported ROS image encoding: %r' % (encoding,))


def ros_image_to_rgb(height, width, data, encoding, step=None) -> np.ndarray:
    """Production ROS Image -> RGB uint8 conversion (no resize, no gamma).

    This is the single implementation used by ``ros_bridge.img_to_numpy`` and
    the offline current-bag index, so the payload hash and the training camera
    identity cannot diverge.  ``step`` is the declared row stride: a padded
    stride is rejected rather than silently folded into the image shape.
    """
    height, width = int(height), int(width)
    channels = ros_image_channels(encoding)
    row_bytes = width * channels
    if step is not None and int(step) != row_bytes:
        raise ValueError('unsupported ROS image row stride: step=%d expected=%d'
                         % (int(step), row_bytes))
    raw = np.frombuffer(data, dtype=np.uint8)
    expected = height * row_bytes
    if raw.size != expected:
        raise ValueError('ROS image payload size %d != %d (tight %dx%d %s)'
                         % (raw.size, expected, height, width, encoding))
    image = raw.reshape(height, width, channels)
    if encoding == 'bgr8':
        image = image[:, :, ::-1]
    elif encoding == 'bgra8':
        image = image[:, :, [2, 1, 0]]
    return image.copy()


def image_md5_uint8(image_np) -> str:
    """MD5 of a raw uint8 (H, W, 3) RGB array in memory order."""
    arr = np.ascontiguousarray(np.asarray(image_np, dtype=np.uint8))
    return hashlib.md5(arr.tobytes()).hexdigest()


def camera_image_md5(cam) -> str:
    """MD5 of the uint8 image reconstructed from ``cam.original_image``."""
    img = cam.original_image.detach().cpu().clamp(0.0, 1.0).permute(1, 2, 0).numpy()
    return image_md5_uint8((img * 255.0).round().astype(np.uint8))


def sync_delta_sec(header_ts, odom_header_ts):
    """Image-header minus odometry-header offset in seconds, NaN when unusable."""
    try:
        delta = float(header_ts) - float(odom_header_ts)
    except (TypeError, ValueError):
        return float('nan')
    return delta if np.isfinite(delta) else float('nan')


def attach_identity(cam, image_np=None, odom_header_ts=None):
    """Fill the stable-identity attributes on a Camera in place.

    Returns the camera so callers can chain.  ``image_np`` is the raw uint8 frame
    when the caller still has it (online keyframe, replay NPZ record); passing it
    avoids a tensor round-trip.  Replay payloads recorded before T-M1 lack
    ``odom_header_ts``, which stays NaN rather than being faked from the image
    header -- see plan.md 12.8.23.1 item 4.
    """
    cam.image_md5 = (image_md5_uint8(image_np) if image_np is not None
                     else camera_image_md5(cam))
    if odom_header_ts is None:
        cam.odom_header_ts = float('nan')
    else:
        try:
            cam.odom_header_ts = float(odom_header_ts)
        except (TypeError, ValueError):
            cam.odom_header_ts = float('nan')
    cam.sync_delta_sec = sync_delta_sec(getattr(cam, 'header_ts', float('nan')),
                                        cam.odom_header_ts)
    if not hasattr(cam, 'frame_uid'):
        cam.frame_uid = int(getattr(cam, 'uid', -1))
    return cam
