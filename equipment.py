"""Reusable native PDL symbols. Each instance is independent and read-only towards tags."""
import math,re

def equipment(op):
    from vector_ops import vector,check
    name=op['name'];kind=op['kind'];tag=op['tag']
    check(kind in ('pump','fan','valve','conveyor','pipe'),'Equipment kind')
    fields={'op','kind','name','x','y','scale','color','tag','cycle','step','runTag','stateTag','masks'}
    if kind=='pipe':fields.add('points')
    check(set(op)<=fields,'Unexpected equipment field')
    x,y=op.get('x',0),op.get('y',0)
    s=op.get('scale',1)
    check(type(s) in (float,int) and .25<=s<=10 and type(x)==type(y)==int,'Equipment coordinates')
    c=op.get('color','#35d7bd')
    check(re.fullmatch('#[a-fA-F0-9]{6}',c),'Equipment color')
    cycle=op.get('cycle',1)
    step=op.get('step',{'pump':30,'fan':20,'valve':1,'conveyor':16,'pipe':18}[kind])
    check(type(cycle)==int and 1<=cycle<=15 and type(step)==int and 0<abs(step)<=10000,'Equipment cycle/step')
    for t in [tag,op.get('runTag',tag)]:check(re.fullmatch(r'[\w.@:#\\-]{1,128}',t),'Equipment tag')
    dark='#12263b';steel='#7593ad';rim='#b7d1df';body='#294963'
    items=[]
    def rect(n,a,b,w,h,f):items.append(f'<rect id="{n}" x="{a}" y="{b}" width="{w}" height="{h}" fill="{f}"/>')
    def circle(n,a,b,r,f,border,w):items.append(f'<circle id="{n}" cx="{a}" cy="{b}" r="{r}" fill="{f}" stroke="{border}" stroke-width="{w}"/>')
    def poly(n,pts,f):items.append(f'<polygon id="{n}" points="{pts}" fill="{f}"/>')
    if kind in ('pump','fan'):
        if kind=='pump':
            rect('Foot',41,133,118,8,steel)
            rect('Outlet',95,21,87,23,steel)
            rect('Flange',175,16,9,33,rim)
            rect('Inlet',15,64,59,22,steel)
            rect('Coupling',13,59,9,32,rim)
            blade='93,68 84,39 99,34 106,41 107,68 137,59 141,74 134,81 107,82 116,111 101,116 94,109 93,82 63,91 59,76 66,69'
        else:
            blade='100,65 111,36 124,39 132,51 108,70 139,66 143,80 136,92 108,80 131,103 122,114 109,115 100,85 89,114 76,111 68,99 92,80 61,84 57,70 64,58 92,70 69,47 78,36 91,35'
            items.append(f'<defs><rect id="Bolt" width="9" height="9" fill="{rim}"/></defs>')
            for i,(u,v) in enumerate([(38,13),(153,13),(38,128),(153,128)]):
                items.append(f'<use id="Mount{i}" href="#Bolt" x="{u}" y="{v}"/>')
        circle('Casing',100,75,58,body,rim,3)
        circle('Ring',100,75,49,dark,steel,2)
        poly('Rotor',blade,c)
        circle('Hub',100,75,10,dark,rim,3)
    elif kind=='valve':
        rect('Stem',96,32,8,65,rim)
        rect('Drive',72,10,56,24,steel)
        rect('Spindle',64,35,72,6,rim)
        items.append(f'<path id="Seat" fill="{steel}" d="M29 58 L100 96 L29 134 Z M171 58 L100 96 L171 134 Z"/>')
        rect('Gate',91,58,18,59,c)
        rect('Guide',23,54,8,84,rim)
        rect('Stop',169,54,8,84,rim)
    elif kind=='conveyor':
        rect('Frame',39,83,264,44,body)
        for i,u in enumerate([39,105,171,237,303]):circle('Roll'+str(i),u,105,22,dark,steel,4)
        rect('Belt',36,78,270,6,rim)
        rect('Return',36,125,270,5,rim)
        for i in range(3):rect('Load'+str(i),43+80*i,42,39,33,c)
    else:
        pts=op.get('points',[[10,75],[320,75]])
        check(isinstance(pts,list) and 2<=len(pts)<=32 and all(len(p)==2 and all(type(v)==int and abs(v)<=3000 for v in p) for p in pts),'Pipe points')
        distances=[0]
        for a,b in zip(pts,pts[1:]):
            length=math.dist(a,b)
            check(length>=1,'Zero pipe segment')
            distances.append(distances[-1]+length)
        points=' '.join(f'{a},{b}' for a,b in pts)
        for key,col,w in [('Shell',steel,22),('Bore',dark,15)]:
            items.append(f'<polyline id="{key}" points="{points}" fill="none" stroke="{col}" stroke-width="{w}"/>')
        for i in range(3):
            z=distances[-1]*(i+.2)/3
            j=next(j for j in range(len(pts)-1) if distances[j+1]>=z)
            a,b=pts[j:j+2]
            f=(z-distances[j])/(distances[j+1]-distances[j])
            circle('Flow'+str(i),round(a[0]+(b[0]-a[0])*f),round(a[1]+(b[1]-a[1])*f),5,c,c,1)
    xml='<svg width="360" height="160">'+''.join(items)+'</svg>'
    ops=vector(dict(name=name,svg=xml,x=x,y=y,scale=s))
    def dynamic(part,prop,lines):
        code=['Dim v, u',f'v = CDbl(HMIRuntime.Tags("{tag}").Read) * ({step})']
        if 'runTag' in op:code.append('If Not CBool(HMIRuntime.Tags("'+op['runTag']+'").Read) Then v = 0')
        if 'stateTag' in op and kind!='valve':
            mask=op.get('masks',{'run':1})['run']
            code.append(f'If (CLng(HMIRuntime.Tags("{op["stateTag"]}").Read) And {mask}) = 0 Then v = 0')
        code+=lines
        ops.append(dict(op='dynamicScript',name=name+'_'+part,property=prop,language='vbs',code='\r\n'.join(code),trigger=dict(type=2,cycle=cycle)))
    if kind in ('pump','fan'):
        ops.append(dict(op='set',name=name+'_Rotor',values=dict(ReferenceRotationLeft=round(x+100*s),ReferenceRotationTop=round(y+75*s))))
        dynamic('Rotor','RotationAngle',['RotationAngle_Trigger = v - 360 * Int(v / 360)'])
    elif kind=='valve':
        dynamic('Gate','Top',['If v < 0 Then v = 0','If v > 100 Then v = 100',f'Top_Trigger = {round(y+58*s)} - v * {round(40*s)} / 100'])
    elif kind=='conveyor':
        for i in range(3):
            dynamic('Load'+str(i),'Left',[f'u = v + {80*i}',f'Left_Trigger = {round(x+43*s)} + (u - 240 * Int(u / 240)) * {s}'])
    else:
        total=distances[-1]
        for i in range(3):
            for k,prop in enumerate(['Left','Top']):
                lines=[f'u = v + {total*i/3:.6f}',f'u = u - {total:.6f} * Int(u / {total:.6f})']
                for j,(a,b) in enumerate(zip(pts,pts[1:])):
                    lines.append(('If' if j==0 else 'ElseIf')+f' u <= {distances[j+1]:.6f} Then')
                    lines.append(f' {prop}_Trigger = {round([x,y][k]+(a[k]-5)*s)} + (u - {distances[j]:.6f}) * ({(b[k]-a[k])*s/(distances[j+1]-distances[j]):.8f})')
                dynamic('Flow'+str(i),prop,lines+['End If'])
    if 'stateTag' in op:
        from status_panel import status
        ops+=status(dict(op='status',name=name,x=x,y=y+round(160*s),cycle=cycle,**{k:op[k] for k in ('stateTag','masks') if k in op}))
    else:check('masks' not in op,'masks requires stateTag')
    return ops
