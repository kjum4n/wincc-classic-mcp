"""WinCC.Mcp XML v1. Only a native snapshot exported by this lab can be reopened."""
import base64,hashlib,json,re,sys,uuid,xml.etree.ElementTree as ET
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import graphics as g

def sha(b):return hashlib.sha256(b).hexdigest()
def dump(x):return json.dumps(x,ensure_ascii=False,allow_nan=False,separators=(',',':'))
def describe(d):
    root=ET.Element('Designer')
    def node(o,parent,kind,name,editable):
        el=ET.SubElement(parent,kind,name=name,type=o.Type if kind=='Object' else 'Screen')
        if not editable:el.set('nested','1')
        for k,v in g.properties(o).items():
            if not re.fullmatch('[a-zA-Z_][a-zA-Z0-9_]*',k):continue
            if 'value' in v and v['value'] is not None:
                writable=editable and not v.get('dynamic') and k.lower() not in {'objectname','operation','webaware','datalanguage','lastchange','faceplatetype','pdlprotection','passwordlevel'}
                prop=ET.SubElement(el,'Property',name=k,edit=str(int(writable)))
                prop.text=dump(v['value'])
                if v.get('published'):prop.set('published','1')
                if v.get('dynamicable'):prop.set('dynamicable','1')
            if v.get('dynamic'):ET.SubElement(el,'Dynamic',name=k).text=dump(v['dynamic'])
        try:
            for k,v in g.actions(o).items():ET.SubElement(el,'Event',name=k).text=dump(v)
        except Exception:ET.SubElement(el,'EventsUnavailable')
        if kind=='Object' and o.Type=='HMIGroup':
            for x in o.GroupedHMIObjects:node(x,el,'Object',x.ObjectName.value,False)
        if kind=='Object' and o.Type in ('HMIPolygon','HMIPolyLine'):
            ET.SubElement(el,'Points').text=dump(g.vertices(o))
    node(d,root,'Screen','',True)
    for o in d.HMIObjects:node(o,root,'Object',o.ObjectName.value,True)
    return root

def run(r):
    lab=Path(r['lab'])
    if r['action']=='export':
        ident=uuid.uuid4().hex;data=Path(r['source']).read_bytes()
        g.need(len(data)<24*1024**2,'Native file too large')
        root=ET.Element('WinCCPicture',version='1',id=ident,format=Path(r['source']).suffix.lower(),sha256=sha(data),language=str(r['lcid']))
        tmp=lab/('Mcp'+ident+root.get('format'))
        try:
            with tmp.open('xb') as out:out.write(data)
            node=g.run(dict(mode='xml',project=r['project'],file=str(tmp),lcid=r['lcid']))
            root.append(node)
        finally:tmp.unlink(missing_ok=True)
        ET.SubElement(root,'Operations')
        meta=lab/(ident+'.picture.json')
        meta.write_text(dump(dict(project=r['project'],xml=ET.tostring(root,encoding='unicode'))),encoding='utf8')
        ET.SubElement(root,'Native',encoding='base64').text=base64.b64encode(data).decode('ascii')
        ET.indent(root)
        path=lab/(ident+'.xml')
        with path.open('xb') as out:ET.ElementTree(root).write(out,encoding='utf-8',xml_declaration=True)
        return dict(file=str(path),objects=len(node)-1,sha256=sha(data))
    path=Path(r['file'])
    g.need(path.is_absolute() and path.suffix.lower()=='.xml' and path.resolve()==path and path.stat().st_size<=50*1024**2,'Local XML only')
    data=path.read_bytes()
    xml=data.decode('utf-8-sig')
    g.need('<!' not in xml and '\0' not in xml,'DTD and entities disabled')
    root=ET.fromstring(xml)
    ident=root.get('id','')
    g.need(re.fullmatch('[a-f0-9]{32}',ident),'Missing export ID')
    meta=lab/(ident+'.picture.json')
    g.need(meta.resolve()==meta,'Manifest path')
    info=json.loads(meta.read_text(encoding='utf8'))
    original=ET.fromstring(info['xml'])
    g.need(info['project']==r['project'] and root.tag==original.tag and root.attrib==original.attrib and root.get('format')==Path(r['source']).suffix.lower(),'Different project, format or header')
    g.need([x.tag for x in root]==['Designer','Operations','Native'],'Malformed sections')
    blob=base64.b64decode(root[2].text,validate=True)
    g.need(sha(blob)==root.get('sha256'),'Native data changed')
    ops=[]
    def diff(a,b):
        g.need(a.tag==b.tag and a.attrib==b.attrib and len(a)==len(b),'Structure changed, use Operations')
        values={}
        for x,y in zip(a,b):
            g.need(x.tag==y.tag and x.attrib==y.attrib,'Metadata changed')
            if x.tag in ('Object','Screen'):diff(x,y)
            else:
                g.need(not len(y),'Unexpected children')
                if x.text==y.text:continue
                if x.tag in ('Dynamic','Event','Points'):
                    obj=a.get('name')
                    g.need(obj and a.get('nested')!='1','Only top-level objects')
                    k=x.get('name')
                    spec=json.loads(y.text)
                    if x.tag=='Points':ops.append(dict(op='points',name=obj,points=spec))
                    elif x.tag=='Event':
                        g.need(len(spec)==1 and len(json.loads(x.text))==1,'Single event action required')
                        action=spec[0]
                        ops.append(dict(op='unlink',name=obj,event=k))
                        if 'code' in action:ops.append(dict(op='script',name=obj,event=k,language=action['language'],code=action['code']))
                        else:ops.append(dict(op='link',name=obj,event=k,source=action['source'],destination=action['destination']))
                    else:
                        state=spec['state']
                        ops.append(dict(op='unbind',name=obj,property=k))
                        if state in (1,2):
                            op=dict(op='bind',indirect=state==2,tag=spec['tag'],cycle=spec['cycle'])
                        elif state==3:
                            op=dict(op='dynamicScript',language=spec['language'],code=spec['code'],trigger=spec['trigger'])
                        elif state==4:
                            op=dict(op='expression',code=spec['code'],result=spec['result'],trigger=spec['trigger'])
                        else:raise ValueError('Unsupported dynamic')
                        ops.append(dict(op,name=obj,property=k))
                    continue
                g.need(x.tag=='Property' and x.get('edit')=='1','Use Operations for dynamic bindings and events')
                values[x.get('name')]=json.loads(y.text)
        if values:ops.append(dict(op='set',name=a.get('name'),values=values) if a.tag=='Object' else dict(op='screen',values=values))
    diff(original[0],root[0])
    for child in root[1]:
        g.need(child.tag=='Operation' and not child.attrib and not len(child),'Expected Operation JSON')
        ops.append(json.loads(child.text))
    with Path(r['stage']).open('xb') as out:out.write(blob)
    return dict(operations=ops,lcid=int(root.get('language')),digest=sha(data))

if __name__=='__main__':
    try:print(dump(run(json.load(sys.stdin))))
    except Exception as e:sys.exit(str(e)[:450])
