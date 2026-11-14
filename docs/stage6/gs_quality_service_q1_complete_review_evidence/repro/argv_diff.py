import json
old=json.load(open('output/s6/gs_quality_service_q1/online_run/package/attempts/attempt_20261029T140705Z/commands.json'))
new=json.load(open('output/s6/gs_quality_service_q1_complete/online_run/package/attempts/attempt_20261030T014400Z/commands.json'))
def sig(a):
    return a
for k in ('train','publisher'):
    o=old[k]['ctl_s0']; n=new[k]['ctl_s0']
    print(k,'len',len(o),len(n))
    import difflib
    for l in difflib.unified_diff([x.replace('gs_quality_service_q1_complete','X').replace('gs_quality_service_q1','X') for x in o],[x.replace('gs_quality_service_q1_complete','X').replace('gs_quality_service_q1','X') for x in n],lineterm='',n=0):
        print('  ',l[:200])
