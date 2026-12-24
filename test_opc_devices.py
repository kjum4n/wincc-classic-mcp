from device_views import profile,screen
from opc_client import read_group
from device_io import compile_map,convert,blocks
import time,json
from pathlib import Path
from unittest.mock import Mock
def reject(f):
    try:f()
    except ValueError:return
    raise AssertionError('Expected rejection')
for k in ('comap-demo','comap-demo50'):
    p=profile(dict(prefix='Test_',model=k))['points']
    for page in range(1,(len(p)+9)//10+1):
        plan=screen(dict(points=p,title=k,page=page))
        assert sum(x['op']=='dynamicScript' for x in plan['operations'])==len(plan['objects'])*2
d=Mock()
s=dict(kind='da',progId='Vendor.Server',group='Test',points=[dict(item=x,name=x,type='word') for x in ['First','Second']],maxAgeMs=2000)
p=dict(port=15024,connection='Test',sources=[s])
a=compile_map(p)['Tags']
assert a[1]['Number']-a[0]['Number']>125
for reason in [dict(quality=0),dict(stamp=1234),dict(error='Bad item')]:
    r=dict(quality=192,stamp=int(time.time()*1000),value=153)
    d.read.return_value=dict(api='DA3',rows=[r,dict(r,**reason)])
    v,m=read_group(s,d,convert)
    assert list(v)==['First'] and m['Second']['error']
s['points'][0]['write']=dict(permit='Second',block='Missing',min=1,max=10)
reject(lambda:compile_map(p))
print('PASS demo profiles, screen pages, conversion, isolated bad OPC quality, timestamps, write guards')
