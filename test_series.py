from pathlib import Path
import os,sys,subprocess,json,hashlib,uuid
cli=os.getenv("GRAPHICS_TEST_CLI",str(Path(__file__).with_name("cli.py")))
p=Path(sys.argv[1])
screen=sys.argv[2] if len(sys.argv)>2 else 'Curves'+uuid.uuid4().hex[:7]+'.pdl'
def call(mode,reject=False,**args):
    cmd='archive_tags' if mode=='archive_tags' else 'graphics_'+mode
    if mode!='archive_tags':args['screen']=screen
    r=subprocess.run([sys.executable,'-X','utf8',cli,cmd,json.dumps(dict(project=str(p),**args))],capture_output=True,encoding='utf8',timeout=140)
    if reject:
        assert r.returncode and 'Archive tag not found' in r.stderr,r.stderr
        return
    assert not r.returncode,r.stderr[-530:]
    return json.loads(r.stdout)
def digest(file):return hashlib.sha256((p.parent/'GraCS'/file).read_bytes()).hexdigest().upper()
arc='过程值归档'
ops=[]
for k in ['OnlineTrend','OnlineTable','BarChart','FunctionTrend']:
    for i in [1,2]:
        spec=dict(op='series',name=k,title='Motor'+str(i),archive=arc,tag=f'A{i}颚破电流_r')
        if i==2:spec.update(action='add')
        if k=='FunctionTrend':spec.update(yTag=f'A{i}电压_r')
        if k!='OnlineTable':spec.update(values=dict(Color=0x817500 if i==1 else 0x2279D1,LineWidth=2))
        ops.append(spec)
ops.extend([dict(op='alarmFilter',name='Alarm',scope='fixed',min=1),dict(op='alarmFilter',name='Alarm',scope='user',max=100,start='2024-01-01 00:00:00')])
if __name__=='__main__':
    print('Catalog',len(call('archive_tags')),flush=True)
    orig=digest('Controls90.pdl')
    r=call('edit',source='Controls90.pdl',expectedHash=orig,operations=ops)
    old=r['after']
    print('PASS saved',screen,flush=True)
    for k in ['OnlineTrend','OnlineTable','BarChart','FunctionTrend']:
        rows=call('read',name=k)['result']['series']
        assert len(rows)==2
        for i,v in enumerate(rows,1):
            assert v['Provider']==1 and v['Name']=='Motor'+str(i)
            assert v.get('TagName',v.get('TagNameX'))==arc+f'\\A{i}颚破电流_r'
            if k=='FunctionTrend':assert v['TagNameY']==arc+f'\\A{i}电压_r'
        print('PASS',k,flush=True)
    values=call('read',name='Alarm')['result']['properties']
    assert values['DefaultMsgFilterSQL']['value']=='MSGNR >= 1' and values['MsgFilterSQL']['value']=="MSGNR <= 100 AND DATETIME >= '2024-01-01 00:00:00'"
    call('edit',True,expectedHash=old,operations=[dict(ops[0],tag='missing')])
    assert digest(screen)==old
    z=call('edit',expectedHash=old,operations=[dict(op='series',name='OnlineTrend',action='remove',index=1),dict(op='alarmFilter',name='Alarm',scope='user',clear=True)])
    assert call('restore',after=z['after'],backupId=z['backupId'])['after']==old and digest('Controls90.pdl')==orig
    print('PASS filters, unknown tag, remove, rollback')
    print(call('export')['result']['png'])
