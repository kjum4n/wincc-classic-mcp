import tag_ops as m
import tempfile
from pathlib import Path
from openpyxl import load_workbook
s=dict(channels=[],connections=[],tags=[])
def rejected(fn):
    try:fn()
    except (ValueError,KeyError):return
    raise AssertionError('Unsafe input accepted')
data=m.example()
ops,_=m.plan(data,s)
assert [t['address'] for t in ops if t['kind']=='tag']==['3x400005','2x300006','0x7','']
assert m.address(dict(Area='discrete',Number=2,Type='bit'))=='1x100002'
for n in (0,-1,65536,1.2,True):rejected(lambda:m.address(dict(Area='input',Number=n,Type='word')))
rejected(lambda:m.address(dict(Area='input',Number=65535,Type='float')))
for key,value in [('IP','999.1.1.1'),('Port',0),('UnitId',256),('Swap',3)]:
    bad=m.example();bad['Connections'][0][key]=value
    rejected(lambda:m.plan(bad,s))
for change in [dict(Connection='missing'),dict(Name='@Bad'),dict(Name='MCPSWITCH22'),dict(Name='Tag|new'),dict(Type='double')]:
    bad=m.example();bad['Tags'][0].update(change)
    rejected(lambda:m.plan(bad,s))
with tempfile.TemporaryDirectory() as tmp:
    m.r=dict(lab=tmp)
    x=m.book(data)
    assert m.plan(m.parse(x),s)[0]==ops
    wb=load_workbook(x);wb['Tags']['G2']='=1+1';wb.save(x)
    rejected(lambda:m.parse(x))
print('PASS Modbus mapping, duplicate names, types, bounds, workbook round trip and formula rejection')
