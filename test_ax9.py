"""Test five installed Siemens ActiveX controls via the deployed or staged MCP."""
import os,json,subprocess,sys,uuid
from pathlib import Path
cli=os.getenv("GRAPHICS_TEST_CLI",str(Path(__file__).with_name("cli.py")))
project=Path(sys.argv[1])
screen=sys.argv[2] if len(sys.argv)>2 else "Ax"+uuid.uuid4().hex[:9]+".pdl"
def call(tool,**kw):
    p=subprocess.run([sys.executable,'-X','utf8',cli,'graphics_'+tool,json.dumps(dict(project=str(project),screen=screen,**kw))],capture_output=True,encoding='utf8',timeout=135)
    assert p.returncode==0,p.stderr[-520:]
    return json.loads(p.stdout)
ops=[dict(op='screen',values=dict(Width=1280,Height=900,BackColor=0xF3F1ED))]
names=['OnlineTrend','OnlineTable','FunctionTrend','BarChart','Alarm']
for i,k in enumerate(names):
    ops.append(dict(op='activeX',progId=f'CCAx{k}Control.Ax{k}Control.1',name=k,values=dict(Left=20+(i%2)*630,Top=20+290*(i//2),Width=610 if i<4 else 1240,Height=270)))
if __name__=='__main__':
    res=call("edit",operations=ops,expectedHash="NEW")
    assert res['verified']
    for op in ops[1:]:
        n=op['name']
        d=call('read',name=n)['result']
        assert d['object']['progId']==op['progId'] and d['object']['Width']==op['values']['Width']
        print(n,'read',len(d['properties']),'properties','Caption' in d['properties'],flush=True)
    saved=call('edit',operations=[dict(op='set',name='OnlineTrend',values=dict(Left=24,Caption='Trend AI48'))],expectedHash=res['after'])
    assert call('read',name='OnlineTrend')['result']['properties']['Caption']['value']=='Trend AI48'
    assert call('restore',backupId=saved['backupId'],after=saved['after'])['after']==res['after']
    print("PASS ActiveX readback, caption, rollback",flush=True)
    print(call('export')['result']['png'])
