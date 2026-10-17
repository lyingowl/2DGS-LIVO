# KF-E fixed-40 asset preparation report

Date: 2026-10-22
Scope: CPU-only evaluation-asset preparation for KF-E
Frozen identity hash: `be3dda860071bbac29562d9cdf7c480e7c18d9c0e024bf22c00d4fda36254cb5`

## Verdict

- Frozen list: **40 / 40 identities**.
- RGB decoded and checked: **40 / 40**.
- Pose + intrinsics assets available: **38 / 40**.
- Blocked assets: **2 / 40** (`record_index` 4131 and 8228).
- Experiment condition satisfied: **NO**.
- `preflight.json` verdict: `incomplete_kf_e_assets`.

The KF-E protocol requires usable assets for all 40 frozen identities. Two frozen RGB records have non-unique odometry bindings with distinct poses. Both are left blocked; no first-in-bag choice is promoted. Therefore the KF-E 40/40 condition is **not met**, and no candidate implementation, terminal modification, or GPU run was started from this result.

## Frozen inputs

| Input | Value |
|---|---|
| Frozen list | `output/s6/tmr_preflight/post_n5/kf_e/frozen_test40.json` |
| Frozen list SHA256 | `38b4a1aedf7256d6aa2ba37c9e6d60e8a48ca11a085a92d4612ac62b06755ab4` |
| Frozen manifest SHA256 | `84b065518b7ddf70c99319b4bbf29ece7ab46eb419f4ee1336ea54d00ee4fb72` |
| Frozen identity hash | `be3dda860071bbac29562d9cdf7c480e7c18d9c0e024bf22c00d4fda36254cb5` |
| Source split | `output/s6/tmr_preflight/m2v/identity/identity_split.json` |
| Source split SHA256 | `8b1e0ed69faea3404b2f1819ada435b8e96c5ec45fa266e429910fbeebf6896f` |
| Current bag | `output/s6_iso/derived_w1.bag` |
| Bag SHA256 | `e2934eac48233b9aa6f0767dd39e9829258a647d32c9092c3dc52f6623f3a7f1` |
| Calibration | `config/pinhole_m3dgr.yaml` |
| Calibration SHA256 | `a97e2b0af0a967b0873f9bbdf999593e75832f33f841e612752151193f8c1a0d` |
| Publication origin | `1732437229.7428532` |

## Production contracts used

- RGB conversion: `utils.image_identity.ros_image_to_rgb`; no resize, gamma, or re-encode before hashing.
- Image identity: `utils.image_identity.image_md5_uint8`.
- Synchronization: actual `message_filters.ApproximateTimeSynchronizer` with frozen production settings `queue_size=10`, `slop=0.05`, header time alignment.
- Pose chain: default `lidar_legacy`, `T_w2c = T_lidar_camera @ inv(T_world_lidar)`.
- Camera rotation: `R = T_w2c[:3, :3].T`; camera translation: `T = T_w2c[:3, 3]`.
- Calibration is `640x480`; frozen images are `320x240`. Scaling is exactly `0.5` on both axes:
  - `fx = 303.89886474609`
  - `fy = 303.917633066405`
  - `cx = 164.39886474609`
  - `cy = 122.76660919189`
- A pose enters `assets.npz` only when the production ATS replay emitted **exactly one** image/odometry pair for that frozen RGB record, the ATS odometry record exists and is inside slop, and the global nearest-odometry diagnostic does not expose a material same-header tie.
- The ATS contact is the binding source. It can differ from the single-frame nearest odometry record; no nearest-only rewrite is applied.
- A material tie means two or more odometry records at the minimum header delta whose `w2c` poses differ. Such records are blocked even when the ATS trace selected one of them.
- No future interpolation, list substitution, quality-based selection, or old-run pose is used.

## Result package

Directory: `output/s6/tmr_preflight/kf_e_prepare/`

| File | SHA256 |
|---|---|
| `assets.npz` | `2f977c65b97777cdbaf8d50022b62bb5852b2de91b443d864f8e7c5db021e8e9` |
| `preflight.json` | `cf62f2644bde25794306d1214141b4337f103cade96930848fe2eca4952a6ee9` |
| `blocked_pose_candidates.json` | `d589e080aad7f14f9283de3c23b218891692393f7f8e8fb248a7a9f70d53b59b` |
| `rgb_manifest.json` | `a37fef5651a5ebccc9176912080dcd3dfbd16e3b55a5e49fb1c179aa4d3fd10e` |
| `usable_assets_manifest.json` | `48723a4423bb0de8b9415565f6709ff0aa550b725880fd09d8d4580f9e5ec987` |
| `bundle_sha256.json` | `b641f48f274487b3bf6783ad9df346b03ce53ba73019370dcf21fb62b03643f3` |
| `rgb/` (40 PNG files) | per-file hashes in `bundle_sha256.json` and `rgb_manifest.json` |

Aggregate hashes:

- RGB manifest aggregate: `b0f4cf87e58774052252bf89479b21e9cb98b5934eeba4a2950574e1fd1da23e`
- Usable asset aggregate: `290c25fbc9ce5c0b944a6d3b2194ea8cab68f54e715bd1da4fe54a1541798e91`

`assets.npz` contains 38 records and no blocked record. Fields include `record_index`, image identity/hashes, bag/header times, `odom_record_index`, `w2c`, `R`, `T`, scaled intrinsics, calibration metadata, and the decoded `image` array (`38x240x320x3`, uint8).

## Per-image status

`image_md5` is full. `rgb_sha256` is shortened to 16 hex characters for the table; full PNG SHA256 values are in `rgb_manifest.json` and `bundle_sha256.json`.

| record | ord | stratum | header_ts | progress_s | status | pose binding | image_md5 | png_sha256 |
|---:|---:|---:|---:|---:|---|---|---|---|
| 3 | 0 | 0 | 1732437229.8434126 | 0.100559473 | `usable` | ATS rec 4, dt 0.020117760 s | `220736c521cbf617f9575220a0b71606` | `30cda7de10d50a71` |
| 67 | 16 | 0 | 1732437230.6480141 | 0.905160904 | `usable` | ATS rec 68, dt 0.010068655 s | `0683cd409c7ee7c5ce6c49921e9d5a8c` | `fff1923702a9037c` |
| 131 | 32 | 0 | 1732437231.4428658 | 1.700012684 | `usable` | ATS rec 132, dt 0.020127058 s | `6f73a497f48bda3d5cd34edc32141c41` | `b6d91ebc108adbc9` |
| 931 | 232 | 0 | 1732437241.4447746 | 11.701921463 | `usable` | ATS rec 932, dt 0.020120621 s | `ee8b5088af3b5f73821385f14456ae1b` | `6f798ec8648e92e6` |
| 1219 | 304 | 1 | 1732437245.0481458 | 15.305292606 | `usable` | ATS rec 1220, dt 0.020117760 s | `82ad99546cc454941ae44d6b40315a4b` | `02031497a32a64ec` |
| 1411 | 352 | 1 | 1732437247.4428165 | 17.699963331 | `usable` | ATS rec 1412, dt 0.020119905 s | `c420c2923f9e8702c21f6c4b3a0bcca7` | `9b8725742cf1959c` |
| 1699 | 424 | 1 | 1732437251.0449204 | 21.302067280 | `usable` | ATS rec 1700, dt 0.020119190 s | `b25d235f5ba82f641dc8e03d3f1345d5` | `bc4dc0ae2fc2f329` |
| 2083 | 520 | 1 | 1732437255.8448117 | 26.101958513 | `usable` | ATS rec 2084, dt 0.020116329 s | `541f987edf8151a05a326ac530b3b3bc` | `761ede0bff383750` |
| 2627 | 656 | 2 | 1732437262.6459994 | 32.903146267 | `usable` | ATS rec 2628, dt 0.010058880 s | `b501b2d3f09809b9ecf1aeb486d65b05` | `c8daf22a9142987e` |
| 2691 | 672 | 2 | 1732437263.4509983 | 33.708145142 | `usable` | ATS rec 2692, dt 0.010059834 s | `630052bcf62ce4f844a6aa175533bd99` | `b64790eb5ba47ba8` |
| 3087 | 771 | 2 | 1732437268.3709860 | 38.628132820 | `usable` | ATS rec 3088, dt 0.010061502 s | `c2ff4f8737b95ef3fabbbbe28e4c1bc2` | `77c4239981878847` |
| 3171 | 792 | 2 | 1732437269.4477007 | 39.704847574 | `usable` | ATS rec 3172, dt 0.010056973 s | `f68599819f9090f379ecf0d75409f4f4` | `b7fb53ae0a4cb58c` |
| 3395 | 848 | 3 | 1732437272.2452414 | 42.502388239 | `usable` | ATS rec 3396, dt 0.010059595 s | `6cf0a97f9cd0ca5168e02a32565581cd` | `c50c616761f6d73e` |
| 3427 | 856 | 3 | 1732437272.6476524 | 42.904799223 | `usable` | ATS rec 3428, dt 0.010049105 s | `7c29420878ba5ac098a98acfe7b112d7` | `059a5724740b2dc0` |
| 4131 | 1032 | 3 | 1732437281.4420066 | 51.699153423 | `blocked_duplicate_odom_header_stamp` | nearest recs 4132,4136; ATS trace rec 4132 | `7717ac8f3724cc32ac475153bbcbb538` | `0caf5f0605878bef` |
| 4227 | 1056 | 3 | 1732437282.6493883 | 52.906535149 | `usable` | ATS rec 4228, dt 0.020119429 s | `e40ef51b3fd579bf69b360dcb7ede400` | `b463256a8eaf370f` |
| 4579 | 1144 | 4 | 1732437287.0462089 | 57.303355694 | `usable` | ATS rec 4580, dt 0.010060787 s | `84b101771888640b2a089db56579dcc8` | `e6e108a97a3d56d7` |
| 4707 | 1176 | 4 | 1732437288.6457379 | 58.902884722 | `usable` | ATS rec 4708, dt 0.020118475 s | `87f8deab4296dd575b2d911a73480f60` | `6e83e8fd00b37a68` |
| 4995 | 1248 | 4 | 1732437292.2487726 | 62.505919456 | `usable` | ATS rec 4996, dt 0.020117521 s | `1da6491f1aec8bd4336b8a51fdef1b84` | `31ff109b05a51c25` |
| 5123 | 1280 | 4 | 1732437293.8487105 | 64.105857372 | `usable` | ATS rec 5124, dt 0.020127773 s | `d09fef56dd7b8353e5357800c0fed565` | `bbac600741d04a99` |
| 5637 | 1408 | 5 | 1732437300.2776623 | 70.534809113 | `usable` | ATS rec 5634, dt 0.000000000 s | `58ae5abaec2780a214ff93fdf02aab74` | `f0bdcf20444b6d8a` |
| 6083 | 1520 | 5 | 1732437305.8749068 | 76.132053614 | `usable` | ATS rec 6084, dt 0.010064125 s | `78dacdf708bd9b53e8b3a3d494106053` | `5662a5d47dff7862` |
| 6117 | 1528 | 5 | 1732437306.3093812 | 76.566528082 | `usable` | ATS rec 6114, dt 0.000000000 s | `c6838658e13381f4f2bfd21f8d82253f` | `3252e4b45f798133` |
| 6309 | 1576 | 5 | 1732437308.6726696 | 78.929816484 | `usable` | ATS rec 6305, dt 0.000000000 s | `b19a03467739c7c2267f8fc8ff26e0a8` | `56f450ffc82a3d9c` |
| 6981 | 1744 | 6 | 1732437317.0739808 | 87.331127644 | `usable` | ATS rec 6977, dt 0.000000000 s | `6841eb41b12e3900f801d430a95f2850` | `ca63f2f16b47fbec` |
| 7525 | 1880 | 6 | 1732437323.8769426 | 94.134089470 | `usable` | ATS rec 7522, dt 0.000000000 s | `7dca4121f5cc2cdf1558f98131f1a29b` | `3d1b79af9b7cc1a5` |
| 7555 | 1888 | 6 | 1732437324.2754536 | 94.532600403 | `usable` | ATS rec 7556, dt 0.010060072 s | `19062ac6b7b90d4b34aa602efa6b3918` | `1ca60b793eec19d5` |
| 7619 | 1904 | 6 | 1732437325.0704927 | 95.327639580 | `usable` | ATS rec 7620, dt 0.010061741 s | `83bb5e230f35ec20b60c014ca70ed863` | `3552a8e28ef5c637` |
| 8228 | 2056 | 7 | 1732437332.6631396 | 102.920286417 | `blocked_duplicate_odom_header_stamp` | nearest recs 8224,8225; ATS trace rec 8225 | `0885f6baa4b825f53d0c0692eb629248` | `6d57b91831455c91` |
| 8485 | 2120 | 7 | 1732437335.8753753 | 106.132522106 | `usable` | ATS rec 8482, dt 0.000000000 s | `84dfb239e31796cab439f47216033c71` | `8e3a876b0af13812` |
| 8643 | 2160 | 7 | 1732437337.8704393 | 108.127586126 | `usable` | ATS rec 8644, dt 0.010055780 s | `2fd397516dab7ecad5e5384f4ca28835` | `a92c0705cb7645e4` |
| 8803 | 2200 | 7 | 1732437339.8658304 | 110.122977257 | `usable` | ATS rec 8804, dt 0.010055542 s | `21feca0fe98d9c946d0578167fd18665` | `3366e9e830804aca` |
| 8963 | 2240 | 8 | 1732437341.8699596 | 112.127106428 | `usable` | ATS rec 8964, dt 0.010064125 s | `68347d7365cf35feecff3ed005bb80b4` | `f78d681c79aafc7e` |
| 9219 | 2304 | 8 | 1732437345.0638113 | 115.320958138 | `usable` | ATS rec 9220, dt 0.010059595 s | `a4d2f6fe568e088bdddaee8420d8335e` | `9777a5addaa6822f` |
| 9444 | 2360 | 8 | 1732437347.8636186 | 118.120765448 | `usable` | ATS rec 9441, dt 0.000000000 s | `f66fb344678736911ef2b4399b6072dc` | `fb7d23ec7cdd285a` |
| 9731 | 2432 | 8 | 1732437351.4679163 | 121.725063086 | `usable` | ATS rec 9732, dt 0.010066032 s | `abb5a95b4858a54f7d471f3a514fd2d3` | `65fc988be07c5756` |
| 10597 | 2648 | 9 | 1732437362.2619636 | 132.529167891 | `usable` | ATS rec 10594, dt 0.010057449 s | `8b9457d459c833dffe882994326e8a81` | `e43efa1d4816ba0b` |
| 10771 | 2692 | 9 | 1732437364.4663122 | 134.723459005 | `usable` | ATS rec 10772, dt 0.010068893 s | `d5170e293b4ba08b879bb9b7e5eb589d` | `0ffbba20dab4403d` |
| 10821 | 2704 | 9 | 1732437365.0808594 | 135.338006258 | `usable` | ATS rec 10818, dt 0.000000000 s | `8c500e7ef731c936db9d7ad582112bfe` | `afa8878dabfd28ae` |
| 11045 | 2760 | 9 | 1732437367.8801818 | 138.137328625 | `usable` | ATS rec 11042, dt 0.000000000 s | `f55e140f26f9f3cd95955cd418585bc2` | `2fe2b32c43d194bf` |

Full PNG hashes for the two blocked records:

- 4131: `0caf5f0605878bef224e595e3e1a2f149ded2d5dbf8adedd52a57479c95c16f5`
- 8228: `6d57b91831455c918db3bb30efe2112875b7ab4c4d430d6efef3d65da5caf922`

## Blocked record evidence

Both records are blocked at `blocked_pose_candidates.json`. The ATS trace is recorded for audit only; it is not a selected pose.

### `record_index=4131`

- Image header: `1732437281.4420066`; bag progress: `51.699153423 s`.
- Image MD5: `7717ac8f3724cc32ac475153bbcbb538`.
- Payload MD5: `14334cbf7df8afd9d6fc435802f44966`.
- Nearest odometry records: `4132` and `4136`, both header `1732437281.4621224`, both delta `0.02011585235595703 s`.
- Candidate `w2c` translations:
  - 4132: `[0.3480377793312073, -0.5505357384681702, -1.942731499671936]`
  - 4136: `[0.34048882126808167, -0.5469841957092285, -1.9795421361923218]`
- Candidate difference: translation `0.03774417756783689 m`, rotation Frobenius `0.008452418693961728 rad`, max `w2c` element difference `0.036810633484944066`.
- ATS contact trace: `4132`. Not promoted.
- Status: `blocked_duplicate_odom_header_stamp`.

### `record_index=8228`

- Image header: `1732437332.6631396`; bag progress: `102.920286417 s`.
- Image MD5: `0885f6baa4b825f53d0c0692eb629248`.
- Payload MD5: `108d45beb243c1be7b92ac2f4873e7d2`.
- Nearest odometry records: `8224` and `8225`, both header `1732437332.6631396`, both delta `0.0 s`.
- Candidate `w2c` translations:
  - 8224: `[0.3799484670162201, -0.6379048824310303, -3.7829222679138184]`
  - 8225: `[0.40809786319732666, -0.6294286847114563, -3.813905715942383]`
- Candidate difference: translation `0.042710703658378334 m`, rotation Frobenius `0.011765527048711116 rad`, max `w2c` element difference `0.030983360090335754`.
- ATS contact trace: `8225`. Not promoted.
- Status: `blocked_duplicate_odom_header_stamp`.

## Supporting production observation

The current N5 official attempt (`attempt_20261022T013751Z`) was read only as a supporting observation. Its frame-identity probes contain 14 of the 40 frozen image identities:

- 13 have usable assets whose ATS odometry header time exactly matches the probe `odom_header_ts`.
- 4131 appears in the probe with ATS odometry header `1732437281.4621224` (record 4132), but remains blocked because record 4136 has the same header with a distinct pose.
- 8228 was not present in the observed probes.

This supports the ATS-contact binding rule; it does not resolve either tie and is not used as a pose source.

## Verification performed

- Frozen identity hash, manifest hash, source-split hash, and bag SHA256 match the frozen record.
- 40/40 payload MD5 and production image MD5 match the frozen list.
- 40/40 decoded shape is `240x320x3` uint8; all PNG write/readback pixel comparisons pass.
- 40/40 header times and bag progress match the frozen list.
- 38 usable records: `w2c` finite, rotation orthonormal, scaled intrinsics finite and inside the image.
- `assets.npz` contains exactly 38 unique record indices and no blocked index.
- A second extraction to a separate output directory was byte-identical for all six JSON/NPZ files.
- `RUN-END` was already independently accepted and was not rechecked here.

## Reproduction

```bash
/usr/bin/python3 scripts/tm_kf_e_assets.py \
  --frozen output/s6/tmr_preflight/post_n5/kf_e/frozen_test40.json \
  --bag output/s6_iso/derived_w1.bag \
  --calib config/pinhole_m3dgr.yaml \
  --out output/s6/tmr_preflight/kf_e_prepare
```

The extractor is CPU-only and evaluation-side. It does not import the training provider, modify a terminal snapshot, or consume test assets into training.

## Decision

The fixed-40 list is unchanged. The two tied records are not guessed. The prepared package can support a diagnostic evaluation of 38 cameras, but it **cannot** satisfy the frozen KF-E 40/40 endpoint condition. Accordingly:

- no candidate (`drop_depth_continue_rgb`) implementation is started from this result;
- no terminal modification is made;
- no GPU run is started;
- the KF-E experiment condition remains unmet pending a legally deterministic pose binding for 4131 and 8228.
