"""Run only on a disposable, open WinCC clone."""
from test_global import run,undo,project
import uuid
token=uuid.uuid4().hex[:8]
for ext,name in [('bmo','Test'+token),('bac','action')]:
    file='T'+token+'.'+ext
    def code(tag):return f'Option Explicit\nFunction {name}()\n {name} = HMIRuntime.Tags("{tag}").Read\nEnd Function\n'
    preview=run('edit',file,source=code('AI48'))
    assert preview['preview']
    a=run('edit',file,source=code('AI48'),expectedHash='NEW')
    assert a['verified'] and a['xref']['ExternalTags']==['AI48']
    b=run('edit',file,source=code('AI50'),expectedHash=a['after'])
    assert b['verified'] and b['xref']['ExternalTags']==['AI50']
    assert run('read',file)['source'].replace('\r','')==code('AI50')
    wrong=run('edit',file,source='If Then',expectedHash=b['after'])
    assert not wrong['compiler']['ok'] and wrong['compiler']['diagnostics'][0]['line']==1
    run('edit',file,source=code('AI48'),expectedHash=a['after'],reject=True)
    assert run('read',file)['hash']==b['after']
    undo(file,b)
    assert run('read',file)['xref']['ExternalTags']==['AI48']
    undo(file,a)
    assert all(row['file']!=file for row in run('list')['files'])
    print('PASS',ext,'preview/create/XRef/edit/bad syntax/conflict/restore',flush=True)
f='T'+token+'.pas'
src='int gscAction(void)\n{return 0;}\n'
schedule=[dict(name='Interval',type=2,cycle=4,tag='',cycleType=1),dict(name='TagValue',type=1,cycle=3,tag='AI48',cycleType=1),dict(name='Hourly',type=64,hour=0,minute=5,second=0,day=0),
          dict(name='Daily',type=128,hour=8,minute=10,second=0,day=0),
          dict(name='Weekly',type=256,hour=10,minute=15,second=0,day=1)]
a=run('edit',f,source=src,expectedHash='NEW')
b=run('triggers',f,triggers=schedule,expectedHash=a['after'])
assert b['verified'] and run('read',f)['triggers']==schedule
c=run('edit',f,source=src.replace('0;','1;'),expectedHash=b['after'])
assert c['verified'] and run('read',f)['triggers']==schedule
run('triggers',f,triggers=[dict(name='Bad',type=128,hour=25)],expectedHash=c['after'],reject=True)
d=run('triggers',f,triggers=[],expectedHash=c['after'])
assert run('read',f)['triggers']==[]
for r in [d,c,b,a]:undo(f,r)
print('PASS PAS add, preserve, invalid time, clear and undo',flush=True)
