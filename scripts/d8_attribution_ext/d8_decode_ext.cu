/*
 * SVC-D8 diagnostic decoder for the production 2DGS forward pass.
 *
 * This builds a PRIVATE copy of the checked-in CUDA rasterizer sources under
 * renamed symbols (CudaRasterizer -> D8CudaRasterizer, FORWARD -> D8FORWARD,
 * BACKWARD -> D8BACKWARD) with hidden visibility and -Bsymbolic, so the
 * installed diff_surfel_rasterization extension cannot interpose symbols.
 *
 * It performs the same forward as gaussian_renderer.render(), then exposes the
 * scratch buffers (geometry state / sorted point list / tile ranges) that the
 * forward already produced.  The Python driver replays the per-pixel
 * alpha*T compositing in the real sorted order; it does NOT re-run the
 * rasterizer and does NOT modify production sources.
 *
 * Diagnostic only.  Not imported by train.py, render.py or train_slam.py.
 */
#include <torch/extension.h>
#include <cuda_runtime_api.h>
#include <c10/cuda/CUDAException.h>
#include <functional>
#include <vector>
#include "cuda_rasterizer/rasterizer_impl.h"

using Decoded = std::vector<torch::Tensor>;

static torch::Tensor cpu_i32_from_device_u32(const uint32_t* p, int64_t n) {
  auto t = torch::empty({n}, torch::TensorOptions().dtype(torch::kInt32).device(torch::kCPU));
  if (n > 0) {
    C10_CUDA_CHECK(cudaMemcpy(t.data_ptr(), p, sizeof(uint32_t) * n, cudaMemcpyDeviceToHost));
  }
  return t;
}

static torch::Tensor cpu_f32_from_device(const float* p, int64_t n) {
  auto t = torch::empty({n}, torch::TensorOptions().dtype(torch::kFloat32).device(torch::kCPU));
  if (n > 0) {
    C10_CUDA_CHECK(cudaMemcpy(t.data_ptr(), p, sizeof(float) * n, cudaMemcpyDeviceToHost));
  }
  return t;
}

static std::function<char*(size_t N)> resizeFunctional(torch::Tensor& t) {
  return [&t](size_t N) {
    t.resize_({(long long)N});
    return reinterpret_cast<char*>(t.data_ptr());
  };
}

static Decoded decode_all(char* gchunk, char* bchunk, char* ichunk,
                          int64_t P, int64_t R, int64_t H, int64_t W) {
  auto geom = CudaRasterizer::GeometryState::fromChunk(gchunk, (size_t)P);
  auto bin = CudaRasterizer::BinningState::fromChunk(bchunk, (size_t)R);
  auto img = CudaRasterizer::ImageState::fromChunk(ichunk, (size_t)(H * W));
  return {
      cpu_f32_from_device(geom.depths, P),
      cpu_f32_from_device(reinterpret_cast<const float*>(geom.means2D), P * 2),
      cpu_f32_from_device(geom.transMat, P * 9),
      cpu_f32_from_device(reinterpret_cast<const float*>(geom.normal_opacity), P * 4),
      cpu_f32_from_device(geom.rgb, P * 3),
      cpu_i32_from_device_u32(bin.point_list, R),
      cpu_i32_from_device_u32(reinterpret_cast<const uint32_t*>(img.n_contrib), (int64_t)H * W),
      cpu_f32_from_device(img.accum_alpha, (int64_t)H * W * 3),
      cpu_i32_from_device_u32(reinterpret_cast<const uint32_t*>(img.ranges), (int64_t)H * W * 2),
  };
}

/*
 * Returns
 *   [color, alpha, radii, num_rendered,
 *    depths, means2D, transMat, normalOpacity, rgb,
 *    pointList, nContrib, accumAlpha, ranges]
 *
 * All scratch arrays are CPU copies decoded from the forward's own buffers.
 * `radii` is the production out-radii tensor, not the uninitialised
 * GeometryState::internal_radii field (the production call passes radii
 * explicitly, so internal_radii is never written).
 */
Decoded forward_decode(
    const torch::Tensor& background,
    const torch::Tensor& means3D,
    const torch::Tensor& colors,
    const torch::Tensor& opacity,
    const torch::Tensor& scales,
    const torch::Tensor& rotations,
    double scale_modifier,
    const torch::Tensor& transMat_precomp,
    const torch::Tensor& viewmatrix,
    const torch::Tensor& projmatrix,
    double tan_fovx, double tan_fovy,
    int64_t image_height, int64_t image_width,
    const torch::Tensor& sh,
    int64_t degree,
    const torch::Tensor& campos,
    bool prefiltered, bool debug) {
  const int P = (int)means3D.size(0);
  const int H = (int)image_height;
  const int W = (int)image_width;
  auto int_opts = means3D.options().dtype(torch::kInt32);
  auto float_opts = means3D.options().dtype(torch::kFloat32);
  torch::Tensor out_color = torch::full({3, H, W}, 0.0, float_opts);
  torch::Tensor out_others = torch::full({7, H, W}, 0.0, float_opts);
  torch::Tensor radii = torch::full({P}, 0, int_opts);

  torch::Device device = means3D.device();
  torch::TensorOptions byte_opts = torch::TensorOptions().dtype(torch::kUInt8).device(device);
  torch::Tensor geomBuffer = torch::empty({0}, byte_opts);
  torch::Tensor binningBuffer = torch::empty({0}, byte_opts);
  torch::Tensor imgBuffer = torch::empty({0}, byte_opts);

  int rendered = 0;
  if (P != 0) {
    int M = sh.size(0) != 0 ? (int)sh.size(1) : 0;
    rendered = CudaRasterizer::Rasterizer::forward(
        resizeFunctional(geomBuffer), resizeFunctional(binningBuffer), resizeFunctional(imgBuffer),
        P, (int)degree, M,
        background.contiguous().data<float>(), W, H,
        means3D.contiguous().data<float>(),
        sh.contiguous().data_ptr<float>(),
        colors.contiguous().data<float>(),
        opacity.contiguous().data<float>(),
        scales.contiguous().data_ptr<float>(),
        (float)scale_modifier,
        rotations.contiguous().data_ptr<float>(),
        transMat_precomp.contiguous().data<float>(),
        viewmatrix.contiguous().data<float>(),
        projmatrix.contiguous().data<float>(),
        campos.contiguous().data<float>(),
        (float)tan_fovx, (float)tan_fovy, prefiltered,
        out_color.contiguous().data<float>(),
        out_others.contiguous().data<float>(),
        radii.contiguous().data<int>(), debug);
  }

  torch::Tensor alpha = out_others[1].unsqueeze(0).contiguous();  // ALPHA_OFFSET=1, 1-T
  auto dec = decode_all(
      reinterpret_cast<char*>(geomBuffer.data_ptr()),
      reinterpret_cast<char*>(binningBuffer.data_ptr()),
      reinterpret_cast<char*>(imgBuffer.data_ptr()),
      P, rendered, H, W);

  auto num = torch::full({1}, (long long)rendered,
                         torch::TensorOptions().dtype(torch::kInt64).device(torch::kCPU));
  Decoded out;
  out.push_back(out_color);
  out.push_back(alpha);
  out.push_back(radii);
  out.push_back(num);
  out.insert(out.end(), dec.begin(), dec.end());
  return out;
}

PYBIND11_MODULE(TORCH_EXTENSION_NAME, m) {
  m.def("forward_decode", &forward_decode,
        "private production forward + decoded scratch buffers (diagnostic only)");
}
