"""Offline protocol regression. Supply an installed WinCC.Mcp.exe. No WinCC activation."""
import sys, subprocess, json, tempfile, threading
from pathlib import Path

def verify(exe):
    with tempfile.TemporaryDirectory() as tmp, subprocess.Popen([str(exe)],cwd=tmp,stdin=-1,stdout=-1) as p:
        timer=threading.Timer(60,p.kill)
        timer.start()
        def rpc(method,params,idx=1):
            msg=dict(jsonrpc='2.0',method=method,params=params)
            if idx: msg['id']=idx
            p.stdin.write(json.dumps(msg).encode()+b'\n')
            p.stdin.flush()
            if idx:
                for line in p.stdout:
                    r=json.loads(line)
                    if r.get('id')==idx: return r['result']
                raise EOFError()
        def tool(name,**kwargs):
            r=rpc('tools/call',dict(name='wincc_'+name,arguments=kwargs))
            if r.get('isError'): raise RuntimeError(name,r['content'][0]['text'][:350])
            return json.loads(r['content'][0]['text'])
        try:
            info=rpc('initialize',dict(protocolVersion='2025-06-18',capabilities={},clientInfo=dict(name='regression',version='1')))
            rpc('notifications/initialized',{},None)
            tools=rpc('tools/list',{})['tools']
            assert len(set(t['name'] for t in tools))==94
            print(info['serverInfo'],len(tools))
            assert tool('session_info')['profile']=='full'
            result=tool('channel_inventory',expected={'missing_test.chn':'0'*64})
            assert 'missing_test.chn' in result['unverified']
            print('Channels:',len(result['found']))
            if result['found']:
                f=next(x for x in result['found'] if 'sha256' in x)
                assert any(x['status']=='match' for x in tool('channel_inventory',expected={f['name']:f['sha256']})['found'])
            row=dict(name='Viewer',group='View',monitor=True,timeoutMinutes=5,rights=[1002])
            assert tool('access_plan',current=[],desired=[row])['create']==['Viewer']
            assert tool('access_plan',current=[row],desired=[dict(row,rights=[1002,8])])['after']
            assert tool('topology_audit',evidence={},nativeClients=1,configuredClients=2,monitors=8)['pending']
            a=dict(links=['Absent'],values=['A'],trends=['B'])
            report=tool('web_map',map=dict(Start=a,Other=a),entry='Start',tags=[],archives=['B'])
            assert report['unreachable']==['Other'] and report['broken']==['Absent'] and report['unknownTags']==['A']
            t=dict(name='Tag',group='',connection='PLC',address='R42')
            report=tool('tag_audit',catalog=dict(total=3,connections=[],tags=[t,dict(t,name='Tag2',scaleMin=2,scaleMax=1)]))
            assert report['partial'] and report['reviewScale']==['Tag2'] and len(report['unresolved'])==2 and report['reviewSharedAddresses']
            rows=[dict(ms=i,active=True,good=True) for i in range(8)]
            rows[1]['active']=False
            rows[3]['good']=False
            rows[6]['event']='on'
            rows[7].update(event='ack',user='QA')
            rows.append(dict(ms=8,active=False,good=True,event='off'))
            seq=tool('alarm_sequence',rows=rows,delayMs=2)
            assert not seq['issues'] and seq['on']==seq['off']==seq['ack']==seq['bad']==1
            rows[7]['user']=''
            assert tool('alarm_sequence',rows=rows,delayMs=2)['issues']
            samples=[dict(tags=dict(X=dict(quality=q,value=v))) for q,v in [(128,4),(0,4),(128,4),(128,0)]]
            r=tool('sample_check',samples=samples,expected={'X':[4,None,4,0]},goodCodes=[128])
            assert r['passed'] and r['bad']==1 and r['zeros']==1
            assert not tool('sample_check',samples=samples,expected={'X':[4,0,4,0]},goodCodes=[128])['passed']
            project=Path(tmp)/'Example.mcp'
            project.touch()
            prev=tool('project_manifest',project=str(project))
            project.write_bytes(b'test')
            (Path(tmp)/'Fixture.pdl').touch()
            diff=tool('project_manifest',project=str(project),baseline=prev['hashes'])
            assert diff['changed']==['Example.mcp'] and diff['added']==['Fixture.pdl']
            assert tool('web_pdl',project=str(project))['partial']
            print('Offline checks OK')
            return True
        finally:
            p.stdin.close()
            try: p.wait(8)
            finally:
                timer.cancel()
                if p.poll() is None:p.kill()

if __name__=='__main__':
    if not __debug__: raise RuntimeError('Run without -O')
    verify(Path(sys.argv[1]).resolve(strict=True))
