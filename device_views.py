"""Project-specific, read-only maps and native Graphics Designer operations."""
import json,sys,re
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
from device_io import check,compile_map,blocks
ORIGIN='Synthetic loopback example'
MAPS={}
COMAP=json.loads(Path(__file__).with_name('comap_profiles.json').read_text(encoding='utf8'))
def profile(q):
    model=q['model'].lower();section=q.get('section','').lower()
    if model in COMAP:
        m=COMAP[model]
        sections={k:sum(t['section']==k for t in m['points']) for k in sorted({t['section'] for t in m['points']})}
        check(section in ('','telemetry') or section in sections,'Invalid section')
        points=[dict(t,name=q['prefix']+t['name']) for t in m['points'] if not section or t['section']==section or (section=='telemetry' and t['section']!='messages')]
        s=dict(kind='tcp',ip='127.0.0.1',unit=1,group='Example',points=points)
        compile_map(dict(connection='Test',port=15000,sources=[s]))
        return dict(model=model,reference=m['reference'],sections=sections,origin=ORIGIN,points=points,
           excluded=m['excluded'],requests=len(blocks(s)),warning='Учебная карта. Только чтение. Сверьте с прибором адреса, знаки, порядок слов, коэффициенты и единицы.')
    check(not section,'Sections are available for numbered ComAp profiles only')
    if not q['model']:return dict(models={k:dict(reference=v[0],count=len(v[1])) for k,v in MAPS.items()}|{k:dict(reference=m["reference"],count=len(m["points"])) for k,m in COMAP.items()})
    raise ValueError('Unknown model')
def screen(q):
    points=q['points'];page=q['page'];title=q['title']
    check(1<=len(points)<=500 and 1<=page<=(len(points)+9)//10,'Page or point count')
    check(0<len(title)<=48 and title.isprintable(),'Title')
    ops=[dict(op='screen',values=dict(Width=1050,Height=684,BackColor=0x231609))]
    def text(name,x,y,w,h,value,size,bg=0x231609,fg=0xf8efe6):
        ops.append(dict(op='add',type='HMIStaticText',name=name,values=dict(Left=x,Top=y,Width=w,Height=h,
           Text=value,FontSize=size,FontName='Segoe UI',FontBold=True,ForeColor=fg,BackColor=bg,BorderColor=bg)))
    text('Heading',28,16,820,48,title,21)
    text('Page',858,22,160,32,f'{page:02}   /   {(len(points)+9)//10:02}',13,fg=0xbdd735)
    for j,(x,w,label) in enumerate([(28,348,'ПАРАМЕТР'),(376,198,'ИСТОЧНИК'),(574,192,'ЗНАЧЕНИЕ'),(766,108,'ЕД.'),(874,148,'СВЯЗЬ')]):
        text('Col'+str(j),x,79,w,36,label,11,0x44321c,0xbdd735)
    objects={}
    for i,t in enumerate(points[10*(page-1):10*page]):
        n=t['name'];label=t.get('label',n);unit=t.get('unit','')
        check(re.fullmatch(r'[A-Za-zА-Яа-яЁё][A-Za-zА-Яа-яЁё0-9_]{0,63}',n) and n not in objects,'Tag name')
        address=str(t.get('node') or t.get('item') or ('DB'+str(t['db'])+'.'+str(t['offset']) if 'db' in t else str(t.get('area',''))+' '+str(t.get('number',''))))
        y=118+51*i;bg=0x352414 if i%2==0 else 0x2c1e10
        suffix=str(i+1)
        for field,x,w,v,color in [('Label',28,348,label,0xf8efe6),('Source',376,198,address,0xc1ac95),('Value',574,192,'—',0xffe67c),('Unit',766,108,unit,0xc1ac95),('Quality',874,148,'WAIT',0xbdd735)]:
            check(isinstance(v,str) and (not v or v.isprintable()),'Caption')
            name=field+suffix
            text(name,x,y,w,49,v[:max(8,w//10)],12 if field!='Source' else 10,bg,color)
            if field in ('Value','Quality'):
                ok='CStr(Round(CDbl(t.Value), 3))' if field=='Value' else '"OK"'
                bad='"—"' if field=='Value' else '"BAD " & CStr(t.QualityCode)'
                code=f'Dim t\r\nSet t = HMIRuntime.Tags("{n}")\r\nt.Read\r\nIf (t.QualityCode And 192) = 128 Then\r\n Text_Trigger = {ok}\r\nElse\r\n Text_Trigger = {bad}\r\nEnd If'
                ops.append(dict(op='dynamicScript',name=name,property='Text',language='vbs',code=code,trigger=dict(type=2,cycle=1)))
        objects[n]=['Value'+suffix,'Quality'+suffix]
    text('Footer',28,642,992,28,'WINCC    /    МОНИТОРИНГ СИГНАЛОВ                         BAD    •    НЕТ ДОСТОВЕРНЫХ ДАННЫХ',10,fg=0xc1ac95)
    return dict(operations=ops,objects=objects,pages=(len(points)+9)//10)
if __name__=='__main__':
    q=json.load(sys.stdin)
    print(json.dumps(profile(q) if 'model' in q else screen(q)))
