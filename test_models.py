import json
from pathlib import Path
from models import Model,evaluate
from device_io import compile_map,convert

def reject(f):
    try:f()
    except ValueError:return
    raise AssertionError('Expected rejection')

def test_models():
    profile=json.loads(Path(__file__).with_name('simulator38.json').read_text())
    before=json.loads(Path(__file__).with_name('simulator37.json').read_text())
    layout=compile_map(profile)
    assert layout['Tags'][:74]==compile_map(before)['Tags']
    gen,pump=profile['sources'][1:]
    for spec,seq in [(gen,[(399,0),(400,1),(351,1),(350,0)]),(pump,[(21,0),(20,1),(29,1),(30,0)])]:
        limit=spec['limits'][0];state={}
        for x,want in seq:
            v={limit['source']:(x,b'')}
            evaluate(spec,v,state,convert)
            assert v[limit['name']][0]==want
            blank={}
            evaluate(spec,blank,state,convert)
            assert not blank
        model=Model(spec)
        reject(lambda:model.command('close',None))
        reject(lambda:model.command('target',101))
        model.command('start',None)
        model.sample(model.last+1,convert)
        assert 0<model.speed<1
        model.command('trip',None)
        reject(lambda:model.command('start',None))
        reject(lambda:model.command('reset',None))
        model.sample(model.last+4,convert)
        model.command('reset',None)
        model.command('block',None)
        reject(lambda:model.command('start',None))
    pump['limits'][0]['name']='G38Power'
    reject(lambda:compile_map(profile))
    pump['limits'][0]['name']='P38Low'
    pump['limits'][0]['hysteresis']=0
    reject(lambda:compile_map(profile))
    print('PASS models, exact limits, gaps, interlocks, layout')
if __name__=='__main__':test_models()
