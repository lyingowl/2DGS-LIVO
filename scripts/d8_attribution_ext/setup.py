#!/usr/bin/env python3
"""Build the private SVC-D8 decoder extension.

Run from this directory:
  /home/zcyf/anaconda3/envs/gs_env/bin/python setup.py build_ext --inplace

The checked-in rasterizer sources are compiled a second time into this private
module with renamed symbols and hidden visibility, so the installed
diff_surfel_rasterization module cannot interpose CudaRasterizer/FORWARD.
No file in submodules/ or site-packages/ is modified.
"""
import os
from pathlib import Path

from setuptools import setup
from torch.utils.cpp_extension import BuildExtension, CUDAExtension

ROOT = Path(__file__).resolve().parents[2]
RASTER = ROOT / 'submodules' / 'diff-surfel-rasterization'

os.environ.setdefault('TORCH_CUDA_ARCH_LIST', '8.6')

RENAME = [
    '-DCudaRasterizer=D8CudaRasterizer',
    '-DFORWARD=D8FORWARD',
    '-DBACKWARD=D8BACKWARD',
]

setup(
    name='d8_attribution_cuda',
    version='0.1.0',
    ext_modules=[
        CUDAExtension(
            name='d8_attribution_cuda',
            sources=[
                str(RASTER / 'cuda_rasterizer' / 'rasterizer_impl.cu'),
                str(RASTER / 'cuda_rasterizer' / 'forward.cu'),
                str(RASTER / 'cuda_rasterizer' / 'backward.cu'),
                str(Path(__file__).resolve().parent / 'd8_decode_ext.cu'),
            ],
            include_dirs=[
                str(RASTER),
                str(RASTER / 'third_party' / 'glm'),
                str(RASTER / 'cuda_rasterizer'),
            ],
            extra_compile_args={
                'nvcc': ['-O2', '-std=c++17'] + RENAME,
                'cxx': ['-fvisibility=hidden'] + RENAME,
            },
            extra_link_args=['-Wl,-Bsymbolic'],
        )
    ],
    cmdclass={'build_ext': BuildExtension},
)
