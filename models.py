"""Local training models. No client sockets, driver access or writes."""
import math,threading,time,re,json
from pathlib import Path

def need(ok,reason):
    if not ok:raise ValueError(reason)
def finite(v):
    return type(v) in (int,float) and math.isfinite(v)

def outputs(s):
    k=s['model'];prefix=s['prefix']
    need(k in ('genset','pump') and re.fullmatch('[A-Za-z][A-Za-z0-9_]{0,16}',prefix),'model or prefix')
    keys='State RPM Fault Blocked Target'
    if k=='genset':keys+=' Breaker Frequency Voltage Power Fuel Temperature Oil RunHours Energy'
    else:keys+=' Flow Pressure Power RunHours Volume'
    return [dict(name=prefix+n,type='word' if n in ('State','RPM','Fault','Blocked','Breaker') else 'float',value=0) for n in keys.split()]

def validate(s):
    need(s['points']==outputs(s),'Use generated points for model')
    for k,v in [('ratedRPM',60000),('ratedPower',100000),('ratedFlow',100000),('ratedPressure',1000),('rampSeconds',3600)]:
        if k in s:need(finite(s[k]) and .1<=s[k]<=v,k)

class Model:
    def __init__(self,s):
        validate(s)
        self.s=s;self.lock=threading.Lock();self.last=time.monotonic()
        self.run=self.fault=self.blocked=self.breaker=False
        self.speed=self.load=self.hours=self.total=0.
        self.target=0 if s['model']=='genset' else 100
        self.temp=20.;self.fuel=100.
    def command(self,action,value):
        with self.lock:
            if action=='start':
                need(not self.fault and not self.blocked and self.speed==0 and self.fuel>0,'Start inhibited')
                self.run=True
            elif action in ('stop','trip','block'):
                self.run=self.breaker=False
                if action=='trip':self.fault=True
                if action=='block':self.blocked=True
            elif action=='unblock':self.blocked=False
            elif action=='reset':
                need(not self.run and not self.speed and not self.blocked,'Wait for stop and unblock')
                self.fault=False
            elif action=='target':
                need(finite(value) and 0<=value<=100,'Target percent')
                self.target=value
            elif action in ('close','open'):
                need(self.s['model']=='genset','Breaker only on genset')
                if action=='close':need(self.run and self.speed>=.99 and not self.fault and not self.blocked,'Genset not ready')
                self.breaker=action=='close'
            else:raise ValueError('Unknown simulation command')
            return dict(state='accepted',action=action,group=self.s['group'],target=self.target,run=self.run,fault=self.fault,blocked=self.blocked,breaker=self.breaker)
    def sample(self,now,convert):
        with self.lock:
            s=self.s;gen=s['model']=='genset'
            dt=max(0,min(5,now-self.last));self.last=now
            def move(x,y,d):return max(x-d,min(y,x+d))
            demand=(1 if gen else self.target/100) if self.run else 0
            self.speed=move(self.speed,demand,dt/s.get('rampSeconds',3))
            self.load=move(self.load,self.target/100,dt/2) if self.breaker else 0.
            x=self.speed
            power=(self.load if gen else x**3)*s.get('ratedPower',500 if gen else 30)
            self.hours+=dt/3600 if x else 0
            state=4 if self.fault else 5 if self.blocked else 3 if not self.run and x else 0 if not self.run else 1 if x!=demand else 2
            v=dict(State=state,RPM=round(x*s.get('ratedRPM',1500 if gen else 2900)),Fault=int(self.fault),Blocked=int(self.blocked),Target=self.target,Power=power,RunHours=self.hours)
            if gen:
                self.temp+=(20+55*x+15*self.load-self.temp)*(1-math.exp(-dt/30))
                self.fuel=max(0,self.fuel-(x*.002+power*.00002)*dt)
                if not self.fuel:self.run=self.breaker=False;self.fault=True
                self.total+=power*dt/3600
                v.update(Breaker=int(self.breaker),Frequency=x*50,Voltage=x*400,Fuel=self.fuel,Temperature=self.temp,Oil=4*x,Energy=self.total)
            else:
                flow=x*s.get('ratedFlow',100)
                self.total+=flow*dt/3600
                v.update(Flow=flow,Pressure=x*x*s.get('ratedPressure',6),Volume=self.total)
            return {t['name']:convert(t,v[t['name'][len(s['prefix']):]]) for t in s['points']}

def limits(s):
    points={t['name']:t for t in s['points']}
    for a in s.get('limits',[]):
        need(set(a)=={'name','source','direction','threshold','hysteresis'},'limit fields')
        need(a['source'] in points and points[a['source']]['type']!='bit','Analog point in same group required')
        need(a['direction'] in ('high','low') and finite(a['threshold']) and finite(a['hysteresis']) and a['hysteresis']>0,'limit parameters')
        yield dict(name=a['name'],type='word')

def evaluate(s,values,state,convert):
    for a in s.get('limits',[]):
        key=a['name']
        if a['source'] not in values:continue
        diff=(values[a['source']][0]-a['threshold'])*(1 if a['direction']=='high' else -1)
        if diff>=0:state[key]=1
        elif diff<=-a['hysteresis']:state[key]=0
        values[key]=convert(dict(type='word'),state.get(key,0))

if __name__=='__main__':
    import sys
    s=json.load(sys.stdin)
    s.update(points=outputs(s),kind='sim')
    validate(s)
    print(json.dumps(s))
