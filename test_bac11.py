"""Check clearing and rollback on the inactive McpRuntime fixture."""
from test_global import run,project,cli,digest,undo
import sys,subprocess,json
def call(tool,reject=False,**kw):
    r=subprocess.run([sys.executable,'-X','utf8',cli,tool,json.dumps(dict(project=str(project),**kw))],capture_output=True,encoding='utf8',timeout=120)
    if reject:
        assert r.returncode and 'isError' in r.stderr
        return
    assert not r.returncode,r.stderr[-480:]
    return json.loads(r.stdout)
file='Timer.bac'
screen='McpRuntime.pdl'
path=project.parent/'GraCS'/screen
h=digest(path)
a=run('read',file)
assert len(a['triggers'])==1
run('triggers',file,triggers=a['triggers']*2,expectedHash=a['hash'],reject=True)
run('triggers',file,triggers=[],expectedHash='NEW',reject=True)
assert run('triggers',file,triggers=[])['preview']
assert run('read',file)==a
b=run('triggers',file,triggers=[],expectedHash=a['hash'])
try:
    assert run('read',file)['triggers']==[]
    call('bac_bind_screen',reject=True,file=file,screen=screen,bacHash=a['hash'],expectedHash=h)
    args=dict(file=file,screen=screen,bacHash=b['after'])
    assert call('bac_bind_screen',**args)['graphics']['preview'] and digest(path)==h
    g=call('bac_bind_screen',**args,expectedHash=h)['graphics']
    assert g['verified'] and g['after']!=h
    call('graphics_restore',screen=screen,backupId=g['backupId'],after=g['after'])
    assert digest(path)==h
finally:
    undo(file,b)
assert run('read',file)==a
print("PASS BAC invalid list, conflict, preview, unbind, restore PDL and BAC")
