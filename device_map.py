"""Offline Modbus register maps. Never infer write permissions from a file."""
import sys,csv,zipfile,io,json
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from device_io import compile_map,blocks,check

def rows(path,sheet):
    raw=path.read_bytes()
    check(len(raw)<=4194304,'File too large')
    if path.suffix.lower()=='.csv':
        try:text=raw.decode('utf-8-sig')
        except UnicodeDecodeError:text=raw.decode('cp1251')
        yield from csv.reader(io.StringIO(text),delimiter=csv.Sniffer().sniff(text[:8192],delimiters=',;\t').delimiter)
        return
    from openpyxl import load_workbook
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        check(sum(i.file_size for i in z.infolist())<33554432 and len(z.infolist())<400,'Workbook too large')
        check(not any('vbaProject' in x or 'externalLinks/' in x for x in z.namelist()),'External links/macros')
    wb=load_workbook(io.BytesIO(raw),read_only=True,keep_links=False)
    try:
        ws=wb[sheet] if sheet else wb.active
        ws.reset_dimensions()
        for row in ws.rows:
            check(all(c.data_type not in ('f','e') for c in row),'Formula or error')
            yield [c.value for c in row]
    finally:wb.close()

def mapped(q):
    table=rows(Path(q['file']),q['sheet'])
    header=[str(x).strip() for x in next(table)]
    keys='name area number type scale bias order'.split()
    cols={k:k for k in keys}
    check(set(q['columns'] or {})<=set(keys),'Unknown field')
    cols.update(q['columns'] or {})
    check(all(header.count(h)<=1 for h in cols.values()) and len(set(cols.values()))==len(cols),'Ambiguous column')
    mode=q['numbering']
    check(mode in ('one','zero','reference'),'one/zero/reference')
    check(all(cols[k] in header for k in ['name','number','type']+([] if mode=='reference' else ['area'])),'Check column names')
    types=dict(bool='bit',uint16='word',int16='sword',uint32='dword',int32='sdword',float32='float',real='float')
    result=[]
    for i,row in enumerate(table,2):
        check(i<=502 and len(row)<=128,'Row or column limit')
        if not any(x not in ('',None) for x in row):continue
        try:
            r={h:str(x).strip() for h,x in zip(header,row) if x not in (None,'')}
            a={k:r[h] for k,h in cols.items() if h in r}
            a['name']=q['prefix']+a['name']
            ty=a['type'].lower();a['type']=types.get(ty,ty)
            n=a['number']
            if mode=='reference':
                check(n.isascii() and n.isdecimal() and len(n) in (5,6),'Reference requires 5/6 digits, retain leading zeros')
                area={'0':'coil','1':'discrete','3':'input','4':'holding'}[n[0]]
                check(a.get('area',area).lower()==area,'Area conflicts with address')
                a.update(area=area,number=int(n[1:]))
            else:
                a['number']=int(n,16 if n.lower().startswith('0x') else 10)+(mode=='zero')
                a['area']=a['area'].lower()
            for k in ('scale','bias'):
                if k in a:a[k]=float(a[k].replace(',','.'))
            if 'order' in a:a['order']=a['order'].upper()
            if a['type'] not in ('bit','float') and ('scale' in a or 'bias' in a) and any(a.get(k,0)%1 for k in ('scale','bias')):
                a.update(rawType=a['type'],type='float')
            result.append(a)
        except Exception as ex:raise ValueError(f'Row {i}: {ex}') from ex
    return result

def build(q):
    check(bool(q['file'])!=bool(q['template']),'Choose file or template')
    k=q['template'];prefix=q['prefix']
    if k:
        signals={'pump':['Pressure','Flow'],'fan':['Speed','Current'],'valve':['Position','TravelTime'],
                 'conveyor':['Speed','Load'],'meter':['Voltage','Current','Power','Energy']}[k]
        points=[dict(name=prefix+x,area='input',type='float',number=i*2+1) for i,x in enumerate(signals)]
        if k not in ('meter','valve'):points.append(dict(name=prefix+'Phase',area='holding',type='word',number=2))
        if k!='meter':points.insert(0,dict(name=prefix+'State',area='holding',type='word',number=1))
    else:points=mapped(q)
    s=dict(kind='tcp',ip='127.0.0.1',unit=1,group='Mapping',points=points)
    compile_map(dict(port=15002,connection='MappingTest',sources=[s]))
    out=dict(points=points,blocks=[dict(area=a,number=b+1,count=e-b) for a,b,e,_ in blocks(s)])
    if k and k!='meter':
        out['panel']=dict(op='status',name=prefix+'Panel',stateTag=prefix+'State',masks=dict(run=1,fault=2,blocked=4,remote=8))
    if k:
        out['tagPrefix']=prefix
        if k!='meter':out['equipment']=dict(op='equipment',name=prefix+'Unit',kind=k,tag=prefix+('Position' if k=='valve' else 'Phase'),stateTag=prefix+'State')
    return out
if __name__=='__main__':print(json.dumps(build(json.load(sys.stdin))))
