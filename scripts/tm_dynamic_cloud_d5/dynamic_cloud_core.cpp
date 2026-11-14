// SVC-D5 standalone dynamic-cloud core.
#include "dynamic_cloud_core.h"

#include <algorithm>
#include <chrono>
#include <cmath>
#include <cstdint>
#include <cstring>
#include <limits>
#include <list>
#include <queue>
#include <unordered_map>
#include <unordered_set>
#include <vector>

namespace {

constexpr int kFreeSlots = 4;
constexpr int kHitSlots = 8;
constexpr int64_t kKeyOffset = 1LL << 20;
constexpr int64_t kKeyMask = (1LL << 21) - 1;
constexpr int kMaxRayCellsPerRay = 512;
constexpr int64_t kLruBudgetPerFrame = 8192;

inline int64_t floor_div(double value, double size) {
    return static_cast<int64_t>(std::floor(value / size));
}

inline uint64_t pack_key(int32_t ix, int32_t iy, int32_t iz) {
    uint64_t x = static_cast<uint64_t>((static_cast<int64_t>(ix) + kKeyOffset) & kKeyMask);
    uint64_t y = static_cast<uint64_t>((static_cast<int64_t>(iy) + kKeyOffset) & kKeyMask);
    uint64_t z = static_cast<uint64_t>((static_cast<int64_t>(iz) + kKeyOffset) & kKeyMask);
    return x | (y << 21) | (z << 42);
}

inline void unpack_key(uint64_t key, int32_t &ix, int32_t &iy, int32_t &iz) {
    int64_t x = static_cast<int64_t>(key & kKeyMask);
    int64_t y = static_cast<int64_t>((key >> 21) & kKeyMask);
    int64_t z = static_cast<int64_t>((key >> 42) & kKeyMask);
    ix = static_cast<int32_t>(x - kKeyOffset);
    iy = static_cast<int32_t>(y - kKeyOffset);
    iz = static_cast<int32_t>(z - kKeyOffset);
}

struct FreeMark {
    int64_t scan_id = -1;
    double ts = -std::numeric_limits<double>::infinity();
};

struct HitMark {
    int64_t scan_id = -1;
    double ts = 0.0;
};

struct Cell {
    int32_t ix = 0, iy = 0, iz = 0;
    double last_seen = -std::numeric_limits<double>::infinity();
    double last_occ = -std::numeric_limits<double>::infinity();
    double occ_streak_start = -std::numeric_limits<double>::infinity();
    int64_t last_occ_scan = -1;
    double heap_ts = -1.0;
    FreeMark free_marks[kFreeSlots];
    int free_n = 0;
    HitMark hits[kHitSlots];
    int hit_n = 0;
    bool confirmed = false;
    double first_confirm = 0.0;
    int stable_count = 0;
    int64_t cand_gen = -1;
    int64_t occ_gen = -1;
    int64_t seed_gen = -1;
};

struct HeapEntry {
    double ts;
    uint64_t key;
};

struct HeapGreater {
    bool operator()(const HeapEntry &a, const HeapEntry &b) const {
        // std::priority_queue is a max-heap; invert for oldest-first.
        if (a.ts != b.ts) return a.ts > b.ts;
        return a.key > b.key;
    }
};

struct GridEntry {
    double x, y, z;
    int index;
};

struct RayCell {
    uint64_t key;
    int32_t ix, iy, iz;
};

class Core {
public:
    explicit Core(const DcConfig &cfg) : cfg_(cfg), gen_(0) {
        cells_.reserve(static_cast<size_t>(std::max<int64_t>(1024, cfg_.max_cells)));
    }

    void reset() {
        cells_.clear();
        heap_ = std::priority_queue<HeapEntry, std::vector<HeapEntry>, HeapGreater>();
        gen_ = 0;
        last_obs_ = -std::numeric_limits<double>::infinity();
        evicted_ = 0;
        total_revoked_ = 0;
    }

    void clear_dynamic() {
        for (auto &kv : cells_) {
            Cell &cell = kv.second;
            cell.confirmed = false;
            cell.first_confirm = 0.0;
            cell.stable_count = 0;
            cell.hit_n = 0;
            cell.cand_gen = -1;
            cell.seed_gen = -1;
        }
    }

    // ---- read-only query trace ------------------------------------------
    void set_trace_cell(int32_t ix, int32_t iy, int32_t iz) {
        trace_enabled_ = true;
        trace_ix_ = ix;
        trace_iy_ = iy;
        trace_iz_ = iz;
        trace_key_ = pack_key(ix, iy, iz);
    }

    void clear_trace_cell() {
        trace_enabled_ = false;
        trace_key_ = 0;
    }

    int get_trace(DcCellTrace *out) {
        if (!trace_enabled_ || out == nullptr) return 0;
        *out = trace_;
        return 1;
    }

    void reset_trace() {
        if (!trace_enabled_) return;
        trace_ = DcCellTrace();
        trace_.ix = trace_ix_;
        trace_.iy = trace_iy_;
        trace_.iz = trace_iz_;
        trace_.first_free_ray_index = -1;
        trace_.first_occ_point_index = -1;
        trace_.last_occ = -std::numeric_limits<double>::infinity();
        trace_.last_occ_scan = -1;
        for (int i = 0; i < kFreeSlots; ++i) {
            trace_.free_scan_ids[i] = -1;
            trace_.free_ts[i] = -std::numeric_limits<double>::infinity();
        }
        for (int i = 0; i < kHitSlots; ++i) {
            trace_.hit_scan_ids[i] = -1;
            trace_.hit_ts[i] = 0.0;
        }
    }

    int process(const float *xyz, int64_t n, const double origin[3],
                double obs_time, int64_t scan_id,
                float *out_conf_pts, int64_t max_conf_pts, int64_t *n_conf_pts,
                float *out_cand_pts, int64_t max_cand_pts, int64_t *n_cand_pts,
                int32_t *out_conf_cells, int64_t max_conf_cells, int64_t *n_conf_cells,
                int32_t *out_cand_cells, int64_t max_cand_cells, int64_t *n_cand_cells,
                DcStats *stats) {
        if (!xyz || n < 0 || !origin || !stats) return -1;
        const auto t_total0 = std::chrono::steady_clock::now();
        std::memset(stats, 0, sizeof(DcStats));
        stats->n_input_points = n;
        stats->origin_x = origin[0];
        stats->origin_y = origin[1];
        stats->origin_z = origin[2];
        stats->obs_time = obs_time;
        stats->scan_id = scan_id;
        *n_conf_pts = 0;
        *n_cand_pts = 0;
        *n_conf_cells = 0;
        *n_cand_cells = 0;
        if (!(obs_time > 0.0) || !std::isfinite(obs_time)) return -1;
        ++gen_;
        reset_trace();
        if (!(last_obs_ > -std::numeric_limits<double>::infinity()) || obs_time > last_obs_) {
            last_obs_ = obs_time;
        }

        const double vs = std::max(1e-4, cfg_.voxel_size);
        const double roi_min = std::max(0.0, cfg_.roi_min);
        const double roi_max = std::max(roi_min, cfg_.roi_max);
        const double guard = std::max(0.0, cfg_.endpoint_guard);
        const double cand_r = std::max(vs, cfg_.candidate_radius);
        const int64_t min_pts = std::max<int64_t>(1, cfg_.candidate_min_points);

        exploit_expired(obs_time, origin, roi_min, roi_max);

        // ---- pass 1: ROI filter, endpoint cells, historical-free seeds ----
        std::vector<uint64_t> point_key(static_cast<size_t>(n), 0);
        std::vector<uint8_t> in_roi(static_cast<size_t>(n), 0);
        std::unordered_map<uint64_t, std::vector<int>> occ_points;
        occ_points.reserve(static_cast<size_t>(std::min<int64_t>(n, 1 << 20)));
        std::vector<uint64_t> seed_keys;
        seed_keys.reserve(256);

        const auto t_ray0 = std::chrono::steady_clock::now();
        for (int64_t i = 0; i < n; ++i) {
            const double px = xyz[3 * i + 0];
            const double py = xyz[3 * i + 1];
            const double pz = xyz[3 * i + 2];
            if (!std::isfinite(px) || !std::isfinite(py) || !std::isfinite(pz)) continue;
            const double dx = px - origin[0], dy = py - origin[1], dz = pz - origin[2];
            const double d2 = dx * dx + dy * dy + dz * dz;
            const double d = std::sqrt(d2);
            if (!(d >= roi_min) || !(d <= roi_max)) continue;
            in_roi[static_cast<size_t>(i)] = 1;
            ++stats->n_roi_points;
            const int32_t ix = static_cast<int32_t>(floor_div(px, vs));
            const int32_t iy = static_cast<int32_t>(floor_div(py, vs));
            const int32_t iz = static_cast<int32_t>(floor_div(pz, vs));
            const uint64_t key = pack_key(ix, iy, iz);
            point_key[static_cast<size_t>(i)] = key;
            if (trace_enabled_ && key == trace_key_) trace_.seed = 1;
            Cell *cell = get_cell(key, ix, iy, iz);
            if (!cell) continue;
            occ_points[key].push_back(static_cast<int>(i));
            const double gap = cfg_.free_window;  // a short sampling gap is not a new streak
            const bool reentered = (cell->last_occ_scan < 0 ||
                                    obs_time - cell->last_occ > gap);
            const double streak_start = reentered ? obs_time : cell->occ_streak_start;
            // Seeds require high-confidence free history *before* this occupancy
            // streak and a young streak (a static surface's streak is old).
            if (cell->seed_gen != gen_ &&
                obs_time - streak_start <= cfg_.confirm_window + 1e-9 &&
                free_before(*cell, obs_time, streak_start)) {
                cell->seed_gen = gen_;
                cell->stable_count = 0;
                cell->last_seen = obs_time;
                touch(cell, key, obs_time);
                seed_keys.push_back(key);
            }
        }
        stats->n_seeds = static_cast<int64_t>(seed_keys.size());

        // ---- pass 2: free-ray evidence + current occupancy ----
        int64_t rays_cast = 0;
        int64_t ray_cells = 0;
        const int64_t n_roi = stats->n_roi_points;
        const int64_t ray_stride = (cfg_.max_rays_per_scan > 0 && n_roi > cfg_.max_rays_per_scan)
            ? (n_roi + cfg_.max_rays_per_scan - 1) / cfg_.max_rays_per_scan : 1;
        int64_t roi_seen = 0;
        for (int64_t i = 0; i < n; ++i) {
            if (!in_roi[static_cast<size_t>(i)]) continue;
            if ((roi_seen++ % ray_stride) != 0) continue;
            const double px = xyz[3 * i + 0];
            const double py = xyz[3 * i + 1];
            const double pz = xyz[3 * i + 2];
            ++rays_cast;
            ray_cells += cast_free_ray(origin, px, py, pz, vs, roi_min, roi_max, guard,
                                       scan_id, obs_time, rays_cast - 1);
        }
        // Occupancy is written only after all seeds were evaluated.
        for (const auto &kv : occ_points) {
            int32_t ix, iy, iz;
            unpack_key(kv.first, ix, iy, iz);
            if (trace_enabled_ && kv.first == trace_key_) {
                trace_.n_occ_points = static_cast<int64_t>(kv.second.size());
                trace_.first_occ_point_index =
                    kv.second.empty() ? -1 : static_cast<int64_t>(kv.second.front());
                trace_.occupied_this_scan = 1;
            }
            Cell *cell = get_cell(kv.first, ix, iy, iz);
            if (!cell) continue;
            const double gap = cfg_.free_window;
            if (cell->last_occ_scan < 0 || obs_time - cell->last_occ > gap) {
                cell->occ_streak_start = obs_time;
            }
            cell->occ_gen = gen_;
            cell->last_occ = obs_time;
            cell->last_occ_scan = scan_id;
            cell->last_seen = obs_time;
            // A cell occupied in this scan is not free in this scan, even if
            // another ray grazed it.  Drop that same-scan free evidence.
            remove_free_scan(*cell, scan_id);
            touch(cell, kv.first, obs_time);
        }
        stats->n_rays_cast = rays_cast;
        stats->n_ray_cells = ray_cells;
        stats->n_occupied_cells = static_cast<int64_t>(occ_points.size());
        const auto t_ray1 = std::chrono::steady_clock::now();

        // ---- candidate clusters (current cloud only, 0.2 m grid) ----
        std::unordered_map<uint64_t, std::vector<int>> grid;
        grid.reserve(static_cast<size_t>(std::min<int64_t>(n, 1 << 20)));
        const double grid_size = std::max(vs, cand_r);
        for (int64_t i = 0; i < n; ++i) {
            if (!in_roi[static_cast<size_t>(i)]) continue;
            const int32_t gx = static_cast<int32_t>(floor_div(xyz[3 * i + 0], grid_size));
            const int32_t gy = static_cast<int32_t>(floor_div(xyz[3 * i + 1], grid_size));
            const int32_t gz = static_cast<int32_t>(floor_div(xyz[3 * i + 2], grid_size));
            grid[pack_key(gx, gy, gz)].push_back(static_cast<int>(i));
        }

        std::vector<uint8_t> cand_point(static_cast<size_t>(n), 0);
        std::vector<uint64_t> cand_keys;
        cand_keys.reserve(seed_keys.size());
        const double cand_r2 = cand_r * cand_r;
        std::vector<int> near_idx;
        near_idx.reserve(64);
        for (uint64_t key : seed_keys) {
            int32_t six, siy, siz;
            unpack_key(key, six, siy, siz);
            near_idx.clear();
            // Gather unique points within cand_r of the first current point in
            // the seed cell (all seed-cell points are within one voxel).
            auto occ_it = occ_points.find(key);
            if (occ_it == occ_points.end() || occ_it->second.empty()) continue;
            const int base = occ_it->second.front();
            const double bx = xyz[3 * base + 0];
            const double by = xyz[3 * base + 1];
            const double bz = xyz[3 * base + 2];
            const int32_t gx = static_cast<int32_t>(floor_div(bx, grid_size));
            const int32_t gy = static_cast<int32_t>(floor_div(by, grid_size));
            const int32_t gz = static_cast<int32_t>(floor_div(bz, grid_size));
            for (int ox = -1; ox <= 1; ++ox) {
                for (int oy = -1; oy <= 1; ++oy) {
                    for (int oz = -1; oz <= 1; ++oz) {
                        auto git = grid.find(pack_key(gx + ox, gy + oy, gz + oz));
                        if (git == grid.end()) continue;
                        for (int idx : git->second) {
                            const double dx = xyz[3 * idx + 0] - bx;
                            const double dy = xyz[3 * idx + 1] - by;
                            const double dz = xyz[3 * idx + 2] - bz;
                            if (dx * dx + dy * dy + dz * dz <= cand_r2) near_idx.push_back(idx);
                        }
                    }
                }
            }
            std::sort(near_idx.begin(), near_idx.end());
            near_idx.erase(std::unique(near_idx.begin(), near_idx.end()), near_idx.end());
            if (static_cast<int64_t>(near_idx.size()) < min_pts) continue;
            cand_keys.push_back(key);
            for (int idx : near_idx) cand_point[static_cast<size_t>(idx)] = 1;
        }
        stats->n_candidate_cells = static_cast<int64_t>(cand_keys.size());
        const auto t_cand1 = std::chrono::steady_clock::now();

        // ---- same-cell confirmation, pause revocation, output packing ----
        for (uint64_t key : cand_keys) {
            int32_t ix, iy, iz;
            unpack_key(key, ix, iy, iz);
            Cell *cell = get_cell(key, ix, iy, iz);
            if (!cell) continue;
            cell->cand_gen = gen_;
            cell->stable_count = 0;
            if (trace_enabled_ && key == trace_key_) {
                trace_.candidate = 1;
                trace_.hit_n_before = static_cast<int64_t>(cell->hit_n);
                trace_.confirmed_before = cell->confirmed ? 1 : 0;
            }
            add_hit(*cell, scan_id, obs_time);
            if (trace_enabled_ && key == trace_key_) {
                trace_.hit_n_after = static_cast<int64_t>(cell->hit_n);
                trace_.confirmed_after = cell->confirmed ? 1 : 0;
            }
        }
        int64_t confirmed_cells = 0;
        int64_t cand_pts = 0;
        int64_t conf_pts = 0;
        for (const auto &kv : occ_points) {
            Cell *cell = find_cell(kv.first);
            if (!cell) continue;
            const bool trace_here = trace_enabled_ && kv.first == trace_key_;
            const bool is_cand = cell->cand_gen == gen_;
            if (cell->confirmed) {
                if (!is_cand) {
                    ++cell->stable_count;
                    if (cell->stable_count >= std::max<int64_t>(1, cfg_.pause_frames)) {
                        cell->confirmed = false;
                        cell->hit_n = 0;
                        cell->stable_count = 0;
                        ++stats->n_revoked_frame;
                        ++total_revoked_;
                    }
                }
                // A confirmed cell with no hits inside the window is no longer
                // supported; drop it rather than keep a historical label.
                if (cell->confirmed && !hits_supported(*cell, obs_time)) {
                    cell->confirmed = false;
                    cell->hit_n = 0;
                    ++stats->n_revoked_frame;
                    ++total_revoked_;
                }
            }
            if (trace_here) {
                trace_.confirmed_after = cell->confirmed ? 1 : 0;
                trace_.hit_n_final = static_cast<int64_t>(cell->hit_n);
            }
            if (cell->confirmed) {
                ++confirmed_cells;
                if (out_conf_cells && *n_conf_cells < max_conf_cells) {
                    out_conf_cells[3 * (*n_conf_cells) + 0] = cell->ix;
                    out_conf_cells[3 * (*n_conf_cells) + 1] = cell->iy;
                    out_conf_cells[3 * (*n_conf_cells) + 2] = cell->iz;
                    ++(*n_conf_cells);
                } else {
                    ++stats->n_truncated_conf_cells;
                }
                for (int idx : kv.second) {
                    if (out_conf_pts && conf_pts < max_conf_pts) {
                        out_conf_pts[3 * conf_pts + 0] = xyz[3 * idx + 0];
                        out_conf_pts[3 * conf_pts + 1] = xyz[3 * idx + 1];
                        out_conf_pts[3 * conf_pts + 2] = xyz[3 * idx + 2];
                        ++conf_pts;
                    } else {
                        ++stats->n_truncated_conf_pts;
                    }
                }
            }
        }
        for (uint64_t key : cand_keys) {
            Cell *cell = find_cell(key);
            if (!cell) continue;
            if (out_cand_cells && *n_cand_cells < max_cand_cells) {
                out_cand_cells[3 * (*n_cand_cells) + 0] = cell->ix;
                out_cand_cells[3 * (*n_cand_cells) + 1] = cell->iy;
                out_cand_cells[3 * (*n_cand_cells) + 2] = cell->iz;
                ++(*n_cand_cells);
            } else {
                ++stats->n_truncated_cand_cells;
            }
        }
        for (int64_t i = 0; i < n; ++i) {
            if (!cand_point[static_cast<size_t>(i)]) continue;
            if (out_cand_pts && cand_pts < max_cand_pts) {
                out_cand_pts[3 * cand_pts + 0] = xyz[3 * i + 0];
                out_cand_pts[3 * cand_pts + 1] = xyz[3 * i + 1];
                out_cand_pts[3 * cand_pts + 2] = xyz[3 * i + 2];
                ++cand_pts;
            } else {
                ++stats->n_truncated_cand_pts;
            }
        }
        stats->n_confirmed_cells = confirmed_cells;
        stats->n_confirmed_points = conf_pts;
        stats->n_candidate_points = cand_pts;

        // Fill the post-scan marks of the queried cell (if it still exists).
        if (trace_enabled_) {
            Cell *traced = find_cell(trace_key_);
            if (traced != nullptr) {
                trace_.present = 1;
                trace_.free_n_after = static_cast<int64_t>(traced->free_n);
                trace_.hit_n_final = static_cast<int64_t>(traced->hit_n);
                trace_.last_occ_scan = traced->last_occ_scan;
                trace_.last_occ = traced->last_occ;
                for (int i = 0; i < kFreeSlots && i < traced->free_n; ++i) {
                    trace_.free_scan_ids[i] = traced->free_marks[i].scan_id;
                    trace_.free_ts[i] = traced->free_marks[i].ts;
                }
                for (int i = 0; i < kHitSlots && i < traced->hit_n; ++i) {
                    trace_.hit_scan_ids[i] = traced->hits[i].scan_id;
                    trace_.hit_ts[i] = traced->hits[i].ts;
                }
            }
        }

        // Full-map free-history counting was removed from the per-frame path:
        // it is diagnostic only and dominated the CPU budget at 300k cells.
        stats->n_high_conf_free_cells = -1;
        stats->n_tracked_cells = static_cast<int64_t>(cells_.size());
        stats->n_evicted = evicted_;
        stats->n_revoked = total_revoked_;
        const auto t_conf1 = std::chrono::steady_clock::now();

        *(n_conf_pts) = conf_pts;
        *(n_cand_pts) = cand_pts;
        stats->ray_ms = std::chrono::duration<double, std::milli>(t_ray1 - t_ray0).count();
        stats->candidate_ms = std::chrono::duration<double, std::milli>(t_cand1 - t_ray1).count();
        stats->confirm_ms = std::chrono::duration<double, std::milli>(t_conf1 - t_cand1).count();
        stats->total_ms = std::chrono::duration<double, std::milli>(
                              std::chrono::steady_clock::now() - t_total0)
                              .count();
        // Candidate cell count is the output count, not the (possibly
        // truncated) buffer count.
        if (*n_cand_cells < static_cast<int64_t>(cand_keys.size())) {
            stats->n_truncated_cand_cells +=
                static_cast<int64_t>(cand_keys.size()) - *n_cand_cells;
        }
        stats->n_candidate_cells = static_cast<int64_t>(cand_keys.size());
        stats->n_unknown_cells = std::max<int64_t>(
            0, stats->n_candidate_cells - stats->n_confirmed_cells);
        return 0;
    }

private:
    Cell *get_cell(uint64_t key, int32_t ix, int32_t iy, int32_t iz) {
        auto it = cells_.find(key);
        if (it != cells_.end()) return &it->second;
        if (static_cast<int64_t>(cells_.size()) >= std::max<int64_t>(1, cfg_.max_cells)) {
            evict_one();
        }
        Cell cell;
        cell.ix = ix;
        cell.iy = iy;
        cell.iz = iz;
        auto res = cells_.emplace(key, std::move(cell));
        heap_.push({last_obs_, key});
        res.first->second.heap_ts = last_obs_;
        return &res.first->second;
    }

    Cell *find_cell(uint64_t key) {
        auto it = cells_.find(key);
        return it == cells_.end() ? nullptr : &it->second;
    }

    void touch(Cell *cell, uint64_t key, double now) {
        cell->last_seen = now;
        if (cell->heap_ts < 0.0 || now - cell->heap_ts > 0.5) {
            heap_.push({now, key});
            cell->heap_ts = now;
        }
    }

    void evict_one() {
        while (!heap_.empty()) {
            HeapEntry entry = heap_.top();
            heap_.pop();
            auto it = cells_.find(entry.key);
            if (it == cells_.end()) continue;
            Cell &cell = it->second;
            if (cell.last_seen > entry.ts + 1e-9) continue;  // stale heap entry
            cells_.erase(it);
            ++evicted_;
            return;
        }
        if (!cells_.empty()) {
            cells_.erase(cells_.begin());
            ++evicted_;
        }
    }

    void exploit_expired(double now, const double origin[3], double roi_min, double roi_max) {
        int64_t budget = kLruBudgetPerFrame;
        while (budget-- > 0 && !heap_.empty()) {
            HeapEntry entry = heap_.top();
            const bool over_cap = static_cast<int64_t>(cells_.size()) > cfg_.max_cells;
            const bool expired = entry.ts < now - std::max(0.0, cfg_.cell_ttl);
            if (!over_cap && !expired) break;
            heap_.pop();
            auto it = cells_.find(entry.key);
            if (it == cells_.end()) continue;
            Cell &cell = it->second;
            if (cell.last_seen > entry.ts + 1e-9) continue;
            if (!over_cap && cell.last_seen >= now - cfg_.cell_ttl &&
                cell_inside_roi(cell, origin, roi_min, roi_max, cfg_.voxel_size)) {
                continue;
            }
            cells_.erase(it);
            ++evicted_;
        }
    }

    static bool cell_inside_roi(const Cell &cell, const double origin[3],
                                double roi_min, double roi_max, double voxel_size) {
        const double cx = (static_cast<double>(cell.ix) + 0.5) * voxel_size;
        const double cy = (static_cast<double>(cell.iy) + 0.5) * voxel_size;
        const double cz = (static_cast<double>(cell.iz) + 0.5) * voxel_size;
        const double dx = cx - origin[0], dy = cy - origin[1], dz = cz - origin[2];
        const double d = std::sqrt(dx * dx + dy * dy + dz * dz);
        return d >= roi_min - 1.0 && d <= roi_max + 2.0;
    }

    bool free_before(const Cell &cell, double now, double cutoff) const {
        // High-confidence free history that predates the current occupancy
        // streak.  Free rays from the same scan that also occupies the cell are
        // removed in pass 2, so static surfaces never become seeds.
        int count = 0;
        for (int i = 0; i < cell.free_n; ++i) {
            const FreeMark &m = cell.free_marks[i];
            if (m.scan_id < 0) continue;
            if (m.ts >= cutoff - 1e-9) continue;
            if (now - m.ts > cfg_.free_window + 1e-9) continue;
            ++count;
        }
        return count >= std::max<int64_t>(1, cfg_.free_min_scans);
    }

    static void remove_free_scan(Cell &cell, int64_t scan_id) {
        int keep = 0;
        for (int i = 0; i < cell.free_n; ++i) {
            if (cell.free_marks[i].scan_id == scan_id) continue;
            cell.free_marks[keep++] = cell.free_marks[i];
        }
        cell.free_n = keep;
    }

    void add_free(Cell *cell, int64_t scan_id, double ts) {
        for (int i = 0; i < cell->free_n; ++i) {
            if (cell->free_marks[i].scan_id == scan_id) {
                if (ts > cell->free_marks[i].ts) cell->free_marks[i].ts = ts;
                return;
            }
        }
        if (cell->free_n < kFreeSlots) {
            cell->free_marks[cell->free_n++] = {scan_id, ts};
            return;
        }
        int oldest = 0;
        for (int i = 1; i < cell->free_n; ++i) {
            if (cell->free_marks[i].ts < cell->free_marks[oldest].ts) oldest = i;
        }
        cell->free_marks[oldest] = {scan_id, ts};
    }

    void add_hit(Cell &cell, int64_t scan_id, double now) {
        // A repeated source scan never adds a hit.
        for (int i = 0; i < cell.hit_n; ++i) {
            if (cell.hits[i].scan_id == scan_id) return;
        }
        // Drop observations outside the .5 s window and enforce min_dt.
        int keep = 0;
        for (int i = 0; i < cell.hit_n; ++i) {
            if (now - cell.hits[i].ts <= cfg_.confirm_window + 1e-9) {
                cell.hits[keep++] = cell.hits[i];
            }
        }
        cell.hit_n = keep;
        if (cell.hit_n > 0 && now - cell.hits[cell.hit_n - 1].ts < cfg_.min_dt) return;
        if (cell.hit_n >= kHitSlots) {
            for (int i = 1; i < cell.hit_n; ++i) cell.hits[i - 1] = cell.hits[i];
            --cell.hit_n;
        }
        cell.hits[cell.hit_n++] = {scan_id, now};
        if (cell.hit_n >= cfg_.confirm_hits) {
            const double span = cell.hits[cell.hit_n - 1].ts - cell.hits[0].ts;
            if (span + 1e-9 >= cfg_.min_span && !cell.confirmed) {
                cell.confirmed = true;
                cell.first_confirm = now;
                cell.stable_count = 0;
            }
        }
    }

    bool hits_supported(const Cell &cell, double now) const {
        int count = 0;
        for (int i = 0; i < cell.hit_n; ++i) {
            if (now - cell.hits[i].ts <= cfg_.confirm_window + 1e-9) ++count;
        }
        return count >= std::max<int64_t>(1, cfg_.confirm_hits);
    }

    int64_t cast_free_ray(const double origin[3], double px, double py, double pz,
                          double vs, double roi_min, double roi_max, double guard,
                          int64_t scan_id, double ts, int64_t ray_index) {
        const double dx = px - origin[0], dy = py - origin[1], dz = pz - origin[2];
        const double dist = std::sqrt(dx * dx + dy * dy + dz * dz);
        if (!(dist > guard) || dist <= 0.0) return 0;
        const double t_end = 1.0 - guard / dist;
        if (t_end <= 0.0) return 0;

        int32_t ix = static_cast<int32_t>(floor_div(origin[0], vs));
        int32_t iy = static_cast<int32_t>(floor_div(origin[1], vs));
        int32_t iz = static_cast<int32_t>(floor_div(origin[2], vs));
        const int step_x = dx > 0 ? 1 : (dx < 0 ? -1 : 0);
        const int step_y = dy > 0 ? 1 : (dy < 0 ? -1 : 0);
        const int step_z = dz > 0 ? 1 : (dz < 0 ? -1 : 0);
        const double inf = std::numeric_limits<double>::infinity();
        double tmax_x = inf, tmax_y = inf, tmax_z = inf;
        double tdelta_x = inf, tdelta_y = inf, tdelta_z = inf;
        if (step_x != 0) {
            const double boundary = (static_cast<double>(ix) + (step_x > 0 ? 1.0 : 0.0)) * vs;
            tmax_x = (boundary - origin[0]) / dx;
            tdelta_x = vs / std::fabs(dx);
        }
        if (step_y != 0) {
            const double boundary = (static_cast<double>(iy) + (step_y > 0 ? 1.0 : 0.0)) * vs;
            tmax_y = (boundary - origin[1]) / dy;
            tdelta_y = vs / std::fabs(dy);
        }
        if (step_z != 0) {
            const double boundary = (static_cast<double>(iz) + (step_z > 0 ? 1.0 : 0.0)) * vs;
            tmax_z = (boundary - origin[2]) / dz;
            tdelta_z = vs / std::fabs(dz);
        }

        double t = 0.0;
        int cells = 0;
        while (t < t_end && cells < kMaxRayCellsPerRay) {
            const double d = t * dist;
            if (d >= roi_min && d <= roi_max) {
                const uint64_t key = pack_key(ix, iy, iz);
                if (trace_enabled_ && key == trace_key_) {
                    if (trace_.n_free_rays == 0) {
                        trace_.first_free_ray_index = ray_index;
                    }
                    ++trace_.n_free_rays;
                }
                Cell *cell = get_cell(key, ix, iy, iz);
                if (cell) {
                    add_free(cell, scan_id, ts);
                    cell->last_seen = ts;
                    if (ts - cell->heap_ts > 0.5 || cell->heap_ts < 0.0) {
                        heap_.push({ts, key});
                        cell->heap_ts = ts;
                    }
                }
            }
            ++cells;
            if (tmax_x <= tmax_y && tmax_x <= tmax_z) {
                ix += step_x;
                t = tmax_x;
                tmax_x += tdelta_x;
            } else if (tmax_y <= tmax_z) {
                iy += step_y;
                t = tmax_y;
                tmax_y += tdelta_y;
            } else {
                iz += step_z;
                t = tmax_z;
                tmax_z += tdelta_z;
            }
        }
        return cells;
    }

    DcConfig cfg_;
    std::unordered_map<uint64_t, Cell> cells_;
    std::priority_queue<HeapEntry, std::vector<HeapEntry>, HeapGreater> heap_;
    int64_t gen_;
    double last_obs_ = -std::numeric_limits<double>::infinity();
    int64_t evicted_ = 0;
    int64_t total_revoked_ = 0;
    bool trace_enabled_ = false;
    int32_t trace_ix_ = 0, trace_iy_ = 0, trace_iz_ = 0;
    uint64_t trace_key_ = 0;
    DcCellTrace trace_{};
};

}  // namespace

extern "C" {

void *dc_create(const DcConfig *cfg) {
    if (!cfg) return nullptr;
    return new Core(*cfg);
}

void dc_destroy(void *handle) {
    delete static_cast<Core *>(handle);
}

void dc_reset(void *handle) {
    if (handle) static_cast<Core *>(handle)->reset();
}

void dc_clear_dynamic(void *handle) {
    if (handle) static_cast<Core *>(handle)->clear_dynamic();
}

void dc_set_trace_cell(void *handle, int32_t ix, int32_t iy, int32_t iz) {
    if (handle) static_cast<Core *>(handle)->set_trace_cell(ix, iy, iz);
}

void dc_clear_trace_cell(void *handle) {
    if (handle) static_cast<Core *>(handle)->clear_trace_cell();
}

int dc_trace_cell(void *handle, DcCellTrace *out) {
    if (!handle) return 0;
    return static_cast<Core *>(handle)->get_trace(out);
}

int dc_process(void *handle,
               const float *xyz, int64_t n,
               const double origin[3],
               double obs_time, int64_t scan_id,
               float *out_conf_pts, int64_t max_conf_pts, int64_t *n_conf_pts,
               float *out_cand_pts, int64_t max_cand_pts, int64_t *n_cand_pts,
               int32_t *out_conf_cells, int64_t max_conf_cells, int64_t *n_conf_cells,
               int32_t *out_cand_cells, int64_t max_cand_cells, int64_t *n_cand_cells,
               DcStats *stats) {
    if (!handle) return -1;
    return static_cast<Core *>(handle)->process(
        xyz, n, origin, obs_time, scan_id,
        out_conf_pts, max_conf_pts, n_conf_pts,
        out_cand_pts, max_cand_pts, n_cand_pts,
        out_conf_cells, max_conf_cells, n_conf_cells,
        out_cand_cells, max_cand_cells, n_cand_cells, stats);
}

}  // extern "C"
