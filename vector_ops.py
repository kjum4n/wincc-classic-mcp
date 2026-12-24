"""Convert a bounded SVG subset to native graphics_edit operations."""
import sys,io,re,math
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent/'svg_lib'))
from defusedxml.ElementTree import fromstring
import svgelements as svg

def check(ok,msg):
    if not ok:raise ValueError(msg)

def color(c):
    if c is None or c.value is None:return None
    check(c.alpha==255,'Only opaque SVG colors')
    return c.red+256*c.green+65536*c.blue

def vector(op):
    check(set(op)<=set('op name svg x y scale'.split()),'SVG fields')
    prefix=op['name']
    check(re.fullmatch('[A-Za-z_][A-Za-z_0-9]{0,63}',prefix),'SVG prefix')
    xml=op['svg']
    root=fromstring(xml,forbid_dtd=True)
    from svg_extensions import normalize
    xml=normalize(root,svg,check)
    root=fromstring(xml,forbid_dtd=True)
    def validate(el,depth=0):
        tag=el.tag.removeprefix('{http://www.w3.org/2000/svg}')
        check(depth<=20 and (tag=='svg' if not depth else tag in 'g rect path ellipse circle polyline polygon line'.split()),'Unsupported SVG element '+tag)
        allowed='id viewBox width height version x y cx cy rx ry r x1 x2 y1 y2 d transform points fill stroke stroke-width style'.split()
        check(set(el.attrib)<=set(allowed),'Unknown SVG fields '+str(set(el.attrib)-set(allowed)))
        for pair in el.get('style','').split(';'):
            if pair.strip():check(pair.split(':')[0].strip() in ('fill','stroke','stroke-width'),'Unsupported style')
        for v in el.attrib.values():check('url(' not in v.lower(),'Paint servers unavailable')
        for child in el:validate(child,depth+1)
    validate(root)
    scale=op.get('scale',1)
    check(0<scale<=1000,'Invalid scale')
    def xy(pt):
        x,y=pt
        p=[round(op.get('x',0)+scale*x),round(op.get('y',0)+scale*y)]
        check(max(map(abs,p))<=32767,'SVG outside WinCC bounds')
        return p
    ops=[];ids=set()
    for shape in svg.SVG.parse(io.StringIO(xml),on_error='raise').elements():
        if isinstance(shape,svg.Group):continue
        check(isinstance(shape,svg.Shape),'Unsupported shape')
        n=prefix+'_'+re.sub('[^A-Za-z_0-9]','_',shape.id or str(len(ids)+1))
        check(n.lower() not in ids and len(n)<240,'Duplicate/long SVG id '+n)
        ids.add(n.lower())
        fill=None if isinstance(shape,svg.SimpleLine) else color(shape.fill)
        stroke=color(shape.stroke)
        check(fill!=None or stroke!=None,'Invisible shape '+n)
        values=dict(BorderColor=fill if stroke is None else stroke,BorderWidth=1 if stroke is None else max(1,round(scale*shape.stroke_width)))
        if fill!=None:values['BackColor']=fill
        if isinstance(shape,(svg.Rect,svg.Ellipse,svg.Circle)) and fill!=None and not shape.transform.b and not shape.transform.c and not (isinstance(shape,svg.Rect) and (shape.rx or shape.ry)):
            x,y,w,h=shape.bbox()
            l,t=xy((x,y));r,b=xy((w,h))
            values.update(Left=l,Top=t,Width=r-l,Height=b-t)
            ops.append(dict(op='add',name=n,type='HMIRectangle' if isinstance(shape,svg.Rect) else 'HMIEllipse',values=values))
        else:
            pts=[]
            path=svg.Path(shape)
            check(sum(isinstance(z,svg.Move) for z in path)==1,'Split compound paths before import')
            for seg in path:
                steps=1 if isinstance(seg,(svg.Move,svg.Line,svg.Close)) else 20
                for i in range(1,steps+1):
                    p=xy(seg.point(i/steps))
                    if not pts or pts[-1]!=p:pts.append(p)
                check(len(pts)<=500,'Too many points')
            if fill!=None and pts and pts[0]==pts[-1]:pts.pop()
            check((3 if fill!=None else 2)<=len(pts)<=499,'Invalid geometry '+n)
            ops.extend([dict(op='add',type='HMIPolygon' if fill!=None else 'HMIPolyLine',name=n,values=values),dict(op='points',name=n,points=pts)])
        check(len(ops)<=100,'Too many objects')
    check(ops,'Empty SVG')
    return ops

def animation(op):
    check(set(op)<=set('op name tag mode cycle step span start pivot'.split()),'Animation fields')
    mode=op['mode'];tag=op['tag'];cycle=op.get('cycle',1)
    check(re.fullmatch(r'[\w.@:#\\-]{1,128}',tag) and type(cycle)==int and 1<=cycle<=15,'Animation tag or cycle')
    prop={'rotate':'RotationAngle','moveX':'Left','moveY':'Top','blink':'Visible','fill':'FillingIndex','width':'Width','height':'Height'}[mode]
    span=op.get('span',2 if mode=='blink' else 360 if mode=='rotate' else 100)
    start=op.get('start',0);step=op.get('step',1)
    check(all(type(x)==int and abs(x)<=32767 for x in (start,span,step)) and span>0,'Invalid animation range')
    result=[]
    if 'pivot' in op:
        x,y=op['pivot']
        check(mode=='rotate' and type(x)==type(y)==int,'Rotation pivot')
        result.append(dict(op='set',name=op['name'],values=dict(ReferenceRotationLeft=x,ReferenceRotationTop=y)))
    if mode=='fill':result.append(dict(op='set',name=op['name'],values=dict(Filling=True)))
    v=f'CDbl(HMIRuntime.Tags("{tag}").Read) * ({step})'
    if mode in ('rotate','blink','moveX','moveY') or 'span' in op:
        if mode=='fill':check(start>=0 and start+span<=101,'Fill range')
        if mode in ('width','height'):check(start>=1 and start+span<=32768,'Size range')
        if mode=='rotate':check(start>=0 and start+span<=360,'Angle range')
        expr=f'({start}) + x - {span} * Int(x / {span})'
        if mode=='blink':expr='('+expr+') <> 0'
    else:
        lo,hi=(0,100) if mode=='fill' else (1,32767)
        expr='x'
        v+=f' + ({start})\r\nIf x < {lo} Then x = {lo}\r\nIf x > {hi} Then x = {hi}'
    code=f'Dim x\r\nx = {v}\r\n{prop}_Trigger = {expr}'
    result.append(dict(op='dynamicScript',name=op['name'],property=prop,language='vbs',code=code,trigger=dict(type=2,cycle=cycle)))
    return result

def expand(ops):
    from command_panel import panel
    from status_panel import status,faceplate,native
    from equipment import equipment
    result=[]
    for op in ops:
        result.extend(panel(op) if op['op']=='commandPanel' else native(op) if op['op']=='nativeFaceplate' else status(op) if op['op']=='status' else faceplate(op) if op['op']=='faceplate' else equipment(op) if op["op"]=="equipment" else vector(op) if op['op']=='svg' else animation(op) if op['op']=='animate' else [op])
        check(len(result)<=100,'Expanded operations exceed 100')
    return result
