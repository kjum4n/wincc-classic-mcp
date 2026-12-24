"""Deterministic virtual points and demo message codec."""
import math,sys,json,re
from pathlib import Path

def require(ok,reason):
    if not ok:raise ValueError(reason)

def waveform(t,x):
    mode=t.get('signal','constant')
    if mode=='constant':return t['value']
    period=t['period']
    require(type(period) in (int,float) and .1<=period<=86400,'period in seconds')
    phase=(x/period+t.get('phase',0))%1
    if mode=='sequence':
        a=t['values']
        require(isinstance(a,list) and 1<=len(a)<=1000,'sequence values')
        return a[int(phase*len(a))]
    if mode=='square':
        duty=t.get('duty',.5)
        require(0<duty<1,'square duty')
        if t['type']=='bit':return phase<duty
        z=int(phase<duty)
    elif mode=='ramp':z=phase
    elif mode=='triangle':z=1-abs(2*phase-1)
    elif mode=='sine':z=.5-.5*math.cos(phase*math.tau)
    else:raise ValueError('Unknown signal')
    v=t['min']+(t['max']-t['min'])*z
    return v if t['type']=='float' else round(v)

def validate(s,convert):
    for t in s['points']:
        require(not set(t)&{'write','scale','bias','rawType'},'simulation uses engineering values, read only')
        convert(t,waveform(t,0))
        mode=t.get('signal','constant')
        if mode=='sequence':
            for v in t['values']:convert(t,v)
        elif mode!='constant' and t['type']!='bit':
            for key in ('min','max'):convert(t,t[key])
    for a,b in s.get('outages',[]):
        require(0<=a<b<=86400,'outage [start,end] seconds')

def sample(s,x,convert):
    if any(a<=x<b for a,b in s.get('outages',[])):raise TimeoutError('Simulated outage')
    return {t['name']:convert(t,waveform(t,x)) for t in s['points']}

def codec(q):
    maps=json.loads(Path(__file__).with_name('comap_profiles.json').read_text(encoding='utf8'))
    model=q['model'];prefix=q.get('prefix','');enc=q.get('encoding','cp1251')
    require(enc in ('ascii','cp1251','cp1252','utf-8') and re.fullmatch('[a-zA-Z0-9_]{0,16}',prefix),'encoding or prefix')
    size=maps[model].get('messageBytes',54)
    slots=[[] for _ in range(5)]
    for t in maps[model]['points']:
        if t['name']=='MessageCount':count=dict(name=prefix+t['name'],type=t['type'])
        if t['section']=='messages':
            i,w=map(int,re.fullmatch('Msg([1-5])W([0-9]+)',t['name']).groups())
            slots[i-1].append((2*w-2,4 if t['type']=='dword' else 2,prefix+t['name'],t['type']))
    layout=sorted((i*size+start,n,name,ty) for i,slot in enumerate(slots) for start,n,name,ty in slot)
    pos=0
    for start,n,name,ty in layout:
        require(pos==start,'message gap or overlap')
        pos+=n
    require(pos==size*5,'incomplete map')
    if q.get('messages') is not None:
        msgs=q['messages']
        require(isinstance(msgs,list) and len(msgs)<=5,'Up to five messages')
        points=[dict(count,value=len(msgs))]
        buf=b''
        for i in range(5):
            raw=msgs[i].encode(enc) if i<len(msgs) else b''
            require(len(raw)<=size and all(c>=32 for c in raw),'message size or control character')
            buf+=raw.ljust(size,b'\0')
        for start,n,name,ty in layout:
            points.append(dict(name=name,type=ty,value=int.from_bytes(buf[start:start+n],'big')))
        return dict(points=points)
    values=q['values']
    def get(name,n):
        v=values.get(name)
        if isinstance(v,dict):
            quality=v.get('quality')
            require(type(quality)==int and quality&192 in (128,192),'quality '+name)
            v=v.get('value')
        require(type(v) in (float,int) and 0<=v<256**n and int(v)==v,'invalid or missing '+name)
        return int(v)
    total=get(count['name'],4);result=[]
    for i in range(min(total,5)):
        try:
            raw=b''.join(get(name,n).to_bytes(n,'big')[max(0,i*size-start):(i+1)*size-start] for start,n,name,_ in layout if start<(i+1)*size and start+n>i*size)
            require(len(raw)==size,'incomplete map')
            text=bytes(c for c in raw if c>=32).decode(enc).rstrip(' ')
            result.append(dict(slot=i+1,text=text,valid=True))
        except ValueError as e:result.append(dict(slot=i+1,error=str(e),valid=False))
    return dict(count=total,truncated=total>5,messages=result)

if __name__=='__main__':print(json.dumps(codec(json.load(sys.stdin))))
