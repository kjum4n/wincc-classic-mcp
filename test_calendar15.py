"""Calendar regression tests on a disposable open WinCC lab with inactive Runtime."""
from test_global import run,undo,fn
plan=[dict(type=512,name='Month',dayOfMonth=31,hour=23,minute=59,second=59),
      dict(type=1024,name='Leap',month=2,dayOfMonth=29),
      dict(type=12,name='Once',year=2028,month=2,dayOfMonth=29),
      dict(type=64,name='Hour',minute=15),dict(type=128,name='Daily',hour=5),
      dict(type=256,name='Week',day=6),dict(type=2,name='Tick',cycleType=1,cycle=4)]
bad=[dict(plan[0],dayOfMonth=0),dict(plan[0],month=1),dict(plan[1],dayOfMonth=30),
     dict(plan[2],year=2027),dict(plan[2],month=13),dict(plan[2],year=0),dict(plan[3],year=2028)]
for ext,src in [('bac','Function action()\n action=1\nEnd Function\n'),('pas','int gscAction(void)\n{return 1;}\n')]:
 f=fn+'.'+ext
 a=run('edit',f,source=src,triggers=plan,expectedHash='NEW')
 try:
  q=run('read',f)
  assert len(q['triggers'])==len(plan)
  for actual,expect in zip(q['triggers'],plan):
   assert all(actual[k]==v for k,v in expect.items()),actual
  for x in bad:run('triggers',f,triggers=[x],expectedHash=a['after'],reject=True)
  assert run('read',f)==q
  b=run('triggers',f,triggers=plan[:3],nativeCalendar=True,expectedHash=a['after'])
  try:
   assert run('read',f)['triggers']==q['triggers'][:3]
   c=run('edit',f,source=src.replace('1','2'),expectedHash=b['after'])
   try:assert run('read',f)['triggers']==q['triggers'][:3]
   finally:undo(f,c)
  finally:undo(f,b)
 finally:undo(f,a)
 print('PASS calendar',ext,flush=True)
