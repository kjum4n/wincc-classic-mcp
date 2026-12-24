import json
from pathlib import Path
from simulation import codec,sample
from device_io import convert,compile_map
def reject(fn):
    try:fn()
    except (ValueError,TimeoutError):return
    raise AssertionError('Unexpected success')

def test_all():
    models=json.loads(Path(__file__).with_name('comap_profiles.json').read_text(encoding='utf8'))
    for model in models:
        size=50 if model.endswith('50') else 54
        msgs=['Wrn Давление','X'*size,'Я3','Y'*size,'ZZ5']
        args=dict(prefix='Lab',model=model)
        points=codec(dict(**args,messages=msgs))['points']
        data={t['name']:t['value'] for t in points}
        read=lambda:codec(dict(**args,values=data))
        assert [i['text'] for i in read()['messages']]==msgs
        assert data['LabMsg1W1']==0x5772
        data['LabMessageCount']=7
        assert read()['truncated']
        data['LabMsg1W1']=dict(value=0,quality=0)
        assert not read()['messages'][0]['valid']
        data['LabMsg1W1']=dict(value=0x4100,quality=128)
        assert read()['messages'][0]['text'].startswith('An')
        del data['LabMsg1W1']
        assert not read()['messages'][0]['valid']
        reject(lambda:codec(dict(**args,messages=['x'*(size+1)])))
    s=dict(kind='sim',group='Test',outages=[[3,4]],points=[dict(name=m,type='word',signal=m,min=1,max=11,period=2) for m in ['ramp','sine','triangle','square']]+[dict(name='State',type='bit',signal='sequence',values=[True,False],period=2)])
    profile=dict(connection='Lab',port=15537,sources=[s])
    compile_map(profile)
    assert [v[0] for v in sample(s,1,convert).values()]==[6,11,11,1,False]
    reject(lambda:sample(s,3.1,convert))
    assert sample(s,4,convert)['State'][0]
    s['points'][0]['write']={}
    reject(lambda:compile_map(profile))
    print('OK',len(models),'profiles and simulator')
if __name__=='__main__':test_all()
