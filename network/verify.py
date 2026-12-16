"""Reproduce the report from archived browser exports using the standard library."""
import csv,sys,statistics,math
from pathlib import Path
from datetime import datetime,timezone,timedelta
root=Path(sys.argv[1]) if len(sys.argv)>1 else Path('results')

def stamp(ts):
    return datetime.fromtimestamp(float(ts),timezone(timedelta(hours=8))).strftime('%H:%M:%S')

def read(name):
    with (root/name).open(encoding='utf-8-sig') as file:
        return list(csv.DictReader(file))

http=read('http.csv')
print('HTTP', stamp(int(http[0]['time'])/1000),stamp(int(http[-1]['time'])/1000))
for route in ['all',*sorted({x['route'] for x in http})]:
    samples=[x for x in http if route=='all' or x['route']==route]
    ms=sorted(float(x['ms']) for x in samples if x['result']=='OK')
    print(route,len(samples),len(ms),round(statistics.mean(ms),2) if ms else None,
          ms[math.ceil(.95*len(ms))-1] if ms else None,max(ms,default=None))

tcp=read('tcp.csv')
print('TCP',len(tcp),stamp(tcp[0]['ts']),stamp(tcp[-1]['ts']))
valid=[x for x in tcp if x['sent'] and x['resent'] and x['online']=='true']
sent=sum(int(x['sent']) for x in valid)
resent=sum(int(x['resent']) for x in valid)
print('segments',sent,'retransmitted',resent,'ratio',round(100*resent/sent,3) if sent else None)
for k in ['rx','tx','connections']:
    values=[float(x[k]) for x in tcp if x[k]]
    print(k, min(values),round(statistics.mean(values),2),max(values))
run=0
for i,r in enumerate(tcp):
    if i and int(r['ts'])-int(tcp[i-1]['ts'])>13:
        run=0
    run=run+1 if r['online']=='true' and int(r['sent'] or 0)>=100 and float(r['ratio'] or 0)>=2 else 0
    if run==3:print('alert',stamp(r['ts']),[x['ratio'] for x in tcp[i-2:i+1]])
