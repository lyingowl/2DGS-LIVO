"""Minimal external-baseline adapters (EXT-G1).

This package is deliberately independent of the online SLAM core and of the
frozen OFF-Q1/OFF-Q2 evidence.  It only reads the frozen OFF-Q1 inputs and
writes EXT-G1 outputs.
"""

__all__ = ['common', 'export_3dgs', 'render_3dgs', 'score_renders']
