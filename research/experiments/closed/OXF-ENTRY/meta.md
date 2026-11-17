# Experiment dossier: OXF-ENTRY

- Goals: G6 input / G7 NVS-FPS / G5 TLS in [goal tree](../../../goal_tree.md). Question, arms, metric+denominator and pass criteria: [prereg](../../../../docs/graduation/oxf_entry_prereg.md).
- Architect: [landing/final checkpoint](../../../../docs/arch/oxf_entry_landing.md), verdict waiver: root training3109→3109, A6 experimental copy3951→3952 only existing flow injection; root flags241→241, guard helper flags remain experimental.
- Status: closed_limited; final independent verdict accept_with_limits, 2026-11-17 UTC. Limited measurements accepted, not normal training success or original goal PASS.
- Resumed / closed (UTC): 2026-11-16 / 2026-11-17; earlier user-entry/global8 from 2026-11-13 is reused, not retrospectively preregistered.
- Plan: [OXF-ENTRY](../../../../plan.md#oxf-entry); [full close contract](../../../archive/plan_history/plan_history_oxf_entry_close_20261117.md#oxf-entry); [pre-resume snapshot](../../../archive/plan_history/plan_history_oxf_entry_before_resume_20261116.md).
- Original resource contract (historical; sole exception below): CPU repair → original 1train+1eval. Train launch→group exit≤170s incl. startup/READY/cleanup, work=min(READY+160, hard); eval≤180s; CUDA≤2/350s, touched-CUDA failure no rerun. Source140 target partial stays partial.
- Aliases: OXFORD-ENTRY, global8, O-0/O-1/O-2, READY/R3 (not new experiments).
- Sole exception authorization (now consumed; not restart permission): [DEC-008](../../../decisions.md#dec-008-oxf-entry主planner误中断与一次补偿例外), user approved 2026-11-17 UTC “允许一次补偿训练，累计上限430秒”. Confirm no evaluable checkpoint before one compensation train≤170s; unused eval≤180s also limited by cumulative remaining; include oldpartial in total≤430s/max3CUDA. No further auto rerun; source/data/algorithm unchanged.

## Roles and actual tools

| Role | Tool / model / session id |
|---|---|
| Planner | Current main agent; approved continuation, not new-direction approval |
| Architect | Codex GPT 6.1 Terra, landing/conformance + post-checkpoint TypeError/code-health delivered; 4435 completed records have participant_occurrence_ids=[null], no identity invention |
| Coder | Original session `ses_e17cdffdeffe3jdm7jYTZGt9oc`. Historical FreeDS science/compensation records below; repair routing (historical): FreeDS job_1794905801351_939dsg26shell then free quota/no completed draft, GLMfree job_1794911191955_i5lu9t quota/0tools, Go monthly unavailable/no retry. Actual paid direct DeepSeek `deepseek/deepseek-flash`: core job `job_1794911581681_ungiuh` exit0 delivered; same-owner follow-up `job_1794912689009_d7acy1` exit0 completed (nonessential SHA path disabled, minimal String/Counter test entry fixes, ProductionTests9/9; ServiceTests12/12 preserved). No new CUDA/posegate changes or running task |
| Reviewer | Actual Go `opencode-go/gemini-4-argon`, independent session `ses_e1763352fffeeKVSYgDDtPEg3U`. First job `job_1794903952006_3yhvwj`:34reads+1shell then TPM429/no final; only finite continuation `job_1794904494377_9c33j2` exit0, initial request_changes. Initial review remains valid; Go monthly prevented continuation, actual independent Codex point closure delivered accept_with_limits after repair/clarification, not Gemini re-review; prior3.8 failed402/0tools, not authentication |
| Hypothesis agents | Sonnet job_1794905963594_sdfd7g exit0, session0cdc3022-690d-499e-bdf0-023e8a5bb6c4, CLI alias sonnet/exact backend unknown; Gemini job_1794906005960_5xyoa7 read5 then Go monthly limit/exit1/no final, no retry; actual isolated Codex /root/oxf_hypothesis_backup completed, not Gemini; [Planner synthesis](../../../../docs/graduation/oxf_entry_planner_synthesis.md) finalized; next CPU cards await approval |
| Doc Editor | Actual Codex fallback; agy jobs `job_1794896744449_4em63p` / `job_1794896804971_qarfb3` both argv parse exit2, zero tools/files, not authentication/model failure; no blind retry |

## Links

- [Prereg](../../../../docs/graduation/oxf_entry_prereg.md), [landing](../../../../docs/arch/oxf_entry_landing.md), [conformance](../../../../docs/arch/oxford_causal_replay_conformance.md), [scientific handoff](../../../../docs/arch/oxford_scientific_eval_handoff.md).
- Existing [implementation](../../../../docs/graduation/oxford_entry_implementation.md), [input conformance](../../../../docs/arch/oxford_entry_conformance_review.md).
- [Execution report](../../../../docs/graduation/oxford_user_entry_run_report.md#10-2026-11-17-o-2-execution-real-training-evaluation-and-tls-results) delivered; [initial review](../../../../docs/graduation/oxf_entry_review_gemini.md) delivered; [independent Codex final closure](../../../../docs/graduation/oxf_entry_review_codex_close.md) delivered accept_with_limits. [Sonnet hypotheses](../../../../docs/graduation/oxf_entry_hypotheses_sonnet.md) and [Codex backup hypotheses](../../../../docs/graduation/oxf_entry_hypotheses_codex.md) delivered; [Planner synthesis and unapproved cards](../../../../docs/graduation/oxf_entry_planner_synthesis.md) finalized.
- ATT: `output/cross_dataset/oxford_spires/runs/20261113T_oxford_user_entry_global8/attempts/20261117T_oxf_entry_compensation1`; `phase_ledger.json`, `governance/guard_status.json`, `eval_o2/{summary.json,guard_status.json,geometry/geometry_metrics.json}` delivered.
- Raw: `output/cross_dataset/oxford_spires/runs/20261113T_oxford_user_entry_global8`, commands/ledgers under its `governance/`; actual phase ledger and guard paths are listed under ATT above; originals and pre_review copy retained.

## Facts / interpretation / unknowns

Global8 source140.098s, final inventory2582KF+1461cloud=4043. Status2581KF was pre-end snapshot. Preserve original records; no frontend/global9. Processing-wall causal releases are approved approximation, strict cloud receive-entry monotonic unknown; not concurrent frontend/backend realtime evidence. Offline provider bypass is rejected; original online providers/LatestK4/history remain.

Architect conformance/CPU63PASS remains valid; old Planner interruption is not algorithm/guard failure. Compensation checkpoint004450/N423142/source137.6984055 partial, 87 actual admitted exports; post-checkpoint flow_integrity TypeError and hard stop retained. Guard169.93316556s vs coarse wrapper171s; evalguard13.237s normal, TLS CPU61s. MCP job outcome is not fabricated exit0. Reported all128 PSNR9.5082246/strictSSIM.2847086/LPIPS.6262178 (in12.4953/out8.8539), render-only CUDA177.638/host175.361FPS; TLS accuracy.379762m/completeness1.538752m/Chamfer.959257m/F1@.05 .156734/@.10 .358736. Readings accepted with limits by Gemini initial audit + independent Codex point closure, not SOTA/normal causality or whole-system PASS. CUDA3 used; old exact exit unknown, ledger76 upperbound insufficient/260s not rigorously established. Planner observed no old train before oldhard; conservative old170+169.933+13.237≈353.170<430, ledger repaired: old exact exit stays unknown, observed activity259.019525s differs from rigorous conservative353.170320234s<430s. Preserve original interventions and 2train+1eval pre-CUDA failures; no new CUDA/global9.

## Launch ledger

| # | UTC | Command / evidence | Touched CUDA | Outcome |
|---|---|---|---|---|
| global8 (reused) | 2026-11-13 08:25:07–08:27:58Z | original global8 ledger; source140.098s | no | normal derivation, not scientific PASS |
| first CPU job | 2026-11-16 | job_1794896953283_vesi08, session ses_e17cdffdeffe3jdm7jYTZGt9oc | no | exit0/self-tests reported; four eval interfaces accepted, guard gap remains |
| guard group cleanup | 2026-11-16 | job_1794898375091_063fdz, same session | no | exit0, Architect closed group/hard-cleanup gaps |
| checkpoint-cutoff CPU repair | 2026-11-16 | job_1794899067659_yjpxtd, same session | no | exit0/CPU63PASS; all interfaces and guard closed by Architect |
| pre-CUDA shell failures (2) | original execution, exact event times pending recount | ROS_DISTRO / ROS_MASTER_URI source failures in original launch evidence | no | retained, not erased as successful launch |
| O-2 interrupted train | MCP finish2026-11-17T07:29:15.727Z, true group exit unknown | job_1794899616695_4sq61p, same FreeDS session; guard/console originals retained | yes,1 | main Planner cancellation/exit143; not algorithm/guard failure |
| compensation train | 2026-11-17 | ATT/governance/guard_status.json | yes, cumulative2 | checkpoint004450 then TypeError/hard stop/rc124; guard169.933s, wrapper171s |
| eval pre-CUDA env failure | 2026-11-17 | ATT/eval_o2/attempts/20261117T_precuda_env1 | no | rospy missing, retained |
| original unique eval | 2026-11-17 | ATT/eval_o2/guard_status.json | yes, cumulative3 | normal eval process rc0/13.237s; metrics accepted with limits |
| CPU TLS | 2026-11-17 | ATT/eval_o2/geometry/geometry_metrics.json | no | reported61s, accepted with limits |
| CPU repair provider failures | 2026-11-17 | job_1794905801351_939dsg / job_1794911191955_i5lu9t | no | FreeDS quota after26shell/no completed draft; GLMfree quota/0tools |
| paid core CPU repair | 2026-11-17 | job_1794911581681_ungiuh, original owner session | no | exit0 delivered, independent point closure accepted |
| paid tiny CPU follow-up | 2026-11-17 | job_1794912689009_d7acy1, original owner session | no | exit0, ProductionTests9/9, no new experiment |

Latest global Markdown check new_broken5 is a separate historical output-asset traceability gap; no authoritative mapping/recovery source yet. Planner’s repo/Git-path lookup found no corresponding originals; generic B6 haiku JSON cannot stand in for B3/B4. It did not block independent limited closure; no archive/knownbroken/placeholder edits.

Initial review corrections closed by independent Codex: compensation true completed4435/skip14/cancel1; old completed2139/skip6, not checkpoint4450/raw2145. Historical participant_occurrence_ids=[null] remain unknown/insufficient, never fabricated; future replay-domain producer/collector repaired/CPU-tested per Architect, no historical backfill. Review’s time-outside-window→all-space-unseen and arbitrary official NVS-gauge bbox→metres interpretations were corrected by actual independent Codex point closure (Gemini initial body stays intact), not adopted findings. Restricted NVS/render-FPS/TLS readouts accepted_with_limits, not normal-training PASS.

## Current repair / future draft boundary

Paid job_1794911581681_ungiuh core CPU R4/ledger/report repair exit0 delivered; follow-up job_1794912689009_d7acy1 exit0/ProductionTests9/9 delivered, not posegate or a new scientific run. Sonnet oracle test-GT gain/upper-half black fill-white numbers are unregistered exploration, not results/accepted next interventions; green agreement does not exclude mapping defects. Manuscript body stays unchanged under a separate Planner preface.

Planner+Architect raw-pose evidence:2582KF adjacent world camera-center steps median.061669m/p99.132837/max.429115m, none>1m. Provider maxjump2m compares against last admitted after pose/identity/rate gates, not previous input: reference-time suffix6791.027396, continuous1.75s/2.20015m crosses2m, rejection freezes reference, tail cumulative14.72098m remains rejected. This is a state-coupling diagnosis, not frontend adjacent large jumps/T_cw translation-column error or proven low-quality cause. No current gate/parameter change authorized; final synthesis contains next CPU state-coupling + native-domain cards awaiting user approval. Current-round independent point closure is accept_with_limits; future cards remain unapproved.

Final CPU evidence: attribution5/5, producer29, gauge metadata7/7, retained ServiceTests12/12 and follow-up ProductionTests9/9 accepted by independent close. Local conservation_residual=0 is bookkeeping-only; partial/missing-ID/unknown cross-event conservation limits remain. Original frozen events/references and pre_review ledger copy retained. Current no running jobs, no new CUDA; next CPU cards exist only in synthesis, no new active/INDEX planned entries.
