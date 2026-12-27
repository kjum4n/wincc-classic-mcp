"""WinCC Classic offline tag catalog, XLSX transport and verified ODK changes."""
import sys,os,json,re,uuid,ipaddress,hashlib,subprocess,zipfile,io
from pathlib import Path
from openpyxl import Workbook,load_workbook
from openpyxl.styles import Font,PatternFill
from openpyxl.utils import get_column_letter

DRIVERS=['Modbus TCPIP','SIMATIC S7 Protocol Suite','SIMATIC S7-1200, S7-1500 Channel','OPC','OPC UA WinCC Channel x64','System Info']
UNIT='Modbus TCP/IP Unit #1'
TYPES=['','bit','sbyte','byte','sword','word','sdword','dword','float','double']
AREAS={'coil':(0,0),'discrete':(1,100000),'input':(2,300000),'holding':(3,400000)}
S7='TCP/IP'
DA='OPC Groups (OPCHN Unit #1)'
MODES={UNIT:'link',DA:'da',S7:'s7'}
SCHEMA={'Channels':['Driver'],'Connections':'Action Name IP Port UnitId CPU Swap'.split(),
        'S7':'Action Name IP Rack Slot'.split(),'OPCDA':'Action Name ProgID Cycle'.split(),
        'Tags':'Action Name Type Group Connection Area Number'.split()}
def check(ok,msg):
    if not ok:raise ValueError(msg)
def sha(obj):
    return hashlib.sha256(json.dumps(obj,sort_keys=True,ensure_ascii=False).encode()).hexdigest()
def valid(s):
    return isinstance(s,str) and re.fullmatch('[A-Za-zА-Яа-яЁё][A-Za-zА-Яа-яЁё0-9_]{0,63}',s)
def integer(x,lo,hi):
    check(type(x)==int and lo<=x<=hi,f'Expected integer {lo}..{hi}: {x!r}')
    return x
def specific(row):
    ip=ipaddress.IPv4Address(str(row['IP']))
    check(not(ip.is_unspecified or ip.is_multicast or ip.is_reserved),'Invalid destination')
    port=integer(row.get('Port',502),1,65535)
    unit=integer(row['UnitId'],0,255)
    cpu=integer(row.get('CPU',0),0,1)
    swap=integer(row.get('Swap',0),0,1)
    return f'IP-Address={ip};IP-Port={port};CPU={cpu};DA={unit};Establish=1;Swap={swap}'
def native_conn(a,unit):
    if unit==UNIT:return specific(a)
    if unit==S7:
        specific(dict(IP=a['IP'],UnitId=0))
        return "IP,%s,,%d,%d,02"%(a['IP'],integer(a['Rack'],0,7),integer(a['Slot'],0,31))
    check(re.fullmatch(r'[A-Za-z][A-Za-z0-9_.]{1,99}',a['ProgID']),'Invalid ProgID')
    return "%s; <LOCAL>; 0.00; %d; 0; 0"%(a['ProgID'],integer(a.get('Cycle',500),100,60000))
def address(row,unit=UNIT):
    if unit==DA:
        item=row['Number']
        check(row['Area']=='item' and isinstance(item,str) and 0<len(item)<=110 and item.isprintable() and not any(x in item for x in '"|,') and not item.startswith('='),'Invalid OPC ItemID')
        return '"%s", "", 0'%item
    if unit==S7:
        m=re.fullmatch(r'DB(\d+)\.DB([XBWD])(\d+)(?:\.([0-7]))?',row['Number'])
        check(row['Area']=='DB' and m,'Expected DB7.DBX0.1 or DB7.DBW2')
        db=integer(int(m[1]),1,65535);t=row['Type']
        size=dict(bit='X',byte='B',sbyte='B',word='W',sword='W',float='D',dword='D',sdword='D').get(t)
        check(size==m[2] and (size=='X')==(m[4]!=None),'DB width or bit')
        off=integer(int(m[3]),0,65536-dict(X=1,B=1,W=2,D=4)[size])
        return f"DB{db},D"+dict(X='',B='R',W='W',D='D')[size]+str(off)+('.'+m[4] if m[4] else '')

    area=row['Area']
    check(area in AREAS,'Unsupported area')
    index,base=AREAS[area]
    check(row['Type'] in (['bit'] if index<2 else ['word','sword','dword','sdword','float']),'Expected bit for coils/inputs or word/sword/dword/sdword/float for registers')
    return f"{index}x{base+integer(row['Number'],1,65534 if row['Type'] in ('dword','sdword','float') else 65535)}"
def odk(mode,name='-',arg='-',flag=0,lines=None):
    path=Path(__file__).parent/('wincc%d.exe'%r['sdk'])
    p=subprocess.run([str(path),'tm_'+mode,r['project'],name,arg,str(flag)],cwd=r['bin'],input=lines,
        capture_output=True,encoding='utf8',timeout=220,creationflags=subprocess.CREATE_NO_WINDOW)
    check(p.returncode==0,f'ODK {mode} exited {p.returncode}')
    result=json.loads(p.stdout)
    check(result['ok'] or mode=='batch',str(result))
    return result
def read():
    items=odk('catalog')['items']
    channels=[x for x in items if 'driver' in x]
    links=[x for x in items if 'connection' in x]
    tags=odk('read')['items']
    for t in tags:
        if t['type'] in range(1,len(TYPES)):t['type']=TYPES[t['type']]
    return dict(channels=channels,connections=links,tags=tags)
def table(rows,keys):
    return [dict(zip(keys,row)) for row in rows]
def example():
    return dict(Channels=[dict(Driver=DRIVERS[0])],
        Connections=table([['create','McpLocal22','127.0.0.1',15502,1,0,0]],SCHEMA['Connections']),
        Tags=table([['create','McpFlow22','word','MbDemo22','McpLocal22','holding',5],
                    ['create','McpSpeed22','word','MbDemo22','McpLocal22','input',6],
                    ['create','McpSwitch22','bit','MbDemo22','McpLocal22','coil',7],
                    ['create','McpSetting22','word','Demo22','','','']],SCHEMA['Tags']))
def book(data,inventory=None):
    wb=Workbook();wb.remove(wb.active)
    for name,fields in SCHEMA.items():
        ws=wb.create_sheet(name);ws.append(fields)
        for row in data.get(name,[]):ws.append([row.get(k) for k in fields])
    if inventory is not None:
        ws=wb.create_sheet('Inventory')
        fields='name id type flags group connection address'.split()
        ws.append(fields)
        for t in inventory:ws.append([t[k] for k in fields])
    for ws in wb:
        ws.freeze_panes='A2';ws.auto_filter.ref=ws.dimensions
        for i,col in enumerate(ws.columns,1):
            ws.column_dimensions[get_column_letter(i)].width=min(65,max(14,max(len(str(c.value)) for c in col)+5))
            for c in col:
                if isinstance(c.value,str):c.data_type='s'
                if c.row==1:
                    c.fill=PatternFill('solid',fgColor='174260')
                    c.font=Font(name='Segoe UI',bold=True,color='FFFFFF')
        ws.row_dimensions[1].height=22
    out=Path(r['lab'])/('Tags_'+uuid.uuid4().hex+'.xlsx')
    with out.open('xb') as f:wb.save(f)
    return str(out)
def parse(file):
    raw=Path(file).read_bytes()
    check(len(raw)<=8388608,'Workbook exceeds limit')
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        check(sum(i.file_size for i in z.infolist())<33554432 and len(z.infolist())<400,'Workbook too large')
        check(not any('vbaProject' in x or 'externalLinks/' in x for x in z.namelist()),'External links/macros')
    wb=load_workbook(io.BytesIO(raw),read_only=True,keep_links=False)
    data={}
    try:
        check(set(wb.sheetnames)<=set(SCHEMA)|{'Inventory'},'Unknown sheet')
        for name,fields in SCHEMA.items():
            if name not in wb:continue
            sheet=wb[name];sheet.reset_dimensions()
            data[name]=[]
            for i,row in enumerate(sheet.rows,1):
                check(i<=5001 and len(row)<=32,'Worksheet dimensions')
                check(all(c.data_type not in ('f','e') for c in row),f'{name} row {i}: formula/error')
                cells=[c.value for c in row]
                check(not any(v is not None for v in cells[len(fields):]),'Extra columns')
                if i==1:check(cells[:len(fields)]==fields,f'{name}: expected {fields}')
                elif any(v is not None for v in cells):data[name].append({k:v for k,v in zip(fields,cells) if v is not None})
        return data
    finally:wb.close()

def export(s):
    data={k:[] for k in SCHEMA};links=set()
    for d in dict.fromkeys(x['driver'] for x in s['channels']):
        if d in DRIVERS:data['Channels'].append(dict(Driver=d))
    native={}
    for c in s['connections']:
        n=c['connection']
        if not valid(n):continue
        if c['unit']==S7:
            m=re.fullmatch(r'IP,([0-9.]+),,([0-7]),(\d+),02',c['specific'] or '')
            if m:
                data['S7'].append(dict(Action='update',Name=n,IP=m[1],Rack=int(m[2]),Slot=int(m[3])))
                native[n]=S7
            continue
        if c['unit']==DA:
            m=re.fullmatch(r'([A-Za-z][A-Za-z0-9_.]+); <LOCAL>; 0.00; (\d+); 0; 0',c['specific'] or '')
            if m:
                data['OPCDA'].append(dict(Action='update',Name=n,ProgID=m[1],Cycle=int(m[2])))
                native[n]=DA
            continue
        if c['unit']!=UNIT:continue
        m=re.fullmatch(r'IP-Address=([0-9.]+);IP-Port=(\d+);CPU=(\d+);DA=(\d+);Establish=1;Swap=(\d+)',c['specific'] or '')
        if not m or not valid(c['connection']):continue
        a,b,cpu,d,e=m.groups();links.add(c['connection'])
        data['Connections'].append(dict(Action='update',Name=c['connection'],IP=a,Port=int(b),UnitId=int(d),CPU=int(cpu),Swap=int(e)))
    for t in s['tags']:
        if not valid(t['name']) or t['type'] not in TYPES[1:] or (t['group'] and not valid(t['group'])):continue
        a=dict(Action='update',Name=t['name'],Type=t['type'],Group=t['group'])
        if t['connection'] in native:
            unit=native[t['connection']]
            if unit==S7:
                m=re.fullmatch(r'(DB\d+),D([RWD]?)(\d+(?:\.[0-7])?)',t['address'])
                if not m:continue
                a.update(Connection=t['connection'],Area='DB',Number=m[1]+'.DB'+{'':'X','R':'B','W':'W','D':'D'}[m[2]]+m[3])
            else:
                m=re.fullmatch(r'"([^"]+)", "", 0',t['address'])
                if not m:continue
                a.update(Connection=t['connection'],Area='item',Number=m[1])
            try:check(address(a,unit)==t['address'],'Invalid')
            except ValueError:continue
        elif t['connection']:
            m=re.fullmatch(r'([0123])x(\d+)',t['address'])
            if t['connection'] not in links or not m:continue
            area=list(AREAS)[int(m[1])]
            a.update(Connection=t['connection'],Area=area,Number=int(m[2])-AREAS[area][1])
            try:check(address(a)==t['address'],'Unsupported native address')
            except ValueError:continue
        elif t['flags']&6!=2:continue
        data['Tags'].append(a)
    return data
def plan(data,s):
    check(isinstance(data,dict) and any(data.values()) and set(data)<=set(SCHEMA),'Expected Channels, Connections and/or Tags')
    drivers=set(x['driver'] for x in s['channels'])
    links={x['connection'].lower():x for x in s['connections']}
    tags={x['name'].lower():x for x in s['tags']}
    ops=[];skips=0
    groups={}
    for t in s['tags']:
        if t['group']:groups.setdefault(t['group'].lower(),set()).add((t['group'],t['connection']))
    for sheet,fields in SCHEMA.items():
        rows=data.get(sheet,[]);seen=set()
        check(type(rows)==list and len(rows)<=5000,'Expected up to 5000 rows')
        for i,a in enumerate(rows,2):
            try:
                check(isinstance(a,dict) and set(a)<=set(fields),'Unexpected fields')
                if sheet=='Channels':
                    d=a['Driver'];check(d in DRIVERS,'Unsupported driver')
                    if d not in drivers:ops.append(dict(kind='driver',name=d));drivers.add(d)
                    else:skips+=1
                    continue
                n=a['Name'];check(valid(n),'Invalid name')
                key=n.lower();check(key not in seen,'Duplicate '+n);seen.add(key)
                action=a.get('Action','create')
                check(action in ('create','update'),'Use create or update')
                islink=sheet!='Tags'
                cur=(links if islink else tags).get(key)
                check(cur or action=='create','Missing update target '+n)
                if islink:
                    check(len(n)<=32,"Connection name up to 32 chars")
                    unit,ix={'Connections':(UNIT,0),'S7':(S7,1),'OPCDA':(DA,3)}[sheet]
                    check(DRIVERS[ix] in drivers,'Add '+DRIVERS[ix]+' to Channels')
                    text=native_conn(a,unit)
                    if cur:
                        check(cur['unit']==unit and cur['connection']==n,'Wrong connection or unit')
                        if cur['specific']==text:skips+=1;continue
                        check(action=='update','Connection already exists')
                    ops.append(dict(kind='connection',unit=unit,name=n,action=action,specific=text))
                    links[key]=dict(unit=unit,connection=n,specific=text)
                else:
                    t=a['Type'];check(t in TYPES[1:],'Unsupported type')
                    c=a.get('Connection','');g=a.get('Group','')
                    check(g=='' or valid(g),'Invalid group')
                    if c:
                        link=links.get(c.lower())
                        check(link and link['connection']==c and link['unit'] in MODES,'Unsupported connection')
                        addr=address(a,link['unit'])
                    else:
                        check(a.get('Area','')==a.get('Number','')=='','Internal tag with address')
                        addr=''
                    if g:
                        members=groups.setdefault(g.lower(),set())
                        check(not members or (g,c) in members,'Group owned by a different connection')
                        if not members:
                            if c:ops.append(dict(kind='group',name=g,connection=c))
                            members.add((g,c))
                    new=dict(name=n,connection=c,address=addr,group=g,type=t)
                    if cur:
                        check(cur['name']==n and cur['flags']&6==(4 if c else 2) and cur['connection']==c,'Cannot change connection or scope')
                        if all(cur[k]==v for k,v in new.items()):skips+=1;continue
                        check(cur['group']==g,'Moving tags across groups is unsupported')
                        check(action=='update' and cur['type']==t,'Conflict or type change')
                        check(cur['flags'] in (3221225474,3221225476),'Nonstandard tag flags')
                    ops.append(dict(kind='tag',action=action,**new))
            except Exception as e:raise ValueError(f'{sheet} row {i}: {e}') from e
    return ops,skips

def apply(ops):
    lines=[]
    for x in ops:
        if x['kind']=='driver':odk('driver',x['name']+'.chn')
        elif x['kind']=='group':odk('group',x['name'],x['connection'])
        elif x['kind']=='connection':odk(MODES[x['unit']],x['name'],x['specific'],int(x['action']=='update'))
        else:lines.append('|'.join([x[k] for k in ('action','name','connection','address','group')]+[str(TYPES.index(x['type']))]))
    if lines:
        result=odk('batch',lines='\n'.join(lines)+'\n')
        check(result['ok'] and result['done']==len(lines),str(result))
def maintenance(s,a):
    action=a['action'];name=a['name']
    check(valid(name) and action in ('remove','unlink'),'Invalid action/name')
    ts={t['name']:t for t in s['tags']}
    links={c['connection']:c for c in s['connections']}
    if action=='unlink':
        check(name in links and links[name]['unit'] in MODES and not links[name]['count'] and not any(t['connection']==name for t in ts.values()),'Expected an empty supported connection')
        target=links[name]
    else:
        check(name in ts and ts[name]['flags'] in (3221225474,3221225476),'Only user tags with standard flags')
        target=ts[name]
        check(not target['connection'] or links[target['connection']]['unit'] in MODES,'Unsupported driver')

    token=sha([r['project'],s,a])
    if not r['expectedHash']:return dict(preview=True,planHash=token,operation=a,target=target,warning='References in scripts and screens will not be repaired')
    check(token==r['expectedHash'],'Changed configuration')
    history=Path(r['lab'])/('TagPlan_'+uuid.uuid4().hex+'.json')
    history.write_text(json.dumps(dict(before=s,operations=[a]),ensure_ascii=False),encoding='utf8')
    odk(action,name)
    after=read()
    names={t['name']:t for t in after['tags']}
    if action=='unlink':check(not any(c['connection']==name for c in after['connections']),'Still connected')
    else:
        check(name not in names,'Tag still present')

    return dict(verified=True,journal=str(history),operation=a)
def main():
    s=read()
    if r['mode']=='maintenance':return maintenance(s,r['changes'])
    if r['mode']=='audit30':return dict(tags=s['tags'],connections=s['connections'],total=len(s['tags']))
    if r['mode']=='catalog':
        q=r['filter'].casefold();offset=r['offset']
        hits=[t for t in s['tags'] if any(q in t[k].casefold() for k in ('name','group','connection','address'))]
        return dict(channels=s['channels'],connections=s['connections'],total=len(hits),tags=hits[offset:offset+100],
            available=[d for d in DRIVERS if (Path(r['bin'])/(d+'.chn')).is_file()])
    if r['mode']=='template':return dict(file=book(example()))
    if r['mode']=='export':return dict(file=book(export(s),s['tags']),total=len(s['tags']))
    data=parse(r['workbook']) if r['workbook'] else r['changes']
    ops,skipped=plan(data,s)
    token=sha([r['project'],data,s,ops])
    info=dict(planHash=token,changes=len(ops),skipped=skipped,first=ops[:25])
    if not r['expectedHash']:return dict(preview=True,**info)
    check(r['expectedHash']==token,'Changed source/project. Preview again.')
    if not ops:return dict(verified=True,**info)
    history=Path(r['lab'])/('TagPlan_'+uuid.uuid4().hex+'.json')
    history.write_text(json.dumps(dict(before=s,operations=ops),ensure_ascii=False,indent=2),encoding='utf8')
    try:
        apply(ops)
        remaining,_=plan(data,read())
        check(not remaining,'Readback differs: '+str(remaining[:2]))
    except Exception as e:raise ValueError(f'Possible partial import, inspect {history}: {e}') from e
    return dict(verified=True,journal=str(history),**info)
if __name__=='__main__':
    try:
        r=json.load(sys.stdin)
        print(json.dumps(main(),ensure_ascii=False))
    except Exception as e:sys.exit(str(e)[:1000])
