"""Bounded DA helper and OPC source quality."""
import subprocess,sys,threading,queue,time,json
from pathlib import Path

class Da:
    def __init__(self,s,browse=False):
        self.s=s
        exe=Path(__file__).with_name('OpcDa%d.exe'%s.get('bits',32))
        self.proc=subprocess.Popen([str(exe)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True,
             encoding='utf8',creationflags=subprocess.CREATE_NO_WINDOW)
        self.lines=queue.Queue()
        def pump():
            try:
                for line in self.proc.stdout:self.lines.put(line)
            finally:self.lines.put(None)
        threading.Thread(target=pump,daemon=True).start()
        q=dict(progId=s['progId'])
        if browse:q.update(filter=s.get('filter',''),offset=s.get('offset',0))
        else:q.update(items=[t['item'] for t in s['points']])
        try:self.send(json.dumps(q))
        except Exception:self.close();raise
    def __enter__(self):return self
    def send(self,text):
        self.proc.stdin.write(text+'\n')
        self.proc.stdin.flush()
    def read(self,browse=False):
        if not browse:
            try:self.send('read')
            except OSError:pass
        try:line=self.lines.get(timeout=6)
        except queue.Empty:raise TimeoutError('OPC DA timeout')
        if not line:raise RuntimeError('OPC DA process exited')
        response=json.loads(line)
        if response.get('error'):raise RuntimeError(response['error'])
        return response
    def close(self):
        try:self.proc.stdin.close()
        except OSError:pass
        try:self.proc.wait(timeout=.5)
        except subprocess.TimeoutExpired:self.proc.kill();self.proc.wait()
    def __exit__(self,*args):self.close()

def ua_node(d,t):
    from asyncua import ua
    node=ua.NodeId.from_string(t['node'])
    if t.get('namespaceUri'):
        uri=t['namespaceUri']
        if not hasattr(d,'ns_cache'):d.ns_cache={}
        if uri not in d.ns_cache:d.ns_cache[uri]=d.get_namespace_index(uri)
        node=ua.NodeId(node.Identifier,d.ns_cache[uri],node.NodeIdType)
    return d.get_node(node)
def write_point(s,d,t,v):
    if s['kind']=='ua':
        from asyncua import ua
        node=ua_node(d,t)
        ty=node.read_data_type_as_variant_type()
        expected={'bit':'Boolean','word':'UInt16','sword':'Int16','dword':'UInt32','sdword':'Int32','float':'Float'}
        if ty.name!=expected[t['type']]:raise ValueError('UA type mismatch')
        node.write_value(float(v) if t['type']=='float' else v,ty)
    else:
        d.send(json.dumps(dict(index=s['points'].index(t),type=t['type'],value=v)))
        if not d.read(True).get('accepted'):raise ValueError('DA write failed')

def read_group(s,d,convert):
    points=s['points']
    if s['kind']=='ua':
        from asyncua import ua
        rows=[]
        for i in range(0,len(points),64):
            nodes=[ua_node(d,t) for t in points[i:i+64]]
            for dv in d.read_attributes(nodes):
                rows.append(dict(quality=dv.StatusCode.value,stamp=int(dv.SourceTimestamp.timestamp()*1000) if dv.SourceTimestamp else 0,
                    value=dv.Value.Value if dv.Value else None,error=None if dv.StatusCode.is_good() else dv.StatusCode.name))
        api='UA'
    else:
        resp=d.read()
        rows=resp['rows'];api=resp['api']
    values={};diag={}
    for t,r in zip(points,rows,strict=True):
        n=t['name'];stamp=r.get('stamp')
        age=int(time.time()*1000)-stamp if stamp else None
        quality=r.get('quality')
        diag[n]=dict(api=api,quality=quality,sourceTimeMs=stamp or None,sourceAgeMs=age)
        try:
            if r.get('error'):raise ValueError(r['error'])
            if api!='UA' and quality&192!=192:raise ValueError('DA quality 0x%04X'%quality)
            limit=s.get('maxAgeMs',0)
            if limit and (age is None or age>limit or age< -limit):raise ValueError('Source timestamp outside window')
            values[n]=convert(t,r['value'])
        except Exception as ex:diag[n]['error']=str(ex)[:160]
    return values,diag
if __name__=='__main__':
    s=json.load(sys.stdin)
    with Da(s,True) as d:print(json.dumps(d.read(True)))
