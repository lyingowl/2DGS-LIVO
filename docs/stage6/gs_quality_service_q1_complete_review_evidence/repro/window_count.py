import csv
rows = list(csv.DictReader(open('output/s6/tmr_preflight/pf1_current_bag/record_coverage.csv')))
p = [float(r['bag_progress_sec']) for r in rows]
print('records', len(p), 'max_progress', max(p))
for T in (120, 140, 150, 159.5, 160):
    print('target', T, 'records<=T', sum(1 for x in p if x <= T + 1e-9))
beyond = [i for i, x in enumerate(p) if x > 140 + 1e-9]
print('records beyond 140 s: index', beyond[0], '..', beyond[-1], 'count', len(beyond), 'progress', p[beyond[0]], '..', p[beyond[-1]])
print('monotone', all(p[i] <= p[i + 1] + 1e-12 for i in range(len(p) - 1)))
