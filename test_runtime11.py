"""Read-only test on the running McpRuntime laboratory fixture. Never activates a project."""
from pathlib import Path
import sys,json,subprocess,os
cli=os.environ.get('GRAPHICS_TEST_CLI',str(Path(__file__).with_name('cli.py')))
tags='McpRead McpPulse McpEvent McpVbs McpModule McpClock McpBac McpCheck'.split()
def observe(table,samples):
    args=dict(project=sys.argv[1],screen='McpRuntime',tags=tags,table=table,controls=['OnlineTrend',table],samples=samples,intervalMs=1400)
    return json.loads(subprocess.check_output([sys.executable,'-X','utf8',cli,'runtime_observe',json.dumps(args)],encoding='utf-8',timeout=38))
if __name__=='__main__':
    a=observe('OnlineTable',11)
    b=observe('SecondTable',2)
    Path(sys.argv[2]).write_text(json.dumps([a,b],indent=2,ensure_ascii=False),encoding='utf8')
    values=lambda k:[s['tags'][k]['value'] for s in a['samples']]
    for k in tags:
        v=values(k)
        print(k,v)
        assert v[-1]>v[0] and all(s['tags'][k]['quality']==128 for s in a['samples'])
    delta=lambda k:values(k)[-1]-values(k)[0]
    assert abs(delta('McpBac')-delta('McpRead'))<=2
    assert abs(delta('McpCheck')*5-delta('McpPulse'))<=5
    assert delta('McpBac')>3*delta('McpCheck')>0
    assert all(v%5==0 for v in values('McpPulse'))
    for k in ['McpModule','McpEvent']:
        assert any(y==x*2 for x,y in zip(values('McpPulse'),values(k)))
    for i,result in enumerate([a,b],1):
        last=result['samples'][-1]
        z,t=last['controls']
        assert z['visible'] and z['fields']['TrendCount']==2 and z['fields']['TrendVisible']
        assert t['visible'] and t['fields']['ValueColumnTagName']==f'过程值归档\\A{i}颚破电流_r'
        assert [line['tag'] for line in z['series'] if line['visible'] and line['provider']==1]==[fr'过程值归档\A{j}颚破电流_r' for j in [1,2]]
        vals=[float(row[1]) for row in last['rows'] if row[1].isnumeric()]
        print(result['table'],vals)
        assert len(set(vals))>=2 and all((20<=v<50 if i==1 else 41<=v<=75) for v in vals if v!=0)
    print("PASS")
