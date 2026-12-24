"""WinCC Classic Graphics Designer automation. Operates only on a private staged document."""
import json, os, sys, re, shutil
from pathlib import Path
import win32com.client as com

TYPES = set(("HMIRectangle HMIRoundRectangle HMIEllipse HMICircle HMILine HMIPolyLine HMIPolygon "
             "HMIFaceplateObject HMIStaticText HMIButton HMIIOField HMIPictureWindow HMIBarGraph HMIGraphicObject "
             "HMICheckBox HMISlider HMITextList HMICircularArc").split())
FIELDS = {
 "expectType":"name type", "add":"name type values", "set":"name values", "screen":"values", "rename":"name to",
 "delete":"name", "duplicate":"name to values", "group":"name names", "ungroup":"name",
 "arrange":"names command", "bind":"name property tag indirect cycle", "unbind":"name property",
 "script":"name event language code", "unlink":"name event", "link":"name event source destination",
 "move":"names dx dy", "expression":"name property code result trigger", "activeX":"name progId values", "points":"name points",
 "dynamicScript":"name property language code trigger", "translation":"name field lcid text",
 "bacScreen":"name code trigger", "layer":"number label", "series":"name action index title archive tag yTag values", "alarmFilter":"name scope min max start end clear"
}
ARRANGE=set("AlignBottom AlignTop AlignRight AlignLeft CenterHorizontally CenterVertically EvenlySpaceHorizontally EvenlySpaceVertically SameHeight SameWidth SameWidthAndHeight BringToFront SendToBack ForwardOneLevel BackwardOneLevel FlipHorizontally FlipVertically".split())
def need(ok,msg):
    if not ok: raise ValueError(msg)

def name(v):
    need(isinstance(v,str) and 0<len(v)<=255 and v==v.strip() and not re.search(r'[\x00-\x1f]',v),"Invalid object name")
    return v

def scalar(v):
    return v is None or type(v) in (bool,int,float,str)

def norm(v):
    return v.replace('\r\n','\n').replace('\r','\n').rstrip('\n') if isinstance(v,str) else v

def code_text(v):
    return norm(v).lstrip('\n')

def lookup(d,n):
    o=d.HMIObjects(name(n))
    need(o.ObjectName.value==n,"Object name mismatch")
    return o

def prop(o,k):
    need(isinstance(k,str) and re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]*',k) and
         k.lower() not in {'pdlprotection','passwordlevel','objectname','datalanguage','lastchange','operation','webaware'},
         'Unsupported or protected property: '+str(k))
    q=o.Properties(k)
    need(q.Name.casefold()==k.casefold(),'Property mismatch')
    return q

def link_info(x):
    return dict(type=x.Type,object=x.ObjectName,property=x.AutomationName)

# Only these local, registered Siemens controls are supported for creation.
CONTROLS={
 'CCAxUserAdminControl.AxUserAdminControl.1':('{62AF03C3-D969-4000-BA92-91B4C0F98B87}','CCAxUserAdminControl.dll'),
 'CCAxAlarmControl.AxAlarmControl.1':('{1258E949-15EE-44E5-B1F4-2B058700C548}','CCAxAlarmControl.dll'),
 'CCAxBarChartControl.AxBarChartControl.1':('{BFF0B3BD-D438-4C11-2791-FC44613CC4B8}','CCAxBarChartControl.dll'),
 'CCAxFunctionTrendControl.AxFunctionTrendControl.1':('{078A1E81-A63E-43B5-BBD4-E79BB808151D}','CCAxFunctionTrendControl.dll'),
 'CCAxOnlineTableControl.AxOnlineTableControl.1':('{8CFD8D8B-742A-4355-9D56-4DA1FB3496C9}','CCAxOnlineTableControl.dll'),
 'CCAxOnlineTrendControl.AxOnlineTrendControl.1':('{A812164C-1A37-4754-AD53-66D5E2D47B18}','CCAxOnlineTrendControl.dll'),
 'XGAUGE.XGaugeCtrl.1':('{190EE2A3-61C2-11D0-88BC-00608CC84109}','CCGauge.ocx'),
 'DACLOCK.DaclockCtrl.1':('{5F542180-07C3-11CF-B847-00608CC84109}','daclock.ocx'),
 'PBUTTON.PbuttonCtrl.1':('{228E8B60-B47A-11CE-94AD-00608CC84109}','PBUTTON.ocx'),
 'SLIDER.SliderCtrl.1':('{9F937900-BF64-11CE-94AD-00608CC84109}','Slider.ocx')
}
def control(pid):
    import winreg as reg
    need(pid in CONTROLS,'Unsupported Siemens control')
    cls,file=CONTROLS[pid]
    def default(key):
        with reg.OpenKey(reg.HKEY_CLASSES_ROOT,key,0,reg.KEY_READ|reg.KEY_WOW64_32KEY) as h:
            return reg.QueryValueEx(h,'')[0]
    need(default(pid+r'\CLSID').upper()==cls,'Control CLSID mismatch')
    path=Path(default('CLSID\\'+cls+r'\InprocServer32'))
    expected=Path(os.environ['CommonProgramFiles(x86)'])/'Siemens'/'BIN'/file
    need(path.resolve(strict=True)==expected.resolve(strict=True),'Unexpected OCX path')
    return pid

def syntax(y):
    import pythoncom as c
    ok=com.VARIANT(c.VT_BOOL|c.VT_BYREF,False)
    msg=com.VARIANT(c.VT_BSTR|c.VT_BYREF,'')
    # The typelib describes the two output pointers as [in].
    y._oleobj_.Invoke(113,0,1,True,ok,msg)
    return dict(ok=bool(ok.value),message=msg.value or '')

def mapping(y):
    mode=y.ResultType
    if mode==1:
        col=y.AnalogResultInfos
        # WinCC enumerates ElseCase as the last, synthetic row.
        rows=[dict(to=v.RangeTo,value=v.value) for v in col]
        return dict(mode='analog',ranges=rows[:-1],otherwise=col.ElseCase)
    if mode==2:
        b=y.BinaryResultInfo
        return dict(mode='bool',positive=b.PositiveValue,negative=b.NegativeValue)
    if mode==3:
        b=y.BitResultInfo
        return dict(mode='bit',bit=b.BitNumber,positive=b.BitSetValue,negative=b.BitNotSetValue)
    return dict(mode='direct' if mode==0 else mode)

def configure(y,spec):
    mode=spec['mode']
    y.ResultType={'analog':1,'bool':2,'direct':0}[mode]
    if mode=='analog':
        rows=spec['ranges']
        need(isinstance(rows,list) and 1<=len(rows)<=128,'Expected 1..128 ranges')
        col=y.AnalogResultInfos
        prev=None
        for row in rows:
            limit=row['to']
            need(type(limit) in (int,float) and (prev is None or prev<limit),'Thresholds must increase')
            col.Add(limit,row['value'])
            prev=limit
        col.ElseCase=spec['otherwise']
    elif mode=='bool':
        b=y.BinaryResultInfo
        b.PositiveValue=spec['positive']
        b.NegativeValue=spec['negative']
    need(mapping(y)==spec,'Result mapping mismatch: '+str(mapping(y))[:240])

def compiled(y):
    need(y.Compiled,'WinCC Compiled=False: '+str(y.Prototype))

def audit(d,n,recompile):
    rows=[]
    def inspect(o,path):
        def record(y,kind,slot,expr=False):
            item=dict(object=path,kind=kind,slot=slot,compiled=bool(y.Compiled))
            if expr:
                item.update(language='expression',syntax=syntax(y))
            else:
                item.update(language='vbs' if y.ScriptType==0 else 'c',prototype=y.Prototype)
                if recompile:
                    item['previousCompiled']=item['compiled']
                    try:
                        code=y.SourceCode
                        y.SourceCode=code
                        need(code_text(y.SourceCode)==code_text(code),'Source changed during compilation')
                        item['compiled']=bool(y.Compiled)
                    except Exception as ex:
                        item.update(compiled=False,error=str(ex)[:240])
            item['ok']=item['compiled'] and item.get('syntax',{}).get('ok',True)
            rows.append(item)
        for q in o.Properties:
            try:
                state=q.DynamicStateType
                if state in (3,4):record(q.Dynamic,'property',q.Name,state==4)
            except Exception as e:rows.append(dict(object=path,slot=q.Name,ok=False,error=str(e)[:160]))
        for ev in o.Events:
            if not ev.Actions.Count:continue
            for a in ev.Actions:
                if a.ActionType==1:record(a,'event',ev.EventName)
        if o is not d and o.Type=='HMIGroup':
            for child in o.GroupedHMIObjects:inspect(child,path+'/'+child.ObjectName.value)
    if n:inspect(lookup(d,n),n)
    else:
        inspect(d,'@screen')
        for o in d.HMIObjects:inspect(o,o.ObjectName.value)
    failed=sum(not v['ok'] for v in rows)
    return dict(recompileRequested=recompile,checked=len(rows),failed=failed,ok=bool(rows) and not failed,items=rows)


def actions(o):
    result={}
    for ev in o.Events:
        if ev.Actions.Count:
            items=[]
            for a in ev.Actions:
                if a.ActionType==1:
                    items.append(dict(language='vbs' if a.ScriptType==0 else 'c',code=code_text(a.SourceCode),compiled=bool(a.Compiled)))
                elif a.ActionType==2:
                    items.append(dict(source=link_info(a.SourceLink),destination=link_info(a.DestinationLink)))
                else: items.append(dict(type=a.ActionType))
            result[ev.EventName]=items
    return result

def trigger(y):
    t=y.Trigger
    if t.Type==1:return dict(type=1,tags=[dict(tag=v.VarName,cycle=v.CycleType) for v in t.VariableTriggers])
    if t.Type==2:return dict(type=2,cycle=t.CycleType)
    return dict(type=t.Type)

def dynamics(q):
    state=q.DynamicStateType
    if not state:return None
    y=q.Dynamic
    if state in (1,2):return dict(state=state,tag=y.VarName,cycle=y.CycleType)
    if state==3:return dict(state=state,language='vbs' if y.ScriptType==0 else 'c',code=code_text(y.SourceCode),trigger=trigger(y),compiled=bool(y.Compiled))
    if state==4:return dict(state=state,code=norm(y.SourceCode),trigger=trigger(y),result=mapping(y),compiled=bool(y.Compiled))
    return dict(state=state)

def properties(o):
    result={}
    for q in o.Properties:
        k=q.Name
        if k.lower() in ('pdlprotection','passwordlevel'):continue
        try:
            v=q.value
            item={'value':v if scalar(v) else None}
            if hasattr(q,'IsPublished'):
                try:item.update(published=bool(q.IsPublished),dynamicable=bool(q.IsDynamicable))
                except Exception:pass
            dyn=dynamics(q)
            if dyn:item['dynamic']=dyn
            result[k]=item
        except Exception:result[k]={'unavailable':True}
    return result

def vertices(o):
    idx=o.Index.value
    count=o.PointCount.value
    poly=o.Type=='HMIPolygon'
    points=[]
    try:
        # The final polygon index is inaccessible at the current PointCount.
        # Designer works on a private PDL copy. Remove the temporary extra vertex.
        if poly:o.PointCount.value=count+1
        for i in range(1,count+1):
            o.Index.value=i
            points.append([o.ActualPointLeft.value,o.ActualPointTop.value])
        return points
    finally:
        if poly:o.PointCount.value=count
        o.Index.value=idx

def brief(o):
    item={'name':o.ObjectName.value,'type':o.Type}
    for k in ('Left','Top','Width','Height','Layer','Visible','Text'):
        try:
            v=o.Properties(k).value
            if scalar(v):item[k]=v[:500] if isinstance(v,str) else v
        except Exception:pass
    if o.Type=='HMIFaceplateObject':item['typeFile']=o.Properties('FaceplateType').value
    if o.Type=='HMIActiveXControl':item['progId']=o.ProgID
    if o.Type=='HMIGroup':item['members']=[x.ObjectName.value for x in o.GroupedHMIObjects]
    if o.Type in ('HMIPolyLine','HMIPolygon'):item['points']=vertices(o)
    return item

def translations(o):
    out={}
    for k,attr in [('Text','LDTexts'),('ToolTipText','LDToolTipTexts')]:
        if hasattr(o,attr):
            out[k]={str(z.LanguageID):norm(z.DisplayName) for z in getattr(o,attr)}
    return out

def layers(d):
    return {str(v.Number):v.Name for v in d.Layers}

SERIES={'CCAx'+x+'Control.Ax'+x+'Control.1':k for x,k in
        [('OnlineTrend','Trend'),('FunctionTrend','Trend'),('OnlineTable','ValueColumn'),('BarChart','Bar')]}
def archives(project,view="archives"):
    import subprocess
    root=Path(os.environ['ProgramFiles'])/'Microsoft SQL Server'/'Client SDK'/'ODBC'
    exe=next(iter(sorted(root.glob('*/Tools/Binn/SQLCMD.EXE'),reverse=True)),None)
    need(exe,'Local sqlcmd not found')
    def query(db,sql):
        import tempfile
        with tempfile.TemporaryDirectory() as temp:
            out=Path(temp)/"rows.txt"
            p=subprocess.run([str(exe),'-X','-S',r'.\WINCC','-E','-C','-l','4','-t','10','-d',db,'-b','-y','0','-w','65535','-u','-o',str(out),'-Q','SET NOCOUNT ON; '+sql],capture_output=True,timeout=18)
            need(p.returncode==0,'WinCC archive metadata unavailable')
            return json.loads(out.read_text(encoding='utf-16').lstrip('\ufeff').replace('\r','').replace('\n','').strip() or '[]')
    files=query('master',"SELECT db_name(database_id) AS db,physical_name AS path FROM sys.master_files WHERE file_id=1 AND db_name(database_id) LIKE 'CC[_]%' FOR JSON PATH")
    mdf=Path(project).with_suffix('.mdf')
    names=[r['db'] for r in files if Path(r['path'])==mdf and re.fullmatch(r'CC_[\w-]+',r['db'])]
    need(len(names)==1,'Project MDF not matched to one local WinCC database')
    if view=='users':
        return query(names[0],"SELECT ID AS id,RTRIM(NAME) AS name,GRPID AS groupId,EXPTIME AS timeout,FLAGS AS flags FROM PW_USER ORDER BY ID FOR JSON PATH")
    if view=='rights':
        return query(names[0],"SELECT ID AS id,LINENUM AS line,WHOLELINEPERM AS permission FROM PW_PERM WHERE WHOLELINEPERM<>0 ORDER BY ID,LINENUM FOR JSON PATH")
    if view=='structures':
        return query(names[0],"SELECT VARIABLETYPEID AS id,VARIABLETYPENAME AS name,VARIABLETYPELENGTH AS size,(SELECT UTYPEMEMBERNAME AS name,UTYPEMEMBER_VARTYPEID AS code,OSDATASIZE AS size,ASOFFSET AS offset, VARFLAGS AS flags FROM MCPTUTYPESTRUCTMEMBER m WHERE m.VARIABLETYPEID=t.VARIABLETYPEID ORDER BY UTYPEMEMBERNR FOR JSON PATH) AS members FROM MCPTVARIABLETYPE t WHERE VARIABLETYPECLASS='STRUCTURE' ORDER BY VARIABLETYPEID FOR JSON PATH")
    return query(names[0],'SELECT ARCNAME AS archive,VARNAME AS tag,PROCVARNAME AS source FROM [dbo].[PDE#Tags] ORDER BY ARCNAME,VARNAME FOR JSON PATH')

def series(o):
    if o.Type!='HMIActiveXControl' or o.ProgID not in SERIES:return []
    k=SERIES[o.ProgID]
    fields=['Name','Visible','Provider']
    fields+=['TagNameX','TagNameY'] if 'FunctionTrend' in o.ProgID else ['TagName']
    if k!='ValueColumn':fields+=['Color','Label','LineWidth','LineStyle']
    def get(key):return o.Properties(k+key).value
    cursor=o.Properties(k+'Index')
    count=get('Count')
    if count==0:return []
    need(0<count<=256,'Series count outside supported range')
    old=cursor.value
    rows=[]
    try:
        for i in range(count):
            cursor.value=i
            rows.append({key:get(key) for key in fields})
    finally:cursor.value=old
    return rows

def change_series(o,op,catalog):
    k=SERIES[o.ProgID]
    rows=series(o)
    action=op.get('action','update')
    i=op.get('index',0)
    def write(key,v):
        p=o.Properties(k+key)
        need(not p.DynamicStateType,'Property already dynamic: '+key)
        p.value=v
    if action=='add':
        i=len(rows)
        need(i<256 and 'title' in op,'Specify title for new series')
        write('Add',name(op['title']))
    else:
        need(type(i)==int and 0<=i<len(rows),'Bad series index')
    write('Index',i)
    if action=='remove':
        need(len(rows)>1 and set(op)=={'op','action','name','index'},'Cannot remove last series or combine with edits')
        write('Remove',rows[i]['Name'])
        need(series(o)==rows[:i]+rows[i+1:],'Series removal mismatch')
        return
    need(action in ('update','add'),'Unsupported series operation')
    values=op.get('values',{})
    need(isinstance(values,dict) and set(values)<=set(['Visible'] if k=='ValueColumn' else ['Visible','Color','LineWidth','LineStyle','Label']),'Unsupported series style')
    wanted=dict(values)
    if 'title' in op:
        wanted['Name']=name(op['title'])
        if action!='add':write('Rename',wanted['Name'])
    if 'tag' in op or 'archive' in op or 'yTag' in op:
        xy='FunctionTrend' in o.ProgID
        need(xy==('yTag' in op),'XY series needs tag and yTag')
        arc=op.get('archive')
        wanted['Provider']=1 if arc else 2
        write('Provider',wanted['Provider'])
        for key,tag in ([('TagNameX',op['tag']),('TagNameY',op['yTag'])] if xy else [('TagName',op['tag'])]):
            name(tag)
            need('\\' not in tag,'Use separate archive and tag')
            if arc:need((name(arc),tag) in catalog,'Archive tag not found: '+tag)
            wanted[key]=(arc+'\\' if arc else '')+tag
            write(key,wanted[key])
    for key,v in values.items():
        need(scalar(v) and v is not None,'Invalid style')
        write(key,v)
    end=series(o)
    need(wanted and len(end)==len(rows)+(action=='add') and all(end[i][k]==v for k,v in wanted.items()),'Series mismatch')
    need(all(end[j]==v for j,v in enumerate(rows) if j!=i),'Another series changed')

def alarm_filter(o,op,changed):
    need(o.ProgID=='CCAxAlarmControl.AxAlarmControl.1','Expected Alarm Control')
    key={'fixed':'DefaultMsgFilterSQL','user':'MsgFilterSQL'}[op.get('scope','fixed')]
    parts=[]
    for field,sign in [('min','>='),('max','<=')]:
        if field in op:
            v=op[field]
            need(type(v)==int and 0<=v<=2147483647,'Invalid message number')
            parts.append('MSGNR '+sign+' '+str(v))
    import datetime
    for field,sign in [('start','>='),('end','<=')]:
        if field in op:
            v=op[field]
            need(isinstance(v,str) and datetime.datetime.strptime(v,'%Y-%m-%d %H:%M:%S').strftime('%Y-%m-%d %H:%M:%S')==v,'Invalid DATETIME')
            parts.append("DATETIME "+sign+" '"+v+"'")
    if 'start' in op and 'end' in op:need(op['start']<=op['end'],'Inverted interval')
    need(op.get('min',0)<=op.get('max',2147483647),'Inverted bounds')
    need((bool(parts) and 'clear' not in op) or (not parts and op.get('clear') is True),'Provide bounds or clear=true')
    set_values(o,{key:' AND '.join(parts)},changed)





def inventory(d,r):
    if r.get('name'):
        o=lookup(d,r['name'])
        return dict(object=brief(o),series=series(o),properties=properties(o),events=actions(o),translations=translations(o),
                    eventNames=[ev.EventName for ev in o.Events])
    start=r.get('offset',0)
    query=r.get('filter','').casefold()
    items=[]
    count=0
    for o in d.HMIObjects:
        if query and query not in (o.ObjectName.value+' '+o.Type).casefold():continue
        if count>=start and len(items)<100:items.append(brief(o))
        count+=1
    return dict(total=count,items=items,screen=properties(d),layers=layers(d))

def select(d,names):
    need(isinstance(names,list) and 1<=len(names)<=500 and len(set(names))==len(names),'Invalid selection')
    d.Selection.DeselectAll()
    for n in names:lookup(d,n).Selected=True
    need(d.Selection.Count==len(names),'Selection mismatch')

def event(o,k):
    return next(ev for ev in o.Events if ev.EventName==k)

def write_link(y,desc):
    need(isinstance(desc,dict) and set(desc)<=set(('type','object','property')) and type(desc['type'])==int and 0<=desc['type']<=4,'Invalid link')
    y.Type=desc['type']
    y.ObjectName=desc['object']
    if desc.get('property'):y.AutomationName=desc['property']
    need(link_info(y)==dict(type=desc['type'],object=desc['object'],property=desc.get('property','')),'Link mismatch')

def set_values(o,values,changed):
    need(isinstance(values,dict) and values,'Empty properties')
    for key,v in values.items():
        q=prop(o,key)
        need(scalar(v) and v is not None and (not isinstance(v,str) or len(v)<=65536 and '\0' not in v),'Invalid value')
        need(not q.DynamicStateType,'Unbind a dynamic property first: '+key)
        q.value=v
        changed.add(key)
    for key,v in values.items():
        actual=prop(o,key).value
        need(norm(actual)==norm(v),f'{key}: WinCC returned {actual!r}, expected {v!r}')

def apply(d,ops,catalog):
    touched={}
    for number,op in enumerate(ops,1):
        try:
            key=op['op']
            need(key in FIELDS and set(op)<=set(FIELDS[key].split()+['op']),'Unknown operation or field')
            n=op.get('name')
            if key=='expectType':
                need(lookup(d,n).Type==op['type'],'Unexpected object type')
                continue
            if key=='layer':
                layer=next(v for v in d.Layers if v.Number==op['number'])
                layer.Name=name(op['label'])
                need(layer.Name==op['label'],'Layer mismatch')
                touched.setdefault('',set()).add('@layers')
                continue
            if key=='screen':
                set_values(d,op['values'],touched.setdefault('',set()))
                continue
            if key in ('arrange','move'):
                select(d,op['names'])
                if key=='arrange':
                    need(op['command'] in ARRANGE,'Invalid arrangement')
                    getattr(d.Selection,op['command'])()
                else:
                    for target in op['names']:
                        o=lookup(d,target)
                        set_values(o,dict(Left=o.Left.value+op['dx'],Top=o.Top.value+op['dy']),touched.setdefault(target,set()))
                d.Selection.DeselectAll()
                continue
            name(n)
            if key=='bacScreen':
                need(re.fullmatch(r'McpBac_[A-Za-z_][A-Za-z_0-9]{0,79}',n),'BAC name')
                prefix="' MCP BAC "+n+" "
                exists=any(z.ObjectName.value.casefold()==n.casefold() for z in d.HMIObjects)
                if exists:
                    obj=lookup(d,n)
                    q=prop(obj,'Visible')
                    need(obj.Type=='HMIStaticText' and q.DynamicStateType==3 and code_text(q.Dynamic.SourceCode).startswith(prefix),'Not a managed BAC object')
                    q.DeleteDynamic()
                    if not op['trigger']:
                        obj.Delete()
                        need(not any(z.ObjectName.value==n for z in d.HMIObjects),'BAC still present')
                        touched.pop(n,None)
                        continue
                else:
                    need(op['trigger'],'No binding on this screen')
                    obj=d.HMIObjects.AddHMIObject(n,'HMIStaticText')
                    set_values(obj,dict(Text='',Width=2,Height=2,Left=0,Top=0),touched.setdefault(n,set()))
                need(op['code'].startswith(prefix),'BAC marker')
                op=dict(op,property='Visible',language='vbs')
                key='dynamicScript'
            if key in ('add','activeX','duplicate','rename','group'):
                dest=name(op['to']) if key in ('duplicate','rename') else n
                need(not any(z.ObjectName.value.casefold()==dest.casefold() for z in d.HMIObjects),'Duplicate name')
                if key=='activeX':
                    pid=control(op['progId'])
                    o=d.HMIObjects.AddActiveXControl(n,pid)
                    need(o.Type=='HMIActiveXControl' and o.ProgID==pid,'Control mismatch')
                elif key=='add':
                    need(op['type'] in TYPES,'Unsupported object type')
                    o=d.HMIObjects.AddHMIObject(n,op['type'])
                    need(o.Type==op['type'],'Unexpected type')
                elif key=='group':
                    need(len(op['names'])>=2,'Select at least two objects')
                    select(d,op['names'])
                    o=d.Selection.CreateGroup()
                    o.ObjectName.value=dest
                elif key=='duplicate':
                    select(d,[n])
                    d.Selection.DuplicateSelection()
                    need(d.Selection.Count==1,'Duplicate failed')
                    o=next(iter(d.Selection))
                    o.ObjectName.value=dest
                else:
                    lookup(d,n).ObjectName.value=dest
                    if n in touched:touched[dest]=touched.pop(n)
                d.Selection.DeselectAll()
                n=dest
            o=lookup(d,n)
            changed=touched.setdefault(n,set())
            if key in ('add','activeX','set','duplicate'):
                if 'values' in op or key=='set':set_values(o,op['values'],changed)
            elif key in ('delete','ungroup'):
                if key=='delete':o.Delete()
                else:o.UnGroup()
                need(not any(z.ObjectName.value==n for z in d.HMIObjects),'Object still present')
                touched.pop(n,None)
            elif key=='series':
                change_series(o,op,catalog)
                changed.add('@series')
            elif key=='alarmFilter':alarm_filter(o,op,changed)
            elif key=='translation':
                field=op['field']
                lcid=op['lcid']
                need(type(lcid)==int and 0<lcid<64000 and isinstance(op['text'],str),'Invalid language or text')
                col=getattr(o,{'Text':'LDTexts','ToolTipText':'LDToolTipTexts'}[field])
                z=next((z for z in col if z.LanguageID==lcid),None)
                if z is None:col.Add(lcid,op['text'])
                else:z.DisplayName=op['text']
                need(translations(o)[field][str(lcid)]==norm(op['text']),'Translation mismatch')
                changed.add('@translations')
            elif key=='points':
                pts=op['points']
                need(o.Type in ('HMIPolyLine','HMIPolygon') and isinstance(pts,list)
                    and (3 if o.Type=='HMIPolygon' else 2)<=len(pts)<=500,'Invalid polyline or polygon')
                o.PointCount.value=len(pts)+int(o.Type=="HMIPolygon")
                for i,(left,top) in enumerate(pts,1):
                    need(type(left)==type(top)==int and max(abs(left),abs(top))<=32767,'Invalid point')
                    o.Index.value=i
                    o.ActualPointLeft.value=left
                    o.ActualPointTop.value=top
                if o.Type=='HMIPolygon':o.PointCount.value=len(pts)
                need(vertices(o)==pts,'Vertex mismatch')
            elif key in ('bind','unbind','expression','dynamicScript'):
                k=op['property']
                q=prop(o,k)
                if key=='unbind':
                    need(q.DynamicStateType in (1,2,3,4),'No editable dynamic')
                    q.DeleteDynamic()
                    need(q.DynamicStateType==0,'Dynamic still present')
                else:
                    need(q.IsDynamicable and not q.DynamicStateType,'Property unavailable or already dynamic')
                    if key=='bind':
                        mode=int(bool(op.get('indirect',False)))
                        y=q.CreateDynamic(mode,name(op['tag']))
                        if 'cycle' in op:y.CycleType=op['cycle']
                        need(y.VarName==op['tag'] and q.DynamicStateType==mode+1 and ('cycle' not in op or y.CycleType==op['cycle']),'Tag mismatch')
                    elif key=='dynamicScript':
                        try:q.CreateDynamic({'c':2,'vbs':3}[op['language']],op['code'])
                        except Exception as e:raise ValueError('WinCC rejected '+op['language']+' dynamic '+k) from e
                        compiled(q.Dynamic)
                        need(q.DynamicStateType==3 and code_text(q.Dynamic.SourceCode)==code_text(op['code']),'Script mismatch')
                    else:
                        try:q.CreateDynamic(4,op['code'])
                        except Exception as ex:raise ValueError('WinCC CheckSyntax: expression rejected') from ex
                        need(q.DynamicStateType==4 and q.Dynamic is not None,'WinCC CheckSyntax: expression rejected by Designer')
                        status=syntax(q.Dynamic)
                        need(status['ok'],'WinCC CheckSyntax: '+status['message'])
                        need(q.DynamicStateType==4 and norm(q.Dynamic.SourceCode)==norm(op['code']),'Expression mismatch')
                        if 'result' in op:configure(q.Dynamic,op['result'])
                        compiled(q.Dynamic)
                    if key in ('dynamicScript','expression'):
                        if 'trigger' in op:
                            spec=op['trigger']
                            t=q.Dynamic.Trigger
                            need(spec['type'] in (1,2,3,4),'Invalid trigger')
                            if spec['type']!=1:t.Type=spec['type']
                            if spec['type']==1:
                                need(0<len(spec['tags'])<=100,'Specify variable triggers')
                                for v in spec['tags']:t.VariableTriggers.Add(name(v['tag']),v['cycle'])
                            if t.Type==2:t.CycleType=spec['cycle']
                            need(trigger(q.Dynamic)==spec,'Trigger mismatch')
                changed.add(k)
            elif key in ('script','unlink','link'):
                ev=event(o,op['event'])
                if key=='unlink':
                    need(ev.Actions.Count==1,'Expected one action')
                    next(iter(ev.Actions)).Delete()
                    need(ev.Actions.Count==0,'Action still present')
                else:
                    need(ev.Actions.Count==0,'Remove the old event action explicitly first')
                    if key=='script':
                        a=ev.Actions.AddAction({'c':0,'vbs':1}[op['language']])
                        try:a.SourceCode=op['code']
                        except Exception as e:raise ValueError('WinCC rejected '+op['language']+' event '+op['event']) from e
                        compiled(a)
                        need(code_text(a.SourceCode)==code_text(op['code']),'Script mismatch')
                    else:
                        a=ev.Actions.AddAction(2)
                        write_link(a.SourceLink,op['source'])
                        write_link(a.DestinationLink,op['destination'])
                changed.add('@events')
        except Exception as exc:raise ValueError(f'Operation {number} ({op.get("op")}) failed: {exc}') from exc
    return touched

def snapshot(d,touched):
    result={'objects':[brief(o) for o in d.HMIObjects],'changes':{}}
    for n,keys in touched.items():
        o=lookup(d,n) if n else d
        item={}
        for k in keys:
            if k=='@series':item[k]=series(o)
            elif k=='@events':item[k]=actions(o)
            elif k=='@translations':item[k]=translations(o)
            elif k=='@layers':item[k]=layers(d)
            else:
                q=prop(o,k)
                item[k]=dict(value=norm(q.value),dynamic=dynamics(q))
        result['changes'][n]=item
    return result

def check_app(a,p):
    need(a.IsConnectedToProject and os.path.normcase(a.ProjectName)==os.path.normcase(p),'Designer project mismatch')
    need(not a.Visible,'Close the visible Graphics Designer first')
    need(all(z.Name.upper() in ('@GLOBAL.PDT','@PROJECT.PDT') and not z.Modified for z in a.Documents),'Open or modified documents')

def local_resource(r,filename,ext):
    need(re.fullmatch(r'[\w][\w -]{0,110}\.'+ext,filename,re.I),'Local '+ext+' name required')
    f=Path(r['project']).parent/'GraCS'/filename
    need(f.is_file() and not f.is_symlink() and f.resolve()==f.absolute() and filename.lower()!=r['screen'].lower(),'Missing or recursive '+ext)

def published_interface(d):
    result=[]
    def walk(o,path):
        for p in o.Properties:
            try:published=bool(p.IsPublished)
            except Exception:continue
            if published:result.append((path,p.Name,bool(p.IsDynamicable)))
        if o.Type=='HMIGroup':
            for member in o.GroupedHMIObjects:walk(member,path+'/'+member.ObjectName.value)
    for o in d.HMIObjects:walk(o,o.ObjectName.value)
    return sorted(result)

def run(r):
    if r['mode']=='archives':return archives(r['project'])
    a=com.Dispatch('Grafexe.Application')
    check_app(a,r['project'])
    if r['mode']=='idle':return {'idle':True}
    path=r['file']
    old=a.DisableVBAEvents
    language=a.CurrentDataLanguage
    d=None
    try:
        a.DisableVBAEvents=True
        if r.get('lcid'):
            a.CurrentDataLanguage=r['lcid']
            need(a.CurrentDataLanguage==r['lcid'],'Data language unavailable')
        if Path(path).suffix.lower()=='.fpt':need(os.path.isfile(path),'Missing FPT')
        if not os.path.exists(path):
            need(r['mode']=='edit','Missing screen')
            d=a.Documents.Add(2)
            d.SaveAs(path)
            d.Close()
            d=None
        try:d=a.Documents.Open(path,2)
        except Exception as e:
            if Path(path).suffix.lower()=='.fpt':
                raise ValueError('Designer COM refused native FPT. Original file unchanged: '+str(e)) from e
            raise
        need(os.path.normcase(d.Path)==os.path.normcase(path),'Document mismatch')
        if r['mode']=='xml':
            from picture_xml import describe
            return describe(d)
        if r['mode']=='audit':return audit(d,r['name'],r.get('recompile',False))
        if r['mode']=='read':return dict(language=a.CurrentDataLanguage,**inventory(d,r))
        if r['mode']=='export':
            from PIL import Image
            emf=Path(path).with_suffix('.emf')
            png=emf.with_suffix('.png')
            d.Export(0,str(emf))
            with Image.open(emf) as im:
                # EMF bounds can inherit independent X/Y zoom from the Designer.
                w,h=int(d.Properties('Width').value),int(d.Properties('Height').value)
                need(0<w<=16384 and 0<h<=16384 and w*h<=32000000,'Invalid picture size')
                pixels=Image.core.drawwmf(emf.read_bytes(),(w,h),im.info['wmf_bbox'])
                Image.frombytes('RGB',(w,h),pixels,'raw','BGR',(3*w+3)&-4,-1).save(png)
                return dict(emf=str(emf),png=str(png),width=w,height=h)
        sys.path.insert(0,str(Path(__file__).resolve().parent))
        from vector_ops import expand
        for spec in r['operations']:
            if Path(path).suffix.lower()=='.fpt':
                need(spec['op'] not in ('equipment','animate','nativeFaceplate','faceplate','commandPanel','status','bacScreen','activeX')
                     and spec.get('type') not in ('HMIPictureWindow','HMIFaceplateObject'),'Not supported inside FPT')
                need('hmiruntime' not in str(spec.get('code','')).casefold(),'Use faceplate interface tags inside FPT')
            if spec['op']=='faceplate' and 'picture' in spec:
                local_resource(r,spec['picture'],'pdl')
        ops=expand(r['operations'])
        for spec in ops:
            if spec['op']=='add' and spec['type']=='HMIFaceplateObject':
                need('FaceplateType' in spec.get('values',{}),'Missing FPT type')
            for k,v in spec.get('values',{}).items():
                if k.lower()=='faceplatetype':local_resource(r,v,'fpt')
        catalog={(v['archive'],v['tag']) for v in archives(r['project'])} if any(op.get('archive') for op in ops) else set()
        contract=published_interface(d) if Path(path).suffix.lower()=='.fpt' else None
        touched=apply(d,ops,catalog)
        before=snapshot(d,touched)
        d.Save()
        d.Close()
        d=None
        # Cursor properties such as Index can dirty a document during inspection.
        # Reopen a byte-for-byte copy and never save over the staged output.
        verified_path=str(Path(path).with_suffix('.verify'+Path(path).suffix))
        with open(path,'rb') as source,open(verified_path,'xb') as dest:
            shutil.copyfileobj(source,dest)
        path=verified_path
        try:d=a.Documents.Open(path,2)
        except Exception as e:
            if Path(path).suffix.lower()=='.fpt':
                raise ValueError('Designer COM refused native FPT. Original file unchanged: '+str(e)) from e
            raise
        need(os.path.normcase(d.Path)==os.path.normcase(path),'Reopened wrong document')
        after=snapshot(d,touched)
        if contract is not None:need(contract==published_interface(d),'Published interface changed, discarding this copy')
        if before!=after:
            bad=next((k for k,v in before['changes'].items() if after['changes'].get(k)!=v),'geometry or object list')
            raise ValueError('Reopen verification failed: '+bad)
        return dict(language=a.CurrentDataLanguage,objectCount=len(after['objects']),changes=after['changes'],reopened=True)
    finally:
        try:
            if d is not None:
                if d.Modified and os.path.normcase(d.Path)==os.path.normcase(path):d.Save()
                d.Close()
        finally:
            try:
                if a.CurrentDataLanguage!=language:a.CurrentDataLanguage=language
            finally:a.DisableVBAEvents=old
        check_app(a,r['project'])

if __name__=='__main__':
    try:print(json.dumps(run(json.load(sys.stdin)),ensure_ascii=False,allow_nan=False))
    except Exception as e:
        print(type(e).__name__+': '+str(e)[:550],file=sys.stderr)
        sys.exit(1)
