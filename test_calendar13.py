"""MCP round trip on an inactive, disposable WinCC laboratory project."""
from test_global import run,project,undo,fn,digest
cvb=project.parent/'Config/UsedVBSModules.cvb'
before=digest(cvb)
f=fn+'.bac'
s='Function action()\r\n action=1\r\nEnd Function\r\n'
plan=[dict(type=64,name='Час',minute=59,second=59),
      dict(type=128,name='Day',hour=23),dict(type=256,name='Week',day=6,hour=12)]
a=run('edit',f,source=s,triggers=plan)
assert a['preview'] and a['calendarMode']=='native' and digest(cvb)==before
a=run('edit',f,source=s,triggers=plan,nativeCalendar=True,expectedHash='NEW')
try:
 q=run('read',f)
 assert q['source']==s and not q['calendarFilter'] and q['registered']
 assert q['storedTriggers']==q['triggers'] and len(q['triggers'])==3
 assert all(all(actual[k]==v for k,v in t.items()) for actual,t in zip(q['triggers'],plan))
 assert run('compile',f)['compiler']['ok']
 for bad in [[],[dict(type=64,name='Bad',minute=60)],[dict(type=2,name='Cycle',cycleType=1,cycle=3)]]:
  run('triggers',f,triggers=bad,nativeCalendar=True,expectedHash=q['hash'],reject=True)
 b=run('edit',f,source=s.replace('=1','=2'),expectedHash=q['hash'])
 try:
  v=run('read',f)
  assert v['storedTriggers']==q['triggers'] and v['calendarMode']=='native'
  c=run('triggers',f,triggers=[],expectedHash=v['hash'])
  try:assert run('read',f)['calendarMode']=='none' and digest(cvb)==before
  finally:undo(f,c)
 finally:undo(f,b)
finally:undo(f,a)
assert digest(cvb)==before
print('PASS BAC calendar binary round trip, VBS compile, edit, reject invalid parameters, rollback')
