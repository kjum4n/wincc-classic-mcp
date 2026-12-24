"""Conservative same-size patches on temporary copies. No WinCC execution."""
import sys,os
sys.path.insert(0,os.path.dirname(os.path.abspath(__file__)))
from pdl import analyse,strings,number,olefile,Path
import re,sys,json,hashlib

def require(condition,msg):
    if not condition:
        raise ValueError(msg)

def patch(file,mode,old,new):
    a,b=[s.encode('utf-16le') for s in (old,new)]
    require(0<len(a)==len(b)<=480 and a!=b and all(x.isprintable() for x in (old,new)),'Use different printable values with the same UTF-16 size')
    rows=analyse(file,'summary')
    require(not rows['errors'] and not rows['summary'][0]['unknown'],'Unsupported PDL')
    links=rows['bindings']
    if mode=='direct':
        require(all(re.fullmatch(r'[\w.]+',s) for s in (old,new)),'Unsupported tag name')
        hits=[r for r in links if r.get('tag')==old]
        require(len(hits)==1 and hits[0]['type']=='direct','One direct tag binding required')
        require(not any(r.get('tag')==old and r['source']!='DynamicsStream' for r in rows['tags']),'Script references')
    elif mode=='navigation':
        hits=[r for r in links if r.get('picture')==old]
        require(len(hits)==1 and hits[0]['type']=='navigation','One PictureName action required')
    elif mode=='event':
        hits=[r for r in rows['actions'] if old in r['code']]
        require(len(hits)==1 and hits[0]['code'].count(old)==1,'One exact event fragment required')
        require(re.fullmatch(r'[\w ".,+*/()=-]+',new) and len(old)>=5,'Single plain fragment required')
    else:
        raise ValueError('Invalid mode')
    with olefile.OleFileIO(str(file)) as f:
        streams={tuple(k):f.openstream(k).read() for k in f.listdir()}
    result={}
    offsets={}
    for k,data in streams.items():
        raw=[m.start() for m in re.finditer(re.escape(a),data)]
        if not raw:continue
        require(len(k)==1,'Nested reference')
        key=k[0]
        if mode=='event':
            require(key in ('Events','Contents') and len(raw)==1,'Ambiguous event reference')
            indices=raw
        else:
            require(key in ('Contents','DynamicsStream'),'Reference in another stream')
            fields=list(strings(data))
            indices=[end-len(a) for _,end,t in fields if t==old]
            if mode=='navigation' and key=='Contents':
                indices=[i for i in raw if i>=4 and number(data[i-4:i])==len(a)]
            for i in raw:
                require(i in indices or any(start+4<=i and i+len(a)<=end and t!=old for start,end,t in fields),'Unclassified reference')
        require(indices and (key!='DynamicsStream' or len(indices)==1),'Ambiguous serialized field')
        if key=='Contents' and mode=='direct':
            require(len(indices) in (2,3),'Unsupported number of Contents fields')
        buf=bytearray(data)
        for i in indices:
            require(buf[i:i+len(a)]==a,'Unexpected data')
            buf[i:i+len(a)]=b
        offsets[key]=indices
        result[k]=bytes(buf)
    require(set(offsets)=={'Contents','Events' if mode=='event' else 'DynamicsStream'},'Missing mirrored data')
    with olefile.OleFileIO(str(file),write_mode=True) as writer:
        for k,data in result.items():
            writer.write_stream(list(k),data)
    with olefile.OleFileIO(str(file)) as f:
        require(set(map(tuple,f.listdir()))==set(streams),'Changed stream list')
        for k,data in streams.items():
            require(f.openstream(list(k)).read()==result.get(k,data),'Stream verification failed')
    check=analyse(file,'summary')
    require(not check['errors'],'Parse failed')
    if mode=='event':
        expected=[dict(x,code=x['code'].replace(old,new)) for x in rows['actions']]
        require(check['actions']==expected and links==check['bindings'],'Unexpected event changes')
    else:
        require(check['actions']==rows['actions'],'Unexpected script changes')
        expected=[dict(x) for x in links]
        if mode=='navigation':
            expected[hits[0]['index']].update(picture=new,value=new)
        else:
            expected[hits[0]['index']].update(tag=new)
        require(check['bindings']==expected,'Unexpected binding changes')
    return dict(mode=mode,object=hits[0]['object'],offsets=offsets,streamsVerified=len(streams),sha256=hashlib.sha256(file.read_bytes()).hexdigest().upper())

if __name__=='__main__':
    req=json.load(sys.stdin)
    print(json.dumps(patch(Path(req['file']),req['mode'],req['old'],req['value'])))
