"""Field acquisition, read-only loopback and explicit guarded MCP commands."""
import secrets,queue
from concurrent.futures import Future
import sys,struct,socket,socketserver,time,threading,json,re,ipaddress,math,os
from urllib.parse import urlparse
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
sys.path.insert(0,str(Path(__file__).absolute().parent/'device_lib'))
import models
FMT={'word':'H','sword':'h','dword':'I','sdword':'i','float':'f','bit':'?'}
FC={'coil':1,'discrete':2,'holding':3,'input':4}

def check(ok,msg):
    if not ok:raise ValueError(msg)
def numeric(n,lo,hi):
    check(type(n)==int and lo<=n<=hi,'Range '+str((n,lo,hi)));return n
def host(v):
    a=ipaddress.IPv4Address(str(v))
    check(not (a.is_multicast or a.is_unspecified or a.is_reserved),'Unicast IPv4 required')
    return str(a)
def crc(data):
    n=65535
    for v in data:
        n^=v
        for _ in range(8):n=(n>>1)^(0xa001 if n&1 else 0)
    return struct.pack('<H',n)
def exact(f,n):
    data=b''
    while len(data)<n:
        chunk=f(n-len(data))
        if not chunk:raise TimeoutError('Short read')
        data+=chunk
    return data
def width(t):return struct.calcsize('>'+FMT[t])
def compile_map(p):
    port=numeric(p['port'],1024,65535);conn=p['connection']
    valid=lambda n:re.fullmatch('[A-Za-z][A-Za-z0-9_]{0,31}',n)
    check(valid(conn) and 1<=len(p['sources'])<=32,'Connection or source count')
    buses={};groups=set();tags=[];names=set();pos=[0,0]
    for s in p['sources']:
        k=s['kind'];group=s['group']
        check(valid(group) and group.lower() not in groups and s['points'],'Unique groups required')
        groups.add(group.lower())
        check(k in ('rtu','tcp','s7','ua','da','sim'),'Invalid protocol')
        numeric(s.get('pollMs',500),100,60000)
        if 'model' in s and k=='sim':models.validate(s)
        if k=='rtu':
            check(re.fullmatch('COM[1-9][0-9]{0,2}',s['com']) and s.get('parity','N') in ['N','E','O'],'COM or parity')
            numeric(s.get('baud',9600),300,921600);numeric(s.get('stop',1),1,2)
            fmt=(s.get('baud',9600),s.get('parity','N'),s.get('stop',1))
            check(buses.setdefault(s['com'],fmt)==fmt,'Conflicting settings on RTU bus')
        if k in ('tcp','s7'):
            ip=host(s['ip']);remote=numeric(s.get('port',502 if k=='tcp' else 102),1,65535)
            check(not(ip.startswith('127.') and remote==port),'Loop to gateway')
        if k in ('tcp','rtu'):numeric(s['unit'],1 if k=='rtu' else 0,247 if k=='rtu' else 255)
        if k=='s7':numeric(s['rack'],0,7);numeric(s['slot'],0,31)
        if k in ('ua','da') and 'isolateQuality' in s:check(type(s['isolateQuality'])==bool,'isolateQuality must be boolean')
        if k in ('ua','da'):numeric(s.get('maxAgeMs',0),0,86400000)
        if k=='da':
            check(re.fullmatch('[A-Za-z][A-Za-z0-9_.]{1,99}',s['progId']),'Invalid ProgID')
            check(s.get('bits',32) in (32,64),'DA architecture')
        if k=='ua':
            url=urlparse(s['endpoint'])
            check(url.scheme=='opc.tcp' and url.username is None and url.hostname and url.port and url.port!=port and not url.fragment and not url.query,'Invalid endpoint')
            if 'identity' in s:
                check(valid(s['identity']) and re.fullmatch(r'urn:[A-Za-z0-9:_.-]+',s['uri']),'Identity or URI')
            else:check(url.hostname in ('127.0.0.1','::1'),'Remote UA requires identity')
        for t in s['points']:
            name=t['name'];ty=t['type'];bit=int(ty=='bit')
            check(valid(name) and name.lower() not in names and ty in FMT,'Duplicate name or invalid type')
            names.add(name.lower())
            raw=t.get('rawType',ty)
            if 'rawType' in t:check(k in ('tcp','rtu') and raw in FMT and raw!='bit' and ty=='float' and 'write' not in t,'rawType for scaled read-only registers')
            if k in ('tcp','rtu'):
                check(t['area'] in FC and (FC[t['area']]<=2)==bool(bit),'Modbus type')
                numeric(t['number'],1,65534 if width(raw)==4 else 65535)
                check(t.get('order','ABCD') in ('ABCD','BADC','CDAB','DCBA'),'Byte order')
            if k=='s7':
                numeric(t['db'],1,65535);numeric(t['offset'],0,65536-width(ty))
                if bit:numeric(t['bit'],0,7)
            if k=='da':check(0<len(t['item'])<=300 and t['item'].isprintable(),'ItemID')
            if k=='ua' and 'namespaceUri' in t:check(0<len(t['namespaceUri'])<=400 and t['namespaceUri'].isprintable(),'namespaceUri')
            if k=='ua':check(re.fullmatch(r'(?:ns=\d+;)?[isgb]=[^\r\n]{1,400}',t['node']),'UA NodeId')
            if not bit:
                for key in ('scale','bias'):check(math.isfinite(t.get(key,1)),'Scaling')
            if k in ('ua','da') and s.get('isolateQuality',len(s['points'])>1):
                pos[bit]+=2000 if bit else 125
            pos[bit]+=1
            check(pos[bit]+(width(ty)==4)<=65535,'Address limit, split profile or disable isolateQuality')
            tags.append(dict(Name=name,Group=group,Type=ty,Area='coil' if bit else 'holding',Number=pos[bit],Connection=conn))
            if width(ty)==4:pos[bit]+=1

        if k=='sim':
            import simulation
            simulation.validate(s,convert)
        blocks(s);validate_writes(s)
        pos[0]+=1;pos[1]+=1
    for s in p['sources']:
        for t in models.limits(s):
            name=t['name']
            check(valid(name) and name.lower() not in names and pos[0]<65535,'Limit name or address')
            names.add(name.lower());pos[0]+=1
            tags.append(dict(Name=name,Group=s['group'],Type='word',Area='holding',Number=pos[0],Connection=conn))
    check(len(tags)<=500,'Max 500 points')
    return dict(Channels=[dict(Driver='Modbus TCPIP')],Connections=[dict(Name=conn,IP='127.0.0.1',UnitId=1,Port=port,CPU=0,Swap=0)],Tags=tags)
def exchange(s,d,request,seq,size,write=False):
    fn=request[1]
    if s['kind']=='rtu':
        d.reset_input_buffer()
        d.write(request+crc(request));d.flush()
        try:
            head=exact(d.read,3)
            n=0 if head[1]&128 else size-3
            data=head+exact(d.read,n)
            check(crc(data)==exact(d.read,2),'RTU CRC')
        finally:time.sleep(max(.002,40/s.get('baud',9600)))
    else:
        d.sendall(struct.pack('>HHH',seq,0,len(request))+request)
        tid,proto,length=struct.unpack('>HHH',exact(d.recv,6))
        check((tid,proto)==(seq,0) and length in (3,size),'MBAP')
        data=exact(d.recv,length)
    check(data[0]==s['unit'],'Unit mismatch')
    if data[1]==fn|128:raise ValueError('Modbus exception '+str(data[2]))
    if write:
        check(data==request[:6],'Write echo mismatch')
        return
    check(data[:3]==request[:2]+bytes([size-3]),'Modbus reply')
    return data[3:]

def blocks(s):
    runs=[]
    if s['kind'] not in ('rtu','tcp'):return runs
    for t in sorted(s['points'],key=lambda x:(x['area'],x['number'])):
        area=t['area'];start=t['number']-1;end=start+max(1,width(t.get('rawType',t['type']))//2)
        limit=numeric(s.get('maxBits',2000),1,2000) if FC[area]<=2 else numeric(s.get('maxRegisters',125),1,125)
        check(end-start<=limit,'Point wider than block')
        if not runs or runs[-1][0]!=area or start>runs[-1][2] or end-runs[-1][1]>limit:
            runs.append([area,start,end,[t]])
        else:
            runs[-1][2]=max(end,runs[-1][2]);runs[-1][3].append(t)
    return runs

def reorder(b,order):
    if len(b)==2:return b[::-1] if order in ('BADC','DCBA') else b
    return bytes(b['ABCD'.index(c)] for c in order)

def scan(s,d,seq,runs):
    values={}
    for area,start,end,points in runs:
        fn=FC[area];n=end-start
        seq=(seq+1)%65536
        b=exchange(s,d,struct.pack('>BBHH',s['unit'],fn,start,n),seq,3+((n+7)//8 if fn<=2 else n*2))
        for t in points:
            off=t['number']-1-start
            if fn<=2:v=bool(b[off//8]&(1<<(off%8)))
            else:
                kind=t.get('rawType',t['type'])
                raw=reorder(b[off*2:off*2+width(kind)],t.get('order','ABCD'))
                v=struct.unpack('>'+FMT[kind],raw)[0]
            values[t['name']]=convert(t,v)
    return values,seq

def validate_writes(s):
    for t in s['points']:
        if 'write' not in t:continue
        w=t['write']
        opc=s['kind'] in ('ua','da')
        check(opc or s['kind'] in ('tcp','rtu') and s['unit']!=0 and t['area'] in ('coil','holding'),'Write destination')
        if opc:
            key='node' if s['kind']=='ua' else 'item'
            check(len({x[key] for x in s['points']})==len(s['points']),'Duplicate OPC destination')
        check(s.get('pollMs',500)<=2000,'Write group pollMs must be <=2000')
        check(type(w)==dict and set(w)==({'permit','block'} if t['type']=='bit' else {'permit','block','min','max'}),'Write policy')
        flags={x['name'] for x in s['points'] if (x['type']=='bit' and 'write' not in x if opc else x['area']=='discrete')}
        check(w['permit']!=w['block'] and {w['permit'],w['block']}<=flags,'Separate discrete inputs required')
        if t['type']!='bit':
            check(all(type(w[x]) in (float,int) and math.isfinite(w[x]) for x in ('min','max')) and w['min']<=w['max'],'Limits')
            check(t.get('scale',1)==1 and t.get('bias',0)==0,'Commands use unscaled points')

def write_frame(s,t,value):
    w=t['write'];ty=t['type'];addr=t.get('number',1)-1
    if ty=='bit':
        check(type(value)==bool,'Boolean command')
        if s['kind'] in ('ua','da'):return None
        return struct.pack('>BBHH',s['unit'],5,addr,65280 if value else 0)
    check(type(value) in (float,int) and math.isfinite(value) and w['min']<=value<=w['max'],'Outside limits')
    raw=struct.pack('>'+FMT[ty],value)
    check(struct.unpack('>'+FMT[ty],raw)[0]==value,'Value must be exactly representable')
    if s['kind'] in ('ua','da'):return None
    return struct.pack('>BBH',s['unit'],6 if len(raw)==2 else 16,addr)+(b'\0\2\4' if len(raw)==4 else b'')+reorder(raw,t.get('order','ABCD'))

def allowed(t,values,expected):
    w=t['write']
    check(values[w['permit']][0] is True and values[w['block']][0] is False,'No permit or blocked')
    check(values[t['name']][0]==expected,'Current value changed')



from contextlib import contextmanager
@contextmanager
def session(s):
    if s['kind']=='sim':yield None;return
    k=s['kind']
    if k=='rtu':
        import serial
        with serial.Serial(s['com'],s.get('baud',9600),parity=s.get('parity','N'),stopbits=s.get('stop',1),timeout=.8,write_timeout=.8) as d:yield d
    elif k=='tcp':
        with socket.create_connection((s['ip'],s.get('port',502)),2) as d:yield d
    elif k=='da':
        from opc_client import Da
        with Da(s) as d:yield d
    elif k=='ua':
        from asyncua.sync import Client
        d=Client(s['endpoint'],timeout=3,sync_wrapper_timeout=6)
        try:
            if 'identity' in s:
                from asyncua.crypto.security_policies import SecurityPolicyBasic256Sha256
                root=Path(os.environ['LOCALAPPDATA'])/'WinCC.Mcp'/'UA'/s['identity']
                d.aio_obj.application_uri=s['uri']
                d.set_security(SecurityPolicyBasic256Sha256,root/'client.der',root/'key.pem',server_certificate=root/'server.der')
            d.connect()
            yield d
        finally:d.disconnect()
    else:
        import snap7
        d=snap7.Client()
        try:
            d.connect(s['ip'],s['rack'],s['slot'],tcp_port=s.get('port',102))
            yield d
        finally:d.disconnect()

def sample(s,t,d,seq):
    ty=t['type']
    if s['kind']=='s7':
        b=d.db_read(t['db'],t['offset'],width(ty))
        v=bool(b[0]&(1<<t['bit'])) if ty=='bit' else struct.unpack('>'+FMT[ty],b)[0]
    elif s['kind']=='ua':
        from asyncua import ua
        dv=d.get_node(ua.NodeId.from_string(t['node'])).read_data_value()
        check(dv.StatusCode.is_good(),str(dv.StatusCode))
        v=dv.Value.Value
    else:return scan(s,d,seq-1,blocks(dict(s,points=[dict(t,name=t.get("name",""))])))[0][t.get("name","")]
    return convert(t,v)

def convert(t,v):
    ty=t["type"]
    if ty=='bit':check(type(v)==bool,'Boolean expected')
    else:
        check(type(v) in (int,float),'Numeric expected')
        v=v*t.get('scale',1)+t.get('bias',0)
        check(math.isfinite(v),'Invalid value')
        if ty!='float':
            check(int(v)==v,'Fraction in integer');v=int(v)
    b=struct.pack('>'+FMT[ty],v)
    return v,b[2:]+b[:2] if len(b)==4 else b

class Gateway(socketserver.ThreadingTCPServer):
    daemon_threads=True
    def __init__(self,p):
        self.changes=compile_map(p)
        self.sim_start=time.monotonic();self.done=threading.Event();self.states={};self.layout={};self.count=0
        super().__init__(('127.0.0.1',p['port']),Handler)
        self.detail={}
        self.diag={s['group']:dict(scans=0,errors=0,consecutive=0,recoveries=0,lastError=None,lastGood=None,points={}) for s in p['sources']}
        self.preview=None
        self.writable={t['name']:(s,t) for s in p['sources'] for t in s['points'] if 'write' in t}
        if p.get('enableWrites') is not True:self.writable={}
        self.runs={s['group']:blocks(s) for s in p['sources']}
        self.jobs={g:queue.Queue() for g in self.runs}
        self.models={s['group']:models.Model(s) for s in p['sources'] if s['kind']=='sim' and 'model' in s}
        self.groups={s['group']:s for s in p['sources']}
        self.limit_state={}
        buses={}
        tags=iter(self.changes['Tags'])
        for s in p['sources']:
            g=s['group'];self.states[g]=(0,{},'waiting',0)
            for t in s['points']:
                a=next(tags);fn=FC[a['Area']]
                for i in range(max(1,width(t['type'])//2)):
                    self.layout[fn,a['Number']-1+i]=(g,t['name'],i*2)
            if s['kind']=='rtu':buses.setdefault(s['com'],[]).append(s)
            else:threading.Thread(target=self.poll,args=(s,),daemon=True).start()
        for a in tags:self.layout[3,a['Number']-1]=(a['Group'],a['Name'],0)
        for bus in buses.values():
            threading.Thread(target=self.bus,args=(bus,),daemon=True).start()
    def command(self,q):
        try:
            if 'simulationGroup' in q:
                model=self.models.get(q['simulationGroup'])
                check(model is not None,'Model not running')
                return model.command(q['action'],q.get('value'))
            prev=self.preview;self.preview=None
            name=q['name'];v=q['value'];token=q.get('token','')
            check(name in self.writable,'Point is read-only or unknown')
            s,t=self.writable[name];g=s['group']
            frame=write_frame(s,t,v)
            at,values,error,ttl=self.states[g]
            check(not error and time.monotonic()-at<min(3,ttl),'Stale or unavailable')
            current=values[name][0]
            allowed(t,values,current)
            check(current!=v,'Already at target')
            if not token:
                token=secrets.token_hex(16)
                self.preview=(token,name,v,current,time.monotonic()+30)
                return dict(state='preview',token=token,name=name,current=current,value=v,policy=t['write'],
                    destination={k:s[k] for k in ('kind','com','ip','port','unit','group','progId','endpoint') if k in s},
                    function=frame[1] if frame else 'OPC',number=t.get('number'),node=t.get('node'),namespaceUri=t.get('namespaceUri'),item=t.get('item'),expiresSeconds=30)
            check(prev and prev[:4]==(token,name,v,current) and time.monotonic()<prev[4],'Expired or changed preview')
            future=Future()
            self.jobs[g].put((future,t,current,v,frame,time.monotonic()+4))
            try:return future.result(timeout=5)
            except TimeoutError:
                if future.cancel():return dict(state='rejected',error='Scan timeout')
                return dict(state='unknown',error='Verify device before retry')
        except Exception as ex:return dict(state='rejected',error=str(ex) or 'Not writable')

    def acquire(self,s,d,seq):
        if s['kind']=='sim':
            import simulation
            if s['group'] in self.models:
                now=time.monotonic()
                if any(a<=now-self.sim_start<b for a,b in s.get('outages',[])):raise TimeoutError('Simulated outage')
                return self.models[s['group']].sample(now,convert),seq
            return simulation.sample(s,time.monotonic()-self.sim_start,convert),seq
        g=s['group']
        opc=s['kind'] in ('ua','da')
        def sample_all(seq):
            if not opc:return scan(s,d,seq,self.runs[g])
            from opc_client import read_group
            values,stats=read_group(s,d,convert)
            self.detail[g]=stats
            return values,seq
        if self.runs[g] or opc:
            began=time.monotonic()
            values,seq=sample_all(seq)
            try:f,t,current,v,frame,deadline=self.jobs[g].get_nowait()
            except queue.Empty:return values,seq
            if not f.set_running_or_notify_cancel():return values,seq
            try:
                allowed(t,values,current)
                check(time.monotonic()<min(deadline,began+2) and not self.done.is_set(),'Expired before sending')
            except Exception as ex:
                f.set_result(dict(state='rejected',error=str(ex)))
                return values,seq
            try:
                seq=(seq+1)%65536
                if opc:
                    from opc_client import write_point
                    write_point(s,d,t,v)
                else:exchange(s,d,frame,seq,6,True)
                values,seq=sample_all(seq)
                actual=values[t['name']][0]
                f.set_result(dict(state='verified' if actual==v else 'mismatch',actual=actual,name=t['name']))
            except Exception as ex:
                f.set_result(dict(state='unknown',error=str(ex)))
                raise
            return values,seq
        values={}
        for t in s['points']:
            if self.done.is_set():break
            seq=(seq+1)%65536
            values[t['name']]=sample(s,t,d,seq)
        return values,seq


    def record(self,g,start,values,error,ttl):
        now=time.monotonic()
        if not error:models.evaluate(self.groups[g],values,self.limit_state,convert)
        details=self.detail.pop(g,{})
        a=self.diag[g].copy()
        a.update(scans=a['scans']+1,durationMs=round(1000*(now-start),1),points=details)
        fail=error or next((v['error'] for v in details.values() if v.get('error')),None)
        if fail:
            a.update(errors=a['errors']+1,consecutive=a['consecutive']+1,lastError=fail)
        else:
            a.update(lastGood=now,consecutive=0,recoveries=a['recoveries']+int(a['consecutive']>0))
        self.diag[g]=a
        self.states[g]=(start,values,error,ttl)
    def bus(self,bus):
        due={s['group']:0 for s in bus}
        while not self.done.is_set():
            try:
                with session(bus[0]) as d:
                    while not self.done.is_set():
                        for s in bus:
                            g=s['group'];interval=s.get('pollMs',500)/1000
                            start=time.monotonic()
                            if start<due[g]:continue
                            try:
                                values,_=self.acquire(s,d,0)
                                self.record(g,start,values,None,max(3,interval*3,len(values)*.1))
                            except Exception as e:
                                self.record(g,start,{},str(e)[:300],0)
                                if not d.is_open or isinstance(e,OSError) and not isinstance(e,TimeoutError):raise
                                self.done.wait(max(.005,40/s.get('baud',9600)))
                            due[g]=time.monotonic()+interval
                        self.done.wait(max(0,min(due.values())-time.monotonic()))
            except Exception as e:
                for g in due:self.record(g,time.monotonic(),{},str(e)[:300],0)
                self.done.wait(1)
    def poll(self,s):
        g=s['group'];interval=s.get('pollMs',500)/1000;seq=0
        while not self.done.is_set():
            try:
                with session(s) as d:
                    while not self.done.is_set():
                        start=time.monotonic()
                        values,seq=self.acquire(s,d,seq)
                        self.record(g,start,values,None,max(3,interval*3,len(values)*.1))
                        self.done.wait(interval)
            except Exception as e:
                self.record(g,time.monotonic(),{},str(e)[:300] or type(e).__name__,0)
                self.done.wait(max(1,interval))
    def status(self):
        result={}
        for g,(at,values,error,ttl) in self.states.copy().items():
            age=time.monotonic()-at
            info=self.diag[g].copy()
            last=info.pop('lastGood')
            info.update(lastGoodAgeMs=None if last is None else int(1000*(time.monotonic()-last)),
                health='offline' if error or age>ttl or not values else 'degraded' if info['consecutive'] else 'good')
            result[g]=dict(diagnostics=info,ageMs=int(age*1000) if at else None,error=error or ('stale' if age>ttl else info['lastError'] if info['consecutive'] and not values else None),
                           values={n:v for n,(v,b) in values.items()} if age<=ttl else {})
        return dict(writable=list(self.writable),blocks={g:len(r) for g,r in self.runs.items() if r},running=True,requests=self.count,groups=result)
    def payload(self,fn,index,count):
        states=self.states.copy();result=bytearray((count+7)//8 if fn==1 else count*2)
        found=False
        for i in range(count):
            key=self.layout.get((fn,index+i))
            if not key:continue
            found=True
            g,n,o=key;at,data,error,ttl=states[g]
            if error or n not in data or time.monotonic()-at>ttl:
                # 0x0B makes this WinCC driver stop the entire connection on repeated item failures.
                return bytes([fn|128,2])
            b=data[n][1]
            if fn==1:result[i//8]|=b[0]<<(i%8)
            else:result[2*i:2*i+2]=b[o:o+2]
        if not found and not (fn==3 and index==0 and count==1):return bytes([fn|128,2])
        return bytes([fn,len(result)])+result

class Handler(socketserver.StreamRequestHandler):
    def handle(self):
        self.connection.settimeout(30)
        try:
            while not self.server.done.is_set():
                tid,proto,l,u=struct.unpack('>HHHB',exact(self.rfile.read,7))
                if proto or not 2<=l<=254:return
                data=exact(self.rfile.read,l-1);fn=data[0]
                self.server.count+=1
                out=bytes([fn|128,1])
                if fn in (1,3) and l==6 and u==1:
                    index,count=struct.unpack('>HH',data[1:])
                    out=self.server.payload(fn,index,count) if 1<=count<=(125 if fn==3 else 2000) else bytes([fn|128,3])
                self.wfile.write(struct.pack('>HHHB',tid,0,len(out)+1,u)+out)
        except OSError:pass
def emit(x):print(json.dumps(x,allow_nan=False),flush=True)
if __name__=='__main__':
    if len(sys.argv)==1:
        obj=json.load(sys.stdin)
        if 'probe' in obj:
            from opc_client import read_group
            s=obj['probe']
            check(s['kind'] in ('ua','da'),'UA/DA only')
            s=dict(s,group='Probe')
            port=65534 if s['kind']=='ua' and urlparse(s['endpoint']).port==65535 else 65535
            compile_map(dict(connection='ProbeLink',port=port,sources=[s]))
            start=time.monotonic()
            try:
                with session(s) as d:
                    data,meta=read_group(s,d,convert)
                health='good' if len(data)==len(meta) else 'degraded' if data else 'offline'
                emit(dict(health=health,elapsedMs=round(1000*(time.monotonic()-start)),values={k:v[0] for k,v in data.items()},points=meta))
            except Exception as exc:
                message=str(exc)[:500] or type(exc).__name__
                advice='Проверьте регистрацию COM-сервера и соответствие разрядности клиента.' if '80040154' in message else 'Проверьте доступность источника, настройки сеанса и права чтения.'
                if '80040154' in message and s.get('progId','').lower() in ('opcserver.wincc','opcserver.wincc.1'):
                    advice='Для WinCC 8.0 проверьте запуск OPC DA/A&E/HDA в свойствах компьютера проекта и активный Runtime. После остановки Runtime отключение COM ожидаемо.'
                emit(dict(health='offline',elapsedMs=round(1000*(time.monotonic()-start)),error=message,advice=advice,values={},points={}))
        elif 'browseUA' in obj:
            from asyncua import ua
            s=obj['browseUA']
            check(s['kind']=='ua','UA source only')
            s=dict(s,group='Browse',points=[dict(name='Browse',node=obj['node'],type='word')])
            compile_map(dict(connection='Browse',port=65535 if urlparse(s['endpoint']).port!=65535 else 65534,sources=[s]))
            offset=numeric(obj['offset'],0,1000000)
            with session(s) as d:
                entries=d.get_node(ua.NodeId.from_string(obj['node'])).get_children_descriptions()
                emit(dict(total=len(entries),items=[dict(node=x.NodeId.to_string(),name=x.BrowseName.Name,kind=x.NodeClass.name) for x in entries[offset:offset+100]]))
        else:
            emit(dict(changes=compile_map(obj),blocks={s['group']:[dict(area=a,number=b+1,count=e-b) for a,b,e,_ in blocks(s)] for s in obj['sources']}))
    else:
        managed=sys.argv[1]=='--serve'
        profile=json.loads(sys.stdin.readline() if managed else Path(sys.argv[1]).read_text(encoding='utf-8-sig'))
        with Gateway(profile) as gateway:
            threading.Thread(target=gateway.serve_forever,daemon=True).start()
            try:
                emit(gateway.status())
                if managed:
                    for line in sys.stdin:
                        if line.strip()=='stop':break
                        emit(gateway.status() if line.strip()=="status" else gateway.command(json.loads(line)))
                else:
                    while True:time.sleep(5);emit(gateway.status())
            finally:gateway.done.set();gateway.shutdown()
