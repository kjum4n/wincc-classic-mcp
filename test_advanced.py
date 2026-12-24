"""Integration test for an open disposable DemoProject clone. No Runtime."""
from pathlib import Path
import json,subprocess,hashlib,os,sys,uuid
cli=Path(os.getenv("GRAPHICS_TEST_CLI",Path(__file__).with_name('cli.py')))
project=Path(sys.argv[1])
screen=sys.argv[2] if len(sys.argv)>2 else 'Adv'+uuid.uuid4().hex[:10]+'.pdl'
target=project.parent/'GraCS'/screen
def check(ok,detail):
    if not ok:raise AssertionError(detail)
def digest():return hashlib.sha256(target.read_bytes()).hexdigest().upper()
def run(tool,fail='',**kw):
    r=subprocess.run([sys.executable,'-X','utf8',str(cli),'graphics_'+tool,json.dumps(dict(project=str(project),screen=screen,**kw))],capture_output=True,text=True,encoding='utf8',timeout=145)
    if fail:
        check(r.returncode and fail in r.stderr,r.stderr[-500:] or r.stdout[:200])
        return
    check(not r.returncode,r.stderr[-600:])
    return json.loads(r.stdout)['result']
ops=[]
def add(op,**kw):ops.append(dict(op=op,**kw))
add('screen',values=dict(Width=800,Height=570,BackColor=0xF7F4F1))
def label(n,x,y,w,text,size):
    add('add',name=n,type='HMIStaticText',values=dict(Left=x,Top=y,Width=w,Height=48,Text=text,FontSize=size,FontBold=True,FontName='Segoe UI',ForeColor=0x493220,BackColor=0xF7F4F1,BorderColor=0xF7F4F1))
label('Title',38,18,710,'AI48     /     Динамика и ActiveX',20)
for pid,n,x,y,w,h in [('XGAUGE.XGaugeCtrl.1','Meter',40,100,320,320),('DACLOCK.DaclockCtrl.1','TimeNow',545,86,170,170),('SLIDER.SliderCtrl.1','Level',407,100,80,320),('PBUTTON.PbuttonCtrl.1','Demo',535,341,195,55)]:
    add('activeX',name=n,progId=pid,values=dict(Left=x,Top=y,Width=w,Height=h))
add('set',name='Meter',values=dict(Caption='AI48',UnitText='%',ValueMax=100,ValueMin=0,Value=54,Warning=40,Danger=80,BackColor=0xFFFFFF,FrameColor=0xF7F4F1,CenterColor=0x493220,NeedleColor=0x493220,TicTextColor=0x493220,NormalColor=0x7A9E23,WarningColor=0x46BCF5,DangerColor=0x5142CC))
add('bind',name='Meter',property='Value',tag='AI48',cycle=4)
add('set',name='TimeNow',values=dict(BackColor=0xFFFFFF,ForeColor=0x493220))
add('set',name='Level',values=dict(BackColor=0xFFFFFF,ForeColor=0x493220,Caption='DEMO'))
add('set',name='Demo',values=dict(Caption='TEST',BackColor=0x776D00,ForeColor=0xFFFFFF))
for i,(text,code,result) in enumerate([
 ('Диапазоны',"'AI48'",dict(mode='analog',ranges=[dict(to=40,value=8104011),dict(to=80,value=42751)],otherwise=3421422)),
 ('Порог > 80',"'AI48' > 80",dict(mode='bool',positive=255,negative=8104011)),
 ('Бит 2',"('AI48' & 4) != 0",dict(mode='bool',positive=42751,negative=8104011))]):
    x=40+i*248
    label('Caption'+str(i),x,452,226,text,13)
    add('add',name='Band'+str(i),type='HMIRectangle',values=dict(Left=x,Top=505,Width=217,Height=20,BackColor=8104011,BorderColor=8104011))
    add('expression',name='Band'+str(i),property='BackColor',code=code,result=result)
add('dynamicScript',name='Caption0',property='Visible',language='c',code='return 1;',trigger=dict(type=2,cycle=4))
add('dynamicScript',name='Caption1',property='Visible',language='vbs',code='Visible_Trigger = True',trigger=dict(type=2,cycle=4))
add('script',name='Band0',event='OnClick',language='c',code='int demo = 1;')
add('script',name='Band1',event='OnClick',language='vbs',code='Dim demo\r\ndemo = 1')
if __name__=='__main__':
    check(not target.exists(),'Use an unused name')
    a=run('edit',operations=ops,expectedHash='NEW',lcid=1049)
    print('PASS saved',screen,a['objectCount'],flush=True)
    old=digest()
    for op in ops:
        if op['op']=='activeX':
            r=run('read',name=op['name'])
            check(r['object']['progId']==op['progId'],op)
            if op['name']=='Meter':check(r['properties']['Value']['dynamic']['tag']=='AI48',op)
        if op['op']=='expression':
            d=run('read',name=op['name'])['properties']['BackColor']['dynamic']
            check(d['result']==op['result'] and d['compiled'],d)
    print('PASS 4 ActiveX, AI48 binding, 3 result mappings',flush=True)
    r=run('check',recompile=True)
    check(r['ok'] and r['checked']==7 and sum('previousCompiled' in v for v in r['items'])==4 and digest()==old,r)
    print('PASS compiled and syntax',r['checked'],flush=True)
    for op,err in [
        (dict(op='script',event='OnClick',language='c',code='int + ;'),'Compiled=False'),
        (dict(op='dynamicScript',property='Visible',language='c',code='return + ;'),'Compiled=False'),
        (dict(op='script',event='OnClick',language='vbs',code='If Then'),'WinCC rejected'),
        (dict(op='dynamicScript',property='Visible',language='vbs',code='If Then'),'WinCC rejected'),
        (dict(op='expression',property='Visible',code="'AI48' > "),'CheckSyntax'),
        (dict(op='activeX',progId='Unsupported.Control'),'Unsupported Siemens control')]:
        run('edit',err,operations=[dict(op='set',name='Title',values={'Left':20}),dict(name='Band2' if op['op']!='activeX' else 'Bad',**op)],expectedHash=old)
        check(digest()==old,'partial write')
        print('PASS rejected',op['op'],err,flush=True)
    print(run('export',lcid=1049)['png'])
