// CPU forward-pass mirror of submodules/diff-surfel-rasterization/cuda_rasterizer/forward.cu
// Read-only diagnostic for OXF-HOLE (no CUDA, no gradients).
// Implements the exact projection, dual-visible normal check, 3-sigma AABB,
// low-pass filter, effective contribution cutoff (alpha >= 1/255), front-to-back
// tile sorting, early termination (test_T < 0.0001), SH evaluation, and compositing.

#include <algorithm>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <vector>

#ifdef _OPENMP
#include <omp.h>
#endif

namespace {

constexpr int BLOCK_X = 16;
constexpr int BLOCK_Y = 16;
constexpr float NEAR_N = 0.2f;
constexpr float FILTER_SIZE = 0.707106f;      // sqrt(2) / 2 in auxiliary.h
constexpr float FILTER_INV_SQ = 2.0f;         // FilterInvSquare in auxiliary.h
constexpr float CUTOFF = 3.0f;                // TIGHTBBOX == 0 -> cutoff = 3.0f
constexpr float ALPHA_MIN = 1.0f / 255.0f;
constexpr float ALPHA_MAX = 0.99f;
constexpr float TRANS_STOP = 0.0001f;

constexpr float SH_C0 = 0.28209479177387814f;
constexpr float SH_C1 = 0.4886025119029199f;
constexpr float SH_C2[5] = {
    1.0925484305920792f,
    -1.0925484305920792f,
    0.31539156525252005f,
    -1.0925484305920792f,
    0.5462742152960396f
};
constexpr float SH_C3[7] = {
    -0.5900435899266435f,
    2.890611442640554f,
    -0.4570457994644658f,
    0.3731763325901154f,
    -0.4570457994644658f,
    1.445305721320277f,
    -0.5900435899266435f
};

struct Vec2 { float x, y; };
struct Vec3 { float x, y, z; };
struct Vec4 { float x, y, z, w; };

inline Vec3 cross3(const Vec3& a, const Vec3& b) {
    return {a.y * b.z - a.z * b.y, a.z * b.x - a.x * b.z, a.x * b.y - a.y * b.x};
}

inline float dot3(const Vec3& a, const Vec3& b) {
    return a.x * b.x + a.y * b.y + a.z * b.z;
}

inline Vec3 transformPoint4x3(const Vec3& p, const float* m) {
    return {
        m[0] * p.x + m[4] * p.y + m[8] * p.z + m[12],
        m[1] * p.x + m[5] * p.y + m[9] * p.z + m[13],
        m[2] * p.x + m[6] * p.y + m[10] * p.z + m[14]
    };
}

inline Vec3 transformVec4x3(const Vec3& p, const float* m) {
    return {
        m[0] * p.x + m[4] * p.y + m[8] * p.z,
        m[1] * p.x + m[5] * p.y + m[9] * p.z,
        m[2] * p.x + m[6] * p.y + m[10] * p.z
    };
}

// Column-major 3x3 matrix mirroring glm::mat3 (col first: c[col][row]).
struct Mat3 {
    Vec3 c[3];
};

// Column-major 4x4 matrix mirroring glm::mat4 (c[col][row]).
struct Mat4 {
    Vec4 c[4];
};

inline Mat3 quat_to_rotmat(float q0, float q1, float q2, float q3) {
    float inv_n = 1.0f / std::sqrt(q0 * q0 + q1 * q1 + q2 * q2 + q3 * q3);
    float w = q0 * inv_n;
    float x = q1 * inv_n;
    float y = q2 * inv_n;
    float z = q3 * inv_n;
    Mat3 R;
    R.c[0] = {1.f - 2.f * (y * y + z * z), 2.f * (x * y + w * z), 2.f * (x * z - w * y)};
    R.c[1] = {2.f * (x * y - w * z), 1.f - 2.f * (x * x + z * z), 2.f * (y * z + w * x)};
    R.c[2] = {2.f * (x * z + w * y), 2.f * (y * z - w * x), 1.f - 2.f * (x * x + y * y)};
    return R;
}

inline void compute_transmat(
    const Vec3& p_orig,
    float sx, float sy, float mod,
    const float* rot,
    const float* projmatrix,
    const float* viewmatrix,
    int W, int H,
    Mat3& T,
    Vec3& normal
) {
    Mat3 R = quat_to_rotmat(rot[0], rot[1], rot[2], rot[3]);
    // L = R * diag(mod*sx, mod*sy, 1.0)
    Vec3 L0 = {R.c[0].x * (mod * sx), R.c[0].y * (mod * sx), R.c[0].z * (mod * sx)};
    Vec3 L1 = {R.c[1].x * (mod * sy), R.c[1].y * (mod * sy), R.c[1].z * (mod * sy)};
    Vec3 L2 = R.c[2];

    // transpose(splat2world): 3 rows x 4 cols:
    // row 0 = (L0.x, L0.y, L0.z, 0)
    // row 1 = (L1.x, L1.y, L1.z, 0)
    // row 2 = (p_orig.x, p_orig.y, p_orig.z, 1)
    Vec4 sw_rows[3] = {
        {L0.x, L0.y, L0.z, 0.0f},
        {L1.x, L1.y, L1.z, 0.0f},
        {p_orig.x, p_orig.y, p_orig.z, 1.0f}
    };

    // world2ndc: columns are (projmatrix[0,4,8,12]), (1,5,9,13), (2,6,10,14), (3,7,11,15)
    // So M = transpose(splat2world) * world2ndc is 3 rows x 4 cols:
    // M[row][col] = dot(sw_rows[row], world2ndc.col[col])
    float M[3][4];
    for (int r = 0; r < 3; ++r) {
        for (int c = 0; c < 4; ++c) {
            M[r][c] = sw_rows[r].x * projmatrix[0 * 4 + c]
                    + sw_rows[r].y * projmatrix[1 * 4 + c]
                    + sw_rows[r].z * projmatrix[2 * 4 + c]
                    + sw_rows[r].w * projmatrix[3 * 4 + c];
        }
    }

    // ndc2pix: 3 cols x 4 rows:
    // col 0 = (W/2, 0, 0, (W-1)/2)
    // col 1 = (0, H/2, 0, (H-1)/2)
    // col 2 = (0, 0, 0, 1)
    // T = M * ndc2pix (3 rows x 3 cols), stored in glm Mat3 column-major T.c[col].(x,y,z) = row (0,1,2)
    float halfW = 0.5f * float(W);
    float halfWm1 = 0.5f * float(W - 1);
    float halfH = 0.5f * float(H);
    float halfHm1 = 0.5f * float(H - 1);

    T.c[0] = {M[0][0] * halfW + M[0][3] * halfWm1,
              M[1][0] * halfW + M[1][3] * halfWm1,
              M[2][0] * halfW + M[2][3] * halfWm1};
    T.c[1] = {M[0][1] * halfH + M[0][3] * halfHm1,
              M[1][1] * halfH + M[1][3] * halfHm1,
              M[2][1] * halfH + M[2][3] * halfHm1};
    T.c[2] = {M[0][3], M[1][3], M[2][3]};

    normal = transformVec4x3(L2, viewmatrix);
}

inline bool compute_aabb(const Mat3& T, float cutoff, Vec2& point_image, Vec2& extent) {
    Vec3 t = {cutoff * cutoff, cutoff * cutoff, -1.0f};
    Vec3 T2sq = {T.c[2].x * T.c[2].x, T.c[2].y * T.c[2].y, T.c[2].z * T.c[2].z};
    float d = dot3(t, T2sq);
    if (d == 0.0f) return false;
    Vec3 f = {t.x / d, t.y / d, t.z / d};

    Vec3 T0T2 = {T.c[0].x * T.c[2].x, T.c[0].y * T.c[2].y, T.c[0].z * T.c[2].z};
    Vec3 T1T2 = {T.c[1].x * T.c[2].x, T.c[1].y * T.c[2].y, T.c[1].z * T.c[2].z};
    Vec2 p = {dot3(f, T0T2), dot3(f, T1T2)};

    Vec3 T0sq = {T.c[0].x * T.c[0].x, T.c[0].y * T.c[0].y, T.c[0].z * T.c[0].z};
    Vec3 T1sq = {T.c[1].x * T.c[1].x, T.c[1].y * T.c[1].y, T.c[1].z * T.c[1].z};
    float h0x = p.x * p.x - dot3(f, T0sq);
    float h0y = p.y * p.y - dot3(f, T1sq);
    extent.x = std::sqrt(h0x > 1e-4f ? h0x : 1e-4f);
    extent.y = std::sqrt(h0y > 1e-4f ? h0y : 1e-4f);
    point_image = p;
    return true;
}

inline Vec3 computeColorFromSH(
    int idx, int deg, int max_coeffs,
    const Vec3& pos, const Vec3& campos,
    const float* shs
) {
    Vec3 dir = {pos.x - campos.x, pos.y - campos.y, pos.z - campos.z};
    float len = std::sqrt(dot3(dir, dir));
    dir.x /= len; dir.y /= len; dir.z /= len;

    const float* sh = shs + idx * max_coeffs * 3;
    float r = SH_C0 * sh[0];
    float g = SH_C0 * sh[1];
    float b = SH_C0 * sh[2];

    if (deg > 0) {
        float x = dir.x, y = dir.y, z = dir.z;
        r = r - SH_C1 * y * sh[3] + SH_C1 * z * sh[6] - SH_C1 * x * sh[9];
        g = g - SH_C1 * y * sh[4] + SH_C1 * z * sh[7] - SH_C1 * x * sh[10];
        b = b - SH_C1 * y * sh[5] + SH_C1 * z * sh[8] - SH_C1 * x * sh[11];

        if (deg > 1) {
            float xx = x * x, yy = y * y, zz = z * z;
            float xy = x * y, yz = y * z, xz = x * z;
            float c0 = SH_C2[0] * xy;
            float c1 = SH_C2[1] * yz;
            float c2 = SH_C2[2] * (2.0f * zz - xx - yy);
            float c3 = SH_C2[3] * xz;
            float c4 = SH_C2[4] * (xx - yy);
            r += c0 * sh[12] + c1 * sh[15] + c2 * sh[18] + c3 * sh[21] + c4 * sh[24];
            g += c0 * sh[13] + c1 * sh[16] + c2 * sh[19] + c3 * sh[22] + c4 * sh[25];
            b += c0 * sh[14] + c1 * sh[17] + c2 * sh[20] + c3 * sh[23] + c4 * sh[26];

            if (deg > 2) {
                float d0 = SH_C3[0] * y * (3.0f * xx - yy);
                float d1 = SH_C3[1] * xy * z;
                float d2 = SH_C3[2] * y * (4.0f * zz - xx - yy);
                float d3 = SH_C3[3] * z * (2.0f * zz - 3.0f * xx - 3.0f * yy);
                float d4 = SH_C3[4] * x * (4.0f * zz - xx - yy);
                float d5 = SH_C3[5] * z * (xx - yy);
                float d6 = SH_C3[6] * x * (xx - 3.0f * yy);
                r += d0 * sh[27] + d1 * sh[30] + d2 * sh[33] + d3 * sh[36] + d4 * sh[39] + d5 * sh[42] + d6 * sh[45];
                g += d0 * sh[28] + d1 * sh[31] + d2 * sh[34] + d3 * sh[37] + d4 * sh[40] + d5 * sh[43] + d6 * sh[46];
                b += d0 * sh[29] + d1 * sh[32] + d2 * sh[35] + d3 * sh[38] + d4 * sh[41] + d5 * sh[44] + d6 * sh[47];
            }
        }
    }
    r += 0.5f; g += 0.5f; b += 0.5f;
    return {r > 0.0f ? r : 0.0f, g > 0.0f ? g : 0.0f, b > 0.0f ? b : 0.0f};
}

struct PreprocGaussian {
    uint8_t valid;
    int32_t rect_min_x, rect_min_y, rect_max_x, rect_max_y;
    uint32_t depth_bits;
    Vec2 xy;
    Vec3 Tu, Tv, Tw;
    Vec3 rgb;
    float opa;
};

struct TileEntry {
    uint32_t depth_bits;
    int32_t idx;
};

}  // namespace

extern "C" int render_2dgs_cpu(
    int P,
    int sh_degree,
    int max_coeffs,
    int W,
    int H,
    const float* means3D,       // (P, 3)
    const float* scales,        // (P, 2)
    float scale_modifier,
    const float* rotations,     // (P, 4)
    const float* opacities,     // (P,)
    const float* shs,           // (P, max_coeffs, 3) or nullptr
    const float* colors_precomp,// (P, 3) or nullptr
    const float* viewmatrix,    // (16,) row-major world_view_transform
    const float* projmatrix,    // (16,) row-major full_proj_transform
    const float* campos,        // (3,)
    const float* bg_color,      // (3,)
    float* out_rgb,             // (3, H, W)
    float* out_alpha,           // (H, W)
    int32_t* out_n_eff,         // (H, W)
    int32_t* out_n_tile         // (H, W)
) {
    const int grid_x = (W + BLOCK_X - 1) / BLOCK_X;
    const int grid_y = (H + BLOCK_Y - 1) / BLOCK_Y;
    const int num_tiles = grid_x * grid_y;
    const Vec3 cam_pos = {campos[0], campos[1], campos[2]};

    std::vector<PreprocGaussian> prep(P);

#pragma omp parallel for schedule(static)
    for (int idx = 0; idx < P; ++idx) {
        PreprocGaussian g;
        g.valid = 0;
        const Vec3 p_orig = {means3D[3 * idx + 0], means3D[3 * idx + 1], means3D[3 * idx + 2]};
        const Vec3 p_view = transformPoint4x3(p_orig, viewmatrix);
        if (p_view.z <= NEAR_N) {
            prep[idx] = g;
            continue;
        }

        Mat3 T;
        Vec3 normal;
        compute_transmat(
            p_orig,
            scales[2 * idx + 0], scales[2 * idx + 1],
            scale_modifier,
            rotations + 4 * idx,
            projmatrix, viewmatrix, W, H,
            T, normal
        );

        // DUAL_VISIABLE == 1
        float cos_val = -(p_view.x * normal.x + p_view.y * normal.y + p_view.z * normal.z);
        if (cos_val == 0.0f) {
            prep[idx] = g;
            continue;
        }

        Vec2 point_image, extent;
        if (!compute_aabb(T, CUTOFF, point_image, extent)) {
            prep[idx] = g;
            continue;
        }

        float max_ext = extent.x > extent.y ? extent.x : extent.y;
        float filt_min = CUTOFF * FILTER_SIZE;
        if (filt_min > max_ext) max_ext = filt_min;
        int radius = static_cast<int>(std::ceil(max_ext));

        int rmin_x = std::min(grid_x, std::max(0, static_cast<int>((point_image.x - radius) / BLOCK_X)));
        int rmin_y = std::min(grid_y, std::max(0, static_cast<int>((point_image.y - radius) / BLOCK_Y)));
        int rmax_x = std::min(grid_x, std::max(0, static_cast<int>((point_image.x + radius + BLOCK_X - 1) / BLOCK_X)));
        int rmax_y = std::min(grid_y, std::max(0, static_cast<int>((point_image.y + radius + BLOCK_Y - 1) / BLOCK_Y)));
        if ((rmax_x - rmin_x) * (rmax_y - rmin_y) == 0) {
            prep[idx] = g;
            continue;
        }

        Vec3 rgb;
        if (colors_precomp != nullptr) {
            rgb = {colors_precomp[3 * idx + 0], colors_precomp[3 * idx + 1], colors_precomp[3 * idx + 2]};
        } else {
            rgb = computeColorFromSH(idx, sh_degree, max_coeffs, p_orig, cam_pos, shs);
        }

        uint32_t d_bits = 0;
        std::memcpy(&d_bits, &p_view.z, sizeof(uint32_t));

        g.valid = 1;
        g.rect_min_x = rmin_x;
        g.rect_min_y = rmin_y;
        g.rect_max_x = rmax_x;
        g.rect_max_y = rmax_y;
        g.depth_bits = d_bits;
        g.xy = point_image;
        g.Tu = T.c[0];
        g.Tv = T.c[1];
        g.Tw = T.c[2];
        g.rgb = rgb;
        g.opa = opacities[idx];
        prep[idx] = g;
    }

    std::vector<std::vector<TileEntry>> tile_lists(num_tiles);
    for (int idx = 0; idx < P; ++idx) {
        const PreprocGaussian& g = prep[idx];
        if (!g.valid) continue;
        for (int ty = g.rect_min_y; ty < g.rect_max_y; ++ty) {
            for (int tx = g.rect_min_x; tx < g.rect_max_x; ++tx) {
                tile_lists[ty * grid_x + tx].push_back({g.depth_bits, idx});
            }
        }
    }

    const int HW = H * W;
    const float bg0 = bg_color[0], bg1 = bg_color[1], bg2 = bg_color[2];

#pragma omp parallel for schedule(dynamic, 1)
    for (int tid = 0; tid < num_tiles; ++tid) {
        auto& entries = tile_lists[tid];
        std::sort(entries.begin(), entries.end(), [](const TileEntry& a, const TileEntry& b) {
            if (a.depth_bits != b.depth_bits) return a.depth_bits < b.depth_bits;
            return a.idx < b.idx;
        });

        const int tx = tid % grid_x;
        const int ty = tid / grid_x;
        const int x0 = tx * BLOCK_X;
        const int y0 = ty * BLOCK_Y;
        const int x1 = std::min(x0 + BLOCK_X, W);
        const int y1 = std::min(y0 + BLOCK_Y, H);
        const int n_entries = static_cast<int>(entries.size());

        for (int py = y0; py < y1; ++py) {
            for (int px = x0; px < x1; ++px) {
                const float pixf_x = static_cast<float>(px);
                const float pixf_y = static_cast<float>(py);
                float T_cur = 1.0f;
                float C0 = 0.0f, C1 = 0.0f, C2 = 0.0f;
                int32_t n_eff = 0;

                for (int e = 0; e < n_entries; ++e) {
                    const PreprocGaussian& g = prep[entries[e].idx];
                    const Vec3 k = {
                        pixf_x * g.Tw.x - g.Tu.x,
                        pixf_x * g.Tw.y - g.Tu.y,
                        pixf_x * g.Tw.z - g.Tu.z
                    };
                    const Vec3 l = {
                        pixf_y * g.Tw.x - g.Tv.x,
                        pixf_y * g.Tw.y - g.Tv.y,
                        pixf_y * g.Tw.z - g.Tv.z
                    };
                    const Vec3 p = cross3(k, l);
                    if (p.z == 0.0f) continue;

                    const float sx = p.x / p.z;
                    const float sy = p.y / p.z;
                    const float rho3d = sx * sx + sy * sy;
                    const float dx = g.xy.x - pixf_x;
                    const float dy = g.xy.y - pixf_y;
                    const float rho2d = FILTER_INV_SQ * (dx * dx + dy * dy);
                    const float rho = rho3d < rho2d ? rho3d : rho2d;

                    const float depth = sx * g.Tw.x + sy * g.Tw.y + g.Tw.z;
                    if (depth < NEAR_N) continue;

                    const float power = -0.5f * rho;
                    if (power > 0.0f) continue;

                    float alpha = g.opa * std::exp(power);
                    if (alpha > ALPHA_MAX) alpha = ALPHA_MAX;
                    if (alpha < ALPHA_MIN) continue;

                    ++n_eff;
                    const float test_T = T_cur * (1.0f - alpha);
                    if (test_T < TRANS_STOP) {
                        break;
                    }
                    const float w = alpha * T_cur;
                    C0 += g.rgb.x * w;
                    C1 += g.rgb.y * w;
                    C2 += g.rgb.z * w;
                    T_cur = test_T;
                }

                const int pid = py * W + px;
                out_rgb[0 * HW + pid] = C0 + T_cur * bg0;
                out_rgb[1 * HW + pid] = C1 + T_cur * bg1;
                out_rgb[2 * HW + pid] = C2 + T_cur * bg2;
                out_alpha[pid] = 1.0f - T_cur;
                out_n_eff[pid] = n_eff;
                if (out_n_tile != nullptr) {
                    out_n_tile[pid] = n_entries;
                }
            }
        }
    }
    return 0;
}
