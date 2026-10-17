# Schedule audit (2026-07-29)

## Command

```bash
python3 scripts/audit_iteration_schedule.py --iterations 8000 --opacity_reset_interval 100000 --lambda_normal_from_iter 7000 --lambda_dist_from_iter 3000
```

## Result summary

- `lambda_normal` activates after iteration 7000 and gets 1000 active iterations, i.e. 12.5% of the run.
- `lambda_dist` activates after iteration 3000 and gets 5000 active iterations, i.e. 62.5% of the run.
- `opacity_reset_interval=100000` never fires for an 8000-iteration run.
- Densification window covers 7500 iterations and yields about 75 densify/prune cycles.

## Conclusion

For an 8000-iteration budget, `lambda_normal` remains under-exercised; the schedule is technically active but only covers 12.5% of the run, so it is not a strong test of the normal-regularizer effect unless the threshold is moved earlier or the run length is extended.
