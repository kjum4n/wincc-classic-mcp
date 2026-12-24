"""WinCC requests only. Internal WORD tags validated by ODK in Graphics.cs."""
import re
from vector_ops import check
COMMANDS=(('Start','ПУСК',1,0x54810B),('Stop','СТОП',2,0x3531BC),('Reset','СБРОС',4,0xA75C20))

def guard(op,bit):
    # Positive checks, so a bad read never becomes permission by negation.
    conditions={1:'(s And 7) = 0',2:'(s And 1) <> 0',4:'(s And 7) = 2'}
    return f'''Dim st, rights, req, ok, s, p
ok = False
Set st = HMIRuntime.Tags("{op['stateTag']}")
Set rights = HMIRuntime.Tags("{op['permitTag']}")
Set req = HMIRuntime.Tags("{op['requestTag']}")
st.Read
rights.Read
req.Read
If (st.QualityCode And 128) <> 0 And (rights.QualityCode And 128) <> 0 And (req.QualityCode And 128) <> 0 Then
 s = CLng(st.Value)
 p = CLng(rights.Value)
 ok = (CLng(req.Value) = 0) And ((p And {bit}) <> 0) And ((s And 8) <> 0) And ({conditions[bit]})
End If'''.replace('\n','\r\n')

def panel(op):
    check(set(op)<=set('op name stateTag permitTag requestTag x y'.split()),'Command fields')
    tags=[op[k] for k in ('stateTag','permitTag','requestTag')]
    check(all(re.fullmatch('[A-Za-z][A-Za-z0-9_]{0,63}',t) for t in tags) and len(set(t.lower() for t in tags))==3,'Three distinct internal WORD tags required')
    x=op.get('x',0);y=op.get('y',0)
    check(type(x)==type(y)==int and min(x,y)>=0,'Command position')
    ops=[]
    for index,(suffix,label,bit,color) in enumerate(COMMANDS):
        name=op['name']+'_'+suffix
        base=dict(Left=x+index*119,Top=y,Width=112,Height=42,Text=label,FontName='Segoe UI',FontBold=True,FontSize=12,AlignmentLeft=1,AlignmentTop=1)
        ops.append(dict(op='add',name=name+'Off',type='HMIStaticText',values=dict(base,BackColor=0x39291C,ForeColor=0x98836C,BorderColor=0x39291C)))
        ops.append(dict(op='add',name=name,type='HMIButton',values=dict(base,WindowsStyle=False,Visible=False,BackColor=color,ForeColor=0xffffff)))
        code=guard(op,bit)
        ops.append(dict(op='dynamicScript',name=name,property='Visible',language='vbs',code=code+'\r\nVisible_Trigger = ok',trigger=dict(type=2,cycle=1)))
        ops.append(dict(op='script',name=name,event='OnClick',language='vbs',code=code+f'\r\nIf ok Then req.Write {bit}'))
    reason=op['name']+'_Reason'
    ops.append(dict(op='add',name=reason,type='HMIStaticText',values=dict(Left=x,Top=y+54,Width=350,Height=36,FontName='Segoe UI',FontSize=11,Text='НЕТ ДАННЫХ',AlignmentLeft=1,AlignmentTop=1,BackColor=0x352414,ForeColor=0xe8e3ca,BorderColor=0x352414)))
    code=guard(op,1).split(' ok = (CLng')[0]+''' If CLng(req.Value) <> 0 Then
  Text_Trigger = "Запрос отправлен. Ожидание ответа"
 ElseIf (s And 8) = 0 Then
  Text_Trigger = "Местное управление"
 ElseIf (p And 7) = 0 Then
  Text_Trigger = "Нет разрешений"
 ElseIf (s And 1) <> 0 Then
  If (p And 2) <> 0 Then
   Text_Trigger = "Доступен останов"
  Else
   Text_Trigger = "Нет разрешения на останов"
  End If
 ElseIf (s And 4) <> 0 Then
  Text_Trigger = "Установлена блокировка"
 ElseIf (s And 2) <> 0 Then
  If (p And 4) <> 0 Then
   Text_Trigger = "Авария. Доступен сброс"
  Else
   Text_Trigger = "Авария. Сброс запрещён"
  End If
 ElseIf (p And 1) = 0 Then
  Text_Trigger = "Нет разрешения на пуск"
 Else
  Text_Trigger = "Пуск разрешён"
 End If
Else
 Text_Trigger = "НЕТ ДАННЫХ"
End If'''.replace('\\n','\\r\\n')
    ops.append(dict(op='dynamicScript',name=reason,property='Text',language='vbs',code=code,trigger=dict(type=2,cycle=1)))
    return ops
