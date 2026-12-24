"""Read-only equipment indications in native WinCC controls."""
import re
from vector_ops import check

def status(op):
    check(set(op)<=set('op name x y stateTag cycle masks update'.split()),'State fields')
    n=op['name'];tag=op['stateTag'];x=op.get('x',0);y=op.get('y',0)
    cycle=op.get('cycle',1)
    check(re.fullmatch(r'[\w.@:#\\-]{1,128}',tag) and type(cycle)==int and 1<=cycle<=15,'State tag/cycle')
    masks=op.get('masks',dict(run=1,fault=2,blocked=4,remote=8))
    check(set(masks)=={'run','fault','blocked','remote'} and all(type(v)==int and 0<v<=32768 and v&(v-1)==0 for v in masks.values()) and len(set(masks.values()))==4,'Four distinct bit masks required')
    update=op.get('update',False)
    check(type(update)==bool and type(x)==type(y)==int,'Invalid update or coordinates')
    result=[]
    for i,(key,part,label,other,on,off) in enumerate([
        ('run','Run','РАБОТА','ОСТАНОВ',0x54810B,0x65503B),
        ('remote','Mode','ДИСТАНЦ.','МЕСТНОЕ',0xA75C20,0x764D74),
        ('fault','Fault','АВАРИЯ','АВАРИЯ',0x3531BC,0x39291C),
        ('blocked','Block','БЛОКИРОВКА','БЛОКИРОВКА',0x105398,0x39291C)]):
        obj=n+'_'+part
        values=dict(Left=x+143*(i%2),Top=y+42*(i//2),Width=136,Height=34,FontName='Segoe UI',FontBold=True,FontSize=11,AlignmentLeft=1,AlignmentTop=1,Text=other,BackColor=off,BorderColor=off,ForeColor=0xffffff)
        if update:
            result.append(dict(op='expectType',name=obj,type='HMIStaticText'))
            for k in ('BackColor','Text' if label!=other else 'ForeColor'):
                result.append(dict(op='unbind',name=obj,property=k))
            if 'x' not in op:values.pop('Left')
            if 'y' not in op:values.pop('Top')
            result.append(dict(op='set',name=obj,values=values))
        else:result.append(dict(op='add',name=obj,type='HMIStaticText',values=values))
        def dyn(prop,yes,no):
            unknown={'Text':'"НЕТ ДАННЫХ"','ForeColor':0x98836C,'BackColor':0x39291C}[prop]
            code=f'Dim t, w\r\nSet t = HMIRuntime.Tags("{tag}")\r\nt.Read\r\nIf (t.QualityCode And 128) = 0 Then\r\n {prop}_Trigger = {unknown}\r\nElse\r\nw = CLng(t.Value)\r\nIf (w And {masks[key]}) <> 0 Then\r\n {prop}_Trigger = {yes}\r\nElse\r\n {prop}_Trigger = {no}\r\nEnd If\r\nEnd If'
            result.append(dict(op='dynamicScript',name=obj,property=prop,language='vbs',code=code,trigger=dict(type=2,cycle=cycle)))
        dyn('BackColor',on,off)
        if label!=other:dyn('Text','"'+label+'"','"'+other+'"')
        else:dyn('ForeColor',16777215,0x98836C)
    return result

def faceplate(op):
    check(set(op)<=set('op name picture prefix x y width height update'.split()),'Faceplate fields')
    values={}
    if 'picture' in op:
        check(re.fullmatch(r'[\w][\w -]{0,110}\.pdl',op['picture'],re.I),'Local PDL name required')
        values['PictureName']=op['picture']
    if 'prefix' in op:
        check(re.fullmatch(r'[\w.]{0,100}',op['prefix']),'Tag prefix')
        values['TagPrefix']=op['prefix']
    for key,prop in zip(('x','y','width','height'),('Left','Top','Width','Height')):
        if key in op:
            check(type(op[key])==int and int(key in ('width','height'))<=op[key]<=32767,'Window geometry')
            values[prop]=op[key]
    check(type(op.get('update',False))==bool,'Invalid update')
    if op.get('update'):
        check(values,'Empty update')
        return [dict(op='expectType',name=op['name'],type='HMIPictureWindow'),dict(op='set',name=op['name'],values=values)]
    check(all(k in op for k in ('picture','width','height')),'Picture and size required')
    return [dict(op='add',name=op['name'],type='HMIPictureWindow',values=dict(WindowBorder=False,Caption=False,**values))]


def native(op):
    check(set(op)<=set('op name update typeFile values bindings unbind'.split()),'Native fields')
    n=op['name'];update=op.get('update',False)
    check(type(update)==bool,'Invalid update')
    check(update or 'typeFile' in op,'A new native instance requires typeFile')
    values=op.get('values',{})
    check(isinstance(values,dict) and all(k.lower()!='faceplatetype' for k in values),'Use typeFile')
    out=[dict(op='expectType' if update else 'add',type='HMIFaceplateObject',name=n)]
    if 'typeFile' in op:
        check(re.fullmatch(r'[\w][\w -]{0,110}\.fpt',op['typeFile'],re.I),'Local FPT name required')
        if update:out.append(dict(op='set',name=n,values=dict(FaceplateType=op['typeFile'])))
        else:out[0]['values']=dict(FaceplateType=op['typeFile'])
    check(isinstance(op.get('unbind',[]),list),'Unbind list required')
    for key in op.get('unbind',[]):out.append(dict(op='unbind',property=key,name=n))
    if values:out.append(dict(op='set',name=n,values=values))
    for key,tag in op.get('bindings',{}).items():
        check(key.lower()!='faceplatetype','Cannot bind type')
        out.append(dict(op='bind',name=n,property=key,tag=tag))
    check(not update or len(out)>1,'No changes')
    return out
