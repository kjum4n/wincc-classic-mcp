"""Smoke test a generated profile, without opening a WinCC project."""
import subprocess,sys,json,tomllib
from pathlib import Path
def check(path):
    cfg=tomllib.loads(Path(path).read_text('utf8'))['mcp_servers']['wincc_ssh']
    req=[dict(jsonrpc='2.0',id=1,method='initialize',params=dict(protocolVersion='2025-06-18',capabilities={},clientInfo=dict(name='profile-check',version='1'))),
         dict(jsonrpc='2.0',method='notifications/initialized'),
         dict(jsonrpc='2.0',id=2,method='tools/list',params={}),
         dict(jsonrpc='2.0',id=3,method='tools/call',params=dict(name='wincc_environment',arguments={}))]
    audit=cfg['args'][-1].endswith(' --ssh-audit')
    import threading
    with subprocess.Popen([cfg['command'],*cfg['args']],stdin=-1,stdout=-1) as p:
        watchdog=threading.Timer(60,p.kill)
        watchdog.start()
        try:
            results={}
            for r in req:
                p.stdin.write(json.dumps(r).encode()+b'\n')
                p.stdin.flush()
                if 'id' not in r: continue
                while True:
                    line=p.stdout.readline()
                    if not line: raise RuntimeError('SSH/MCP closed before reply')
                    answer=json.loads(line)
                    if answer.get('id')==r['id']: break
                results[r['id']]=answer['result']
            p.stdin.close()
            if p.wait(timeout=10) or results[1]['serverInfo']['name']!='wincc-classic' or results[3].get('isError') or not results[3]['content']:
                raise RuntimeError('MCP environment check failed')
            names={t['name'] for t in results[2]['tools']}
            allowed={'wincc_'+n for n in ('environment','installation_check','session_info','channel_inventory',
                'access_plan','topology_audit','web_map','alarm_sequence','tag_audit','sample_check')}
            if results[1]['serverInfo']['version']!='0.30.0' or (audit and names!=allowed) or (not audit and len(names)!=94):
                raise RuntimeError('Unexpected MCP version or permission profile')
            print(results[1]['serverInfo'],len(results[2]['tools']),'tools, environment OK')
        finally:
            watchdog.cancel()
            if p.poll() is None: p.kill()
if __name__=='__main__': check(sys.argv[1])
