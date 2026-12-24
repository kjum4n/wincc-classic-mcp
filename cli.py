from pathlib import Path
import json, subprocess, tempfile
p=subprocess.Popen([str(Path(__file__).resolve().parent.parent/'server06'/'WinCC.Mcp.exe')],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True,encoding='utf8')
def rpc(method,params={},i=1):
    msg=dict(jsonrpc='2.0',method=method,params=params)
    if i: msg['id']=i
    print(json.dumps(msg),file=p.stdin,flush=True)
    if i:
        r=json.loads(p.stdout.readline())
        assert 'result' in r,r
        return r['result']
def call(tool,err=False,**kw):
    r=rpc('tools/call',dict(name='wincc_'+tool,arguments=kw))
    assert bool(r.get('isError'))==err,r
    if not err:
        data=r['content'][0]['text']
        return data if tool=='graphics_help' else json.loads(data)
try:
    rpc('initialize',dict(protocolVersion='2025-06-18',capabilities={},clientInfo=dict(name='test',version='1')))['serverInfo']
    rpc('notifications/initialized',i=None)
    import sys
    print(json.dumps(call(sys.argv[1],**json.loads(sys.argv[2])),ensure_ascii=False))
finally:
    p.stdin.close()
    p.wait(timeout=5)
