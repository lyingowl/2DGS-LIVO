import json, math, sys
sys.path[:0] = ['.']
first = 0.13074326515197754  # attempt plan first_remaining_progress_sec
prep_first = 0.130743        # prepared plan (rounded)
ready_ns = 10**12
def ns(off): return ready_ns + int(round(off * 1e9))
legacy = (160.0 - first) / 1.0
for name, off in [('approved D', 160.0), ('attempt legacy D', legacy), ('approved C', 159.5), ('attempt C', legacy - 0.5)]:
    print(f'{name:18s} off={off:.9f} ns={ns(off)}')
print('D dev', 160.0 - legacy, 'C dev', 159.5 - (legacy - 0.5))
print('ns D dev', ns(160.0) - ns(legacy), 'ns C dev', (ns(159.5)) - (ns(legacy - 0.5)))
print('report 0.631 candidate =', 0.131 + 0.5, '(not a deviation from approved C=159.5)')
try:
    import utils.tmr_flow as tf
    import utils.tmr_boundary as tb
    print('imports ok', tf.__name__, tb.__name__)
except Exception as e:
    print('import skipped:', type(e).__name__, str(e)[:120])
