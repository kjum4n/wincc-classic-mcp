"""Transactional tests on the open, inactive autonomous lab copy."""
from test_global import run,project,undo,digest,fn
from pathlib import Path
cvb=project.parent/'Config/UsedVBSModules.cvb'
orig=cvb.read_bytes()
f=fn+'.bac'
s='Function action()\r\n action=1\r\nEnd Function\r\n'
ts=[dict(name='Контроль',type=1,tag='McpPulse',cycleType=1,cycle=3),dict(name='Time',type=2,cycleType=1,cycle=4)]
p=run('edit',f,source=s,triggers=ts)
assert p['preview'] and cvb.read_bytes()==orig
a=run('edit',f,source=s,triggers=ts,expectedHash='NEW')
try:
 q=run('read',f)
 assert q['registered'] and q['activity']=='globalScript' and not q['requiresBinding'] and q['xref']['TriggerTags']==['McpPulse']
 assert q['hash']==a['after'] and len(q['triggers'])==2 and cvb.read_bytes().startswith(orig)
 for bad in [ts*2,[dict(type=2,name='Bad',cycleType=1,cycle=16)],[dict(name='day',type=256,day=7)]]:
  run('triggers',f,triggers=bad,expectedHash=a['after'],reject=True)
 run('triggers',f,triggers=[],expectedHash='NEW',reject=True)
 assert run('read',f)==q
 b=run('edit',f,source=s.replace('=1','=2'),expectedHash=a['after'])
 try:
  assert run('read',f)['triggers']==q['triggers']
  c=run('triggers',f,triggers=[],expectedHash=b['after'])
  try:
   r=run('read',f)
   assert not r['registered'] and not r['triggers'] and cvb.read_bytes()==orig
  finally:undo(f,c)
  assert run('read',f)['registered']
 finally:undo(f,b)
finally:undo(f,a)
assert cvb.read_bytes()==orig and not (project.parent/'ScriptAct'/f).exists()
print("PASS native BAC mixed triggers, XRef, preview, conflict, edit, clear, CVB and BAC restore")
