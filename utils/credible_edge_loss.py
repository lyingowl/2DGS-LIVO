"""EDGE-MAP-R1 train-view Sobel weights for photometric L1."""

import csv
from pathlib import Path

import cv2
import numpy as np
import torch


def _strong_edges(rgb):
    red, green, blue = rgb.detach().to(device='cpu', dtype=torch.float32).numpy()
    luminance = 0.299 * red + 0.587 * green + 0.114 * blue
    dx = cv2.Sobel(luminance, cv2.CV_32F, 1, 0, ksize=3, borderType=cv2.BORDER_REPLICATE)
    dy = cv2.Sobel(luminance, cv2.CV_32F, 0, 1, ksize=3, borderType=cv2.BORDER_REPLICATE)
    magnitude_squared = (dx ** 2 + dy ** 2).ravel()
    n_edges = (magnitude_squared.size + 4) // 5
    cutoff_index = magnitude_squared.size - n_edges
    cutoff = np.partition(magnitude_squared, cutoff_index)[cutoff_index]
    edges = magnitude_squared > cutoff
    if cutoff > 0:
        # Fill the remaining quota from equal gradients in row-major order.
        remaining = n_edges - np.count_nonzero(edges)
        edges[np.flatnonzero(magnitude_squared == cutoff)[:remaining]] = True
    return edges.reshape(luminance.shape)


def apply_credible_edge_weights(weights, q_hat, gt_image, camera, iteration, model_path):
    """Boost credible Sobel edges without mutating the shared CRED weights."""
    if q_hat is None or tuple(q_hat.shape) != tuple(gt_image.shape[-2:]):
        return weights

    # The online and replay cameras store the exact immutable CPU image
    # uploaded by training. Keep the per-view result on the CPU with it.
    source = getattr(camera, 'original_image', None)
    cacheable = source is not None and source.shape == gt_image.shape
    cached = getattr(camera, '_credible_edge_mask', None) if cacheable else None
    cache_hit = cached is not None and cached[0] is source
    if cache_hit:
        edges = cached[1]
    else:
        edges = _strong_edges(source if cacheable else gt_image)
        if cacheable:
            camera._credible_edge_mask = (source, edges)

    boosted = edges & (q_hat >= 0.8)
    boosted_count = int(np.count_nonzero(boosted))
    if boosted_count:
        boosted_pixels = torch.from_numpy(boosted).to(device=weights.device)
        weights = torch.where(boosted_pixels, weights * 1.5, weights)

    if model_path and (not cache_hit or iteration % 50 == 0):
        log_path = Path(model_path) / 'edge_l1_train.csv'
        new_file = not log_path.exists()
        with log_path.open('a', newline='', encoding='utf-8') as stream:
            writer = csv.writer(stream)
            if new_file:
                writer.writerow(('iteration', 'frame_uid', 'pixels', 'edge_pixels', 'boosted_pixels'))
            uid = int(getattr(camera, 'frame_uid', getattr(camera, 'uid', -1)))
            writer.writerow((iteration, uid, edges.size, int(np.count_nonzero(edges)), boosted_count))
    return weights
