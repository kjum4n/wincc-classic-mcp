from device_map import build
from device_io import blocks,compile_map,write_frame,Gateway
from vector_ops import expand
import tempfile,json,copy
from pathlib import Path
from openpyxl import Workbook
def reject(f):
    try:f()
    except (ValueError,KeyError):return
    raise AssertionError('Expected rejection')
for k in ('pump','fan','conveyor','valve','meter'):
    a=build(dict(prefix='Lab_',file='',template=k))
    if k!='meter':
        assert expand([a['panel']])
        assert expand([a['equipment']])
with tempfile.TemporaryDirectory() as temp:
    f=Path(temp)/'test.csv'
    q=dict(file=str(f),sheet='',prefix='P_',template='',numbering='zero',columns=dict(number='Адрес',name='Тег',area='Зона',type='Тип'))
    f.write_bytes('Адрес;Тег;Тип;Зона;scale\n0x00;Flow;REAL;input;0,1\n2;RPM;UINT16;input;1\n4;Temp;INT16;input;1\n'.encode('cp1251'))
    a=build(q)
    assert a['points'][0]['scale']==.1 and len(a['blocks'])==2 and a['blocks'][0]['count']==3
    w=Workbook();ws=w.active;ws.append(['Адрес','Тег','Тип'])
    ws.append([40001,'Set','UINT16']);ws.append(['00001','Run','BOOL'])
    q.update(file=str(f.with_suffix('.xlsx')),numbering='reference')
    w.save(q['file'])
    a=build(q)
    assert a['points'][1]['area']=='coil'
    ws.append(['=1','Bad','BOOL']);w.save(q['file'])
    reject(lambda:build(q))
p=json.loads(Path(__file__).with_name('device_commands_lab.json').read_text())
s=p['sources'][-1];t=s['points'][3]
assert len(blocks(s))==3
assert len(blocks(dict(s,maxRegisters=2)))==5
reject(lambda:write_frame(s,t,101))
assert write_frame(s,t,65).hex()=='070600000041'
for key,val in [('permit','Bad'),('block',t['write']['permit'])]:
    c=copy.deepcopy(p);c['sources'][-1]['points'][3]['write'][key]=val
    reject(lambda:compile_map(c))
print('PASS five templates, graphics expansion, XLSX, CSV, reference and zero offsets, formulas, bounds, guards')
