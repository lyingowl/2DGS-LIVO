// Standalone C++ unit test linking directly against compiled libvio.so and liblio.so in output/graduation/front_zero_r2/ws.
#include "vio.h"
#include "voxel_map.h"
#include "frame.h"
#include "feature.h"
#include "visual_point.h"
#include <cassert>
#include <cmath>
#include <iostream>
#include <limits>
#include <vector>

namespace {

std::vector<int> obsIds(const VisualPoint *pt) {
  std::vector<int> ids;
  for (const auto *f : pt->obs_) ids.push_back(f->id_);
  return ids;
}

VisualPoint *makePointWith30Obs(const V3D &pos, const SE3 &pose, const V2D &px, int base_id) {
  auto *pt = new VisualPoint(pos);
  pt->ref_patch = nullptr;
  for (int k = 0; k < 30; ++k) {
    float *patch = new float[64];
    std::fill(patch, patch + 64, 100.0f);
    auto *f = new Feature(pt, patch, px, V3D(0, 0, 1), pose, 0);
    f->id_ = base_id + k;
    f->score_ = static_cast<float>(k + 1);
    f->inv_expo_time_ = 1.0;
    pt->addFrameRef(f);
  }
  return pt;
}

void testQueryPredicatesAndCache() {
  VIOManager vio;
  vio.visual_submap = nullptr;
  vio.zero_gs_valid = true;
  vio.zero_gs_w = 20;
  vio.zero_gs_h = 20;
  vio.zero_gs_fx = 20.0;
  vio.zero_gs_fy = 20.0;
  vio.zero_gs_cx = 10.0;
  vio.zero_gs_cy = 10.0;
  vio.zero_gs_alpha_thr = 0.65;
  vio.zero_gs_depth_gap = 0.25;
  vio.zero_gs_edge_thr = 0.30;
  vio.zero_gs_max_depth_m = 25.0;
  vio.zero_gs_depth.assign(400, 4.30f);
  vio.zero_gs_alpha.assign(400, 0.90f);

  // Case 1: edge_thr=0.30 > gap=0.25 with d0=4.30 and neighbor d_min=4.05 -> d0-z=0.30 > 0.25, BUT d_min-z=0.05 <= 0.25 (MUST abstain!)
  vio.zero_gs_depth[9 * 20 + 9] = 4.05f;
  VIOManager::ZeroPriorFunnel fn1;
  assert(!vio.queryPriorConflict3D(V3D(0.0, 0.0, 4.00), &fn1));
  assert(fn1.cand == 1 && fn1.pass_c_alpha == 1 && fn1.pass_9_alpha == 1 && fn1.pass_edge == 1 && fn1.pass_gap == 0);

  // Same neighborhood, closer candidate z=3.70 -> d_min - z = 0.35 > 0.25 (MUST veto!)
  VIOManager::ZeroPriorFunnel fn2;
  assert(vio.queryPriorConflict3D(V3D(0.0, 0.0, 3.70), &fn2));
  assert(fn2.pass_gap == 1);

  // Case 2: max_depth_m = 25.0 and nonfinite guard (5m candidate against 40m or NaN must abstain)
  std::fill(vio.zero_gs_depth.begin(), vio.zero_gs_depth.end(), 40.0f);
  assert(!vio.queryPriorConflict3D(V3D(0.0, 0.0, 5.0), nullptr));
  std::fill(vio.zero_gs_depth.begin(), vio.zero_gs_depth.end(), 10.0f);
  vio.zero_gs_depth[11 * 20 + 11] = std::numeric_limits<float>::quiet_NaN();
  assert(!vio.queryPriorConflict3D(V3D(0.0, 0.0, 5.0), nullptr));

  // Case 3: cached Rcw/Pcw query pose vs shifted post-LIO pose straddling depth boundary
  std::fill(vio.zero_gs_depth.begin(), vio.zero_gs_depth.end(), 12.0f);
  // Pixels u < 10 have low alpha=0.2; pixels u >= 10 have high alpha=0.9
  for (int y = 0; y < 20; ++y)
    for (int x = 0; x < 10; ++x)
      vio.zero_gs_alpha[y * 20 + x] = 0.2f;
  V3D pt_w(0.8, 0.0, 8.0);  // at query pose (Identity), u = 20*0.8/8 + 10 = 12 -> opaque 12m -> conflict!
  vio.zero_gs_Rcw = M3D::Identity();
  vio.zero_gs_Pcw = V3D::Zero();
  SE3 T_post(M3D::Identity(), V3D(-1.6, 0.0, 0.0));  // shifted post-LIO projects u = 20*(-0.8)/8 + 10 = 8 -> transparent!
  assert(vio.queryPriorConflict3D(vio.zero_gs_Rcw * pt_w + vio.zero_gs_Pcw, nullptr));
  assert(!vio.queryPriorConflict3D(T_post * pt_w, nullptr));

  // Case 4: invalid clear prevents stale veto
  vio.zero_gs_valid = false;
  vio.zero_gs_depth.clear();
  vio.zero_gs_alpha.clear();
  assert(!vio.queryPriorConflict3D(vio.zero_gs_Rcw * pt_w + vio.zero_gs_Pcw, nullptr));
  std::cout << "PASS cpp_query_predicates_and_cache\n";
}

void testVioConditionalEviction() {
  vk::PinholeCamera cam(320, 240, 1.0, 300.0, 300.0, 160.0, 120.0);
  cv::Mat img(240, 320, CV_8UC1, cv::Scalar(100));
  FramePtr frm(new Frame(&cam, img));
  frm->id_ = 999;
  frm->T_f_w_ = SE3(M3D::Identity(), V3D::Zero());
  StatesGroup st;
  st.inv_expo_time = 1.0;

  VIOManager vio;
  vio.cam = &cam;
  vio.state = &st;
  vio.new_frame_ = std::move(frm);
  vio.width = 320;
  vio.height = 240;
  vio.patch_size = 8;
  vio.patch_size_half = 4;
  vio.patch_size_total = 64;
  vio.zero_vio_robust = true;
  vio.zero_vio_delta = 10.0;
  vio.visual_submap = new SubSparseMap();

  SE3 pose0(M3D::Identity(), V3D::Zero());
  // Point 0: add_flag = false (same pose, px distance = 0)
  auto *p0 = makePointWith30Obs(V3D(0.0, 0.0, 5.0), pose0, V2D(160.0, 120.0), 100);
  // Point 1: add_flag = true (moved pose) BUT high final_mse (img=100 vs warp=200 -> mse=10000 > 200) -> rejected!
  auto *p1 = makePointWith30Obs(V3D(0.0, 0.0, 5.0), pose0, V2D(50.0, 120.0), 200);
  // Point 2: add_flag = true, near border (u=319.5 -> out of bounds for getImagePatch) -> rejected!
  auto *p2 = makePointWith30Obs(V3D(2.658, 0.0, 5.0), pose0, V2D(200.0, 120.0), 300);
  // Point 3: add_flag = true, valid in-frame and zero mse -> MUST evict min score and append id=999!
  auto *p3 = makePointWith30Obs(V3D(0.0, 0.0, 5.0), pose0, V2D(50.0, 120.0), 400);

  vio.visual_submap->voxel_points = {p0, p1, p2, p3};
  vio.visual_submap->warp_patch = {
      std::vector<float>(64, 100.0f),
      std::vector<float>(64, 200.0f),
      std::vector<float>(64, 100.0f),
      std::vector<float>(64, 100.0f),
  };
  vio.visual_submap->inv_expo_list = {1.0, 1.0, 1.0, 1.0};
  vio.visual_submap->search_levels = {0, 0, 0, 0};
  vio.zero_prior_weights = {1.0, 1.0, 1.0, 1.0};
  vio.total_points = 4;
  vio.update_flag.assign(4, 0);

  auto ids0_before = obsIds(p0), ids1_before = obsIds(p1), ids2_before = obsIds(p2), ids3_before = obsIds(p3);
  vio.updateVisualMapPoints(img);

  assert(p0->obs_.size() == 30 && obsIds(p0) == ids0_before);
  assert(p1->obs_.size() == 30 && obsIds(p1) == ids1_before);
  assert(p2->obs_.size() == 30 && obsIds(p2) == ids2_before);
  assert(p3->obs_.size() == 30 && obsIds(p3) != ids3_before);
  assert(p3->obs_.front()->id_ == 999);
  assert(vio.update_flag[3] == 1 && vio.zero_map_skip == 2);
  delete p0; delete p1; delete p2; delete p3;
  std::cout << "PASS cpp_vio_conditional_eviction" << std::endl;
}

void testLioResetAndMatchedOnlyProtect() {
  VoxelMapConfig cfg;
  cfg.max_iterations_ = 2;
  cfg.max_layer_ = 1;
  cfg.max_voxel_size_ = 0.5;
  cfg.sigma_num_ = 3.0;
  cfg.layer_init_num_ = {5, 5, 5};
  cfg.max_points_num_ = 50;
  cfg.planner_threshold_ = 0.05;
  cfg.dept_err_ = 0.02;
  cfg.beam_err_ = 0.05;

  std::unordered_map<VOXEL_LOCATION, VoxelOctoTree *> vmap;
  // Build one mature static plane z = 5.25 dead-center in voxel (0, 0, 10) covering z in [5.0, 5.5)
  auto *octo = new VoxelOctoTree(1, 0, 5, 50, 0.05f);
  octo->layer_init_num_ = {5, 5, 5};
  octo->quater_length_ = 0.125f;
  octo->voxel_center_[0] = 0.25;
  octo->voxel_center_[1] = 0.25;
  octo->voxel_center_[2] = 5.25;
  octo->plane_ptr_->is_plane_ = true;
  octo->plane_ptr_->is_init_ = true;
  octo->plane_ptr_->normal_ = V3D(0.0, 0.0, 1.0);
  octo->plane_ptr_->center_ = V3D(0.25, 0.25, 5.25);
  octo->plane_ptr_->d_ = -5.25f;
  octo->plane_ptr_->radius_ = 1.0f;
  octo->plane_ptr_->points_size_ = 20;
  octo->plane_ptr_->plane_var_.setIdentity();
  octo->plane_ptr_->plane_var_ *= 1e-4;
  vmap[VOXEL_LOCATION(0, 0, 10)] = octo;

  VoxelMapManager lio(cfg, vmap);
  lio.extR_ = M3D::Identity();
  lio.extT_ = V3D::Zero();
  lio.zero_lio_robust = true;
  lio.zero_lio_cauchy_c = 3.5;
  lio.zero_lio_map_protect = true;
  lio.zero_lio_map_res_m = 0.15;

  // Step 1: nonempty iteration so zero_lio_eff_weight_sum > 0 (lateral offset 0.05m prevents sqrt(-eps) NaN)
  PointCloudXYZI::Ptr pc1(new PointCloudXYZI());
  PointType pt_on; pt_on.x = 0.30f; pt_on.y = 0.25f; pt_on.z = 5.26f;
  pc1->push_back(pt_on);
  lio.feats_down_body_ = pc1;
  lio.feats_down_size_ = 1;
  lio.pv_prior_veto_ = {0};
  StatesGroup prop;
  prop.cov.setIdentity();
  prop.cov *= 0.01;
  lio.state_ = prop;
  lio.StateEstimation(prop);
  assert(lio.zero_lio_eff_weight_sum > 0.5);

  // Step 2: zero-match iteration with 1 prior-vetoed point + 1 unmatched point in empty voxel
  PointCloudXYZI::Ptr pc2(new PointCloudXYZI());
  PointType pt_veto; pt_veto.x = 0.30f; pt_veto.y = 0.25f; pt_veto.z = 5.26f;
  PointType pt_unmatched; pt_unmatched.x = 0.30f; pt_unmatched.y = 0.25f; pt_unmatched.z = 50.0f;
  pc2->push_back(pt_veto);
  pc2->push_back(pt_unmatched);
  lio.feats_down_body_ = pc2;
  lio.feats_down_size_ = 2;
  lio.pv_prior_veto_ = {1, 0};
  StatesGroup prop2;
  prop2.cov.setIdentity();
  prop2.cov *= 0.01;
  lio.state_ = prop2;
  lio.StateEstimation(prop2);
  assert(lio.zero_lio_eff_weight_sum == 0.0 && lio.zero_lio_downw_frac == 0.0);
  assert(lio.pv_dynamic_mask_.size() == 2 && lio.pv_dynamic_mask_[0] == 1 && lio.pv_dynamic_mask_[1] == 0);

  // Step 3: post-EKF matched residual > 0.15 gets masked while <= 0.15 passes
  octo->plane_ptr_->plane_var_.setIdentity();
  octo->plane_ptr_->plane_var_ *= 0.25;  // widen sigma_num gate so outlier matches
  PointCloudXYZI::Ptr pc3(new PointCloudXYZI());
  PointType p_good; p_good.x = 0.30f; p_good.y = 0.25f; p_good.z = 5.27f;
  PointType p_tail; p_tail.x = 0.30f; p_tail.y = 0.25f; p_tail.z = 5.45f;
  pc3->push_back(p_good);
  pc3->push_back(p_tail);
  lio.feats_down_body_ = pc3;
  lio.feats_down_size_ = 2;
  lio.pv_prior_veto_.clear();
  StatesGroup prop3;
  prop3.cov.setIdentity();
  prop3.cov *= 0.001;  // keep prior tight so state_ stays near z=0 and tail keeps >0.15m residual
  lio.state_ = prop3;
  lio.StateEstimation(prop3);
  assert(lio.pv_dynamic_mask_[0] == 0 && lio.pv_dynamic_mask_[1] == 1);

  delete octo;
  std::cout << "PASS cpp_lio_reset_and_matched_protect" << std::endl;
}

}  // namespace

int main() {
  testQueryPredicatesAndCache();
  testVioConditionalEviction();
  testLioResetAndMatchedOnlyProtect();
  std::cout << "ALL_CPP_PREDICATES_OK\n";
  return 0;
}
