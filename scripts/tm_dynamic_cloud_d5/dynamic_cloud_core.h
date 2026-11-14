// SVC-D5 standalone dynamic-cloud core.
//
// This interface has no ROS, Eigen, PCL, torch or CUDA dependency.  The Python
// ROS node is only an orchestrator: it parses the LIO cloud, resolves/interpolates
// the IMU pose, computes the LiDAR sensor origin from the calibrated extrinsic,
// then calls this core with world-frame points.  Rays, sparse voxel/free-evidence
// updates, seeds, clustering and same-cell confirmation all happen here.
#ifndef TMR_DYNAMIC_CLOUD_CORE_H
#define TMR_DYNAMIC_CLOUD_CORE_H

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

typedef struct {
    double voxel_size;
    double roi_min;
    double roi_max;
    double free_window;
    int64_t free_min_scans;
    double endpoint_guard;
    double candidate_radius;
    int64_t candidate_min_points;
    int64_t confirm_hits;
    double confirm_window;
    double min_dt;
    double min_span;
    int64_t pause_frames;
    int64_t max_cells;
    double cell_ttl;
    int64_t max_rays_per_scan;  // <= 0 means no cap
} DcConfig;

// Read-only per-scan trace of one queried cell.  This is diagnostic only: it
// is filled by dc_process when a trace cell is armed and never influences the
// free/occupancy, seed, candidate, confirmation or eviction decisions.
typedef struct {
    int64_t present;              // cell exists in the map after this scan
    int32_t ix, iy, iz;
    int64_t seed;                 // seed evaluated in pass 1 this scan
    int64_t n_free_rays;          // free-ray visits in pass 2 this scan
    int64_t first_free_ray_index; // ordinal of the first visiting ray, -1 none
    int64_t n_occ_points;         // current-scan points in this cell
    int64_t first_occ_point_index;// input point index of the first one, -1 none
    int64_t candidate;            // candidate cluster this scan
    int64_t confirmed_before;     // confirmation flag before add_hit
    int64_t confirmed_after;      // confirmation flag after revocation/output
    int64_t hit_n_before;         // hit marks before add_hit this scan
    int64_t hit_n_after;          // hit marks after add_hit this scan
    int64_t free_n_after;         // free marks kept after this scan
    int64_t hit_n_final;          // hit marks kept after this scan
    int64_t occupied_this_scan;
    int64_t last_occ_scan;
    double last_occ;
    int64_t free_scan_ids[4];
    double free_ts[4];
    int64_t hit_scan_ids[8];
    double hit_ts[8];
} DcCellTrace;

typedef struct {
    int64_t n_input_points;
    int64_t n_roi_points;
    int64_t n_seeds;
    int64_t n_candidate_cells;
    int64_t n_confirmed_cells;
    int64_t n_candidate_points;
    int64_t n_confirmed_points;
    int64_t n_unknown_cells;
    int64_t n_revoked;
    int64_t n_revoked_frame;
    int64_t n_evicted;
    int64_t n_tracked_cells;
    int64_t n_occupied_cells;
    int64_t n_high_conf_free_cells;
    int64_t n_rays_cast;
    int64_t n_ray_cells;
    int64_t n_truncated_conf_pts;
    int64_t n_truncated_cand_pts;
    int64_t n_truncated_conf_cells;
    int64_t n_truncated_cand_cells;
    double ray_ms;
    double candidate_ms;
    double confirm_ms;
    double total_ms;
    double origin_x;
    double origin_y;
    double origin_z;
    double obs_time;
    int64_t scan_id;
} DcStats;

void *dc_create(const DcConfig *cfg);
void dc_destroy(void *handle);
void dc_reset(void *handle);

// Clear only dynamic candidate/confirmed votes.  Free-ray evidence, occupancy
// history and the cell LRU are kept, so cold-start warm-up can accumulate free
// space and then start candidate confirmation from new observations.
void dc_clear_dynamic(void *handle);

// Read-only diagnostics: arm one cell (voxel indices) and read the trace that
// the most recent dc_process produced for it.  Neither call changes detector
// state.  dc_trace_cell returns 1 when a trace is available, 0 otherwise.
void dc_set_trace_cell(void *handle, int32_t ix, int32_t iy, int32_t iz);
void dc_clear_trace_cell(void *handle);
int dc_trace_cell(void *handle, DcCellTrace *out);

// Returns 0 on success, negative on invalid arguments.
//
// `xyz` is world-frame float32 xyz, `n` points.  The caller passes the
// monotonically ordered original cloud receive time as `obs_time`; the
// confirmation/free windows use this time, never wall-clock time.
int dc_process(void *handle,
               const float *xyz, int64_t n,
               const double origin[3],
               double obs_time, int64_t scan_id,
               float *out_conf_pts, int64_t max_conf_pts, int64_t *n_conf_pts,
               float *out_cand_pts, int64_t max_cand_pts, int64_t *n_cand_pts,
               int32_t *out_conf_cells, int64_t max_conf_cells, int64_t *n_conf_cells,
               int32_t *out_cand_cells, int64_t max_cand_cells, int64_t *n_cand_cells,
               DcStats *stats);

#ifdef __cplusplus
}
#endif

#endif
