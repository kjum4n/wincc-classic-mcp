"""Offline WinCC Classic PDL inventory. Never runs embedded scripts."""
import base64, collections, io, json, re, sys, xml.etree.ElementTree as ET
from pathlib import Path
import olefile

def number(b):
    return int.from_bytes(b,'little')

def strings(data):
    marker=b'\xff\xfe\xff'
    i=0
    while (j:=data.find(marker,i))>=0 and j+4<=len(data):
        start=j+4
        n=data[j+3]
        if n==255:
            n=number(data[start:start+2])
            start+=2
        end=start+2*n
        if end>len(data) or n>8192:
            i=j+3
            continue
        yield j,end,data[start:end].decode('utf-16le','replace')
        i=end

def dynamics(d):
    # Record layouts observed in local Classic pictures. Reject unknown layouts.
    records=list(re.finditer(rb'\x03...\x00(.)(?=\xff\xfe\xff)',d,re.S))
    if len(records)!=number(d[:4]) or (records and records[0].start()!=4):
        raise ValueError("DynamicsStream header/count")
    for i,m in enumerate(records):
        block=d[m.end():records[i+1].start() if i+1<len(records) else None]
        kind=m[1][0]
        fields=list(strings(block))
        vals=[x[2] for x in fields]
        gaps=[block[a:b] for a,b in zip([0]+[x[1] for x in fields],[x[0] for x in fields]+[len(block)])]
        shape=[len(g) for g in gaps]
        row=dict(index=i,record=kind,object=vals[0] if vals else '',type='unknown')
        if kind==1 and shape==[0,0,0,4]:
            row.update(type='direct',property=vals[1],tag=vals[2])
        elif kind==12 and shape==[0,0,0,0]:
            row.update(type='dynamic',property=vals[2],tag=vals[1])
        elif kind==17 and shape==[0,0,4,0]:
            row.update(type='reference',tag=vals[2])
        elif kind==9 and shape==[0,0,8,0,0,0,0]:
            row.update(eventId=number(gaps[2][:4]),value=vals[3],target=vals[4],mode=gaps[2][4:].hex())
            if vals[5]=='PictureName' and vals[3].lower().endswith('.pdl'):
                row.update(type='navigation',picture=vals[3])
            elif gaps[2][5:]==b'\x02\x00\x00':
                row.update(type='possibleWrite',tag=vals[5],property=vals[1])
            else:
                row.update(type='propertyAction',property=vals[5])
        elif kind in (6,16) and shape==[0,0,4]:
            row.update(type='eventReference',eventId=number(gaps[2]))
        if row['type']=='unknown':
            row.update(fields=vals[:12])
        yield row

def scripts(d):
    xml=d.decode('utf-16le').strip('\x00\ufeff \r\n')
    if '<!DOCTYPE' in xml.upper():
        raise ValueError("DTD")
    for node in ET.fromstring(xml).iter('Script'):
        src=''.join(node.itertext()).replace('\r','').replace('\n\n','\n')
        lang=node.get('Language','')
        parts=list(re.finditer(r'(?im)^[ \t]*(?:(?:private|public)\s+)?(?:sub|function)\s+(\w+)',src))
        for j,m in enumerate(parts):
            name=m[1]
            obj,_,event=name.rpartition('_')
            obj=re.sub(r'X([0-9a-fA-F]{4})',lambda t:chr(int(t[1],16)),obj)
            yield dict(language=lang,object=obj,event=event,name=name,code=src[m.start():parts[j+1].start() if j+1<len(parts) else None].strip())
        prefix=src[:parts[0].start()] if parts else src
        if prefix.strip():
            yield dict(language=lang,object='',event='',name=node.get('Name',''),code=prefix.strip())

def preview(f):
    from PIL import Image
    data=f.getproperties('\x05SummaryInformation').get(17,b'')
    if data[:4]!=bytes([8,0,0,0]):
        raise ValueError('No CF_DIB preview')
    w,h=number(data[8:12]),number(data[12:16])
    if data[4:8]==bytes([40,0,0,0]) and data[16:24]==bytes([1,0,24,0,0,0,0,0]) and 0<w<=4096 and 0<h<=4096 and len(data)==44+w*h*3:
        pad=bytes((-3*w)%4)
        data=data[:44]+b''.join(data[i:i+3*w]+pad for i in range(44,len(data),3*w))
    with Image.open(io.BytesIO(data[4:]),formats=['DIB']) as im:
        if im.width*im.height>4000000:
            raise ValueError('Preview too large')
        im.thumbnail((800,800))
        buf=io.BytesIO()
        im.save(buf,'PNG')
        return base64.b64encode(buf.getvalue()).decode()

def analyse(path,mode):
    if path.stat().st_size>64*1024**2:
        raise ValueError('PDL >64 MiB')
    rows=collections.defaultdict(list)
    with olefile.OleFileIO(str(path)) as f:
        for stream,key,parser in [('DynamicsStream','bindings',dynamics),('Events','actions',scripts)]:
            if f.exists(stream):
                try:
                    rows[key]=list(parser(f.openstream(stream).read()))
                except Exception as e:
                    rows['errors'].append(dict(stream=stream,error=str(e)))
        if mode=='search' and f.exists('Contents'):
            rows['search']=[dict(offset=i,text=t[:1024]) for i,_,t in strings(f.openstream('Contents').read()) if t.strip()]
        if mode in ('preview','report'):
            try:
                rows['preview']=[dict(png=preview(f))]
            except Exception as e:
                rows['errors'].append(dict(stream='preview',error=str(e)))
    for b in rows['bindings']:
        if b.get('tag'):
            rows['tags'].append(dict(b,source='DynamicsStream'))
        if b['type']=='navigation':
            rows['navigation'].append(b)
    for a in rows['actions']:
        for i,line in enumerate(a['code'].splitlines(),1):
            if line.lstrip().startswith(("'",'//')):
                continue
            target=re.fullmatch(r'(?i)\s*HMIRuntime\s*\.\s*BaseScreenName\s*=\s*"([^"]+)"\s*(?:\x27.*)?',line)
            if target:
                picture=target[1]
                if not picture.lower().endswith('.pdl'):
                    picture+='.pdl'
                rows['navigation'].append(dict(object=a['object'],event=a['event'],source=a['name'],line=i,picture=picture))
            writes=re.search(r'(?i)(?:\.\s*Write\b|\bSetTag\w*\s*\(|\b(?:AckMessage\w*|Acknowledge\w*)\b|\bSmartTags\s*\(.+?\)\s*=)',line)
            if writes and not re.search(r'(?i)\bTags\s*\(\s*"[^"]+"\s*\)\s*\.\s*Write\b',line):
                rows['tags'].append(dict(object=a['object'],event=a['event'],source=a['name'],line=i,tag='?',type='possibleWrite',text=line[:512]))
            for t in re.finditer(r'(?i)\bTags\s*\(\s*"([^"\n]+)"\s*\)\s*(?:\.\s*(Read|Write)\b)?',line):
                rows['tags'].append(dict(object=a['object'],event=a['event'],source=a['name'],line=i,tag=t[1],type=(t[2] or 'literal').lower(),text=line[:512]))
    rows['writes']=[t for t in rows['tags'] if t['type'] in ('write','possibleWrite')]
    rows['summary']=[dict(bindings=len(rows['bindings']),unknown=sum(b['type']=='unknown' for b in rows['bindings']),
                          actions=len(rows['actions']),tags=len(set(t['tag'] for t in rows['tags'])),
                          writes=len(rows['writes']),navigation=len(rows['navigation']))]
    return rows

def multiple(rows):
    groups=collections.defaultdict(lambda:collections.defaultdict(set))
    for s,t in rows:
        groups[t['tag']][s,t['object']].add(t['type'])
    return [dict(tag=tag,count=len(g),locations=[dict(screen=s,object=o,kinds=sorted(k)) for (s,o),k in g.items()])
            for tag,g in sorted(groups.items()) if len(g)>1]


def run(q):
    mode=q['mode']
    names={Path(s).name.casefold() for s in q['allNames']}
    out=[]
    errors=[]
    total=0
    candidates=[]
    for s in q['files']:
        try:
            rows=analyse(Path(q['root'])/s,mode)
        except Exception as e:
            errors.append(dict(screen=s,error=str(e)))
            continue
        errors.extend(dict(screen=s,**e) for e in rows['errors'])
        if mode=='multiple':
            candidates.extend((s,t) for t in rows['writes'])
            continue
        for r in rows[mode]:
            if mode=='navigation':
                r['basenameFound']=Path(r['picture']).name.casefold() in names
            if q['query'].casefold() not in ' '.join(map(str,r.values())).casefold():
                continue
            if total>=q['offset'] and len(out)<q['limit']:
                if 'code' in r and len(r['code'])>16000:
                    r.update(code=r['code'][:16000],truncated=True)
                out.append(dict(screen=s,**r))
            total+=1
    if mode=='multiple':
        matches=[r for r in multiple(candidates) if q['query'].casefold() in str(r).casefold()]
        total=len(matches)
        out=matches[q['offset']:q['offset']+q['limit']]
    return dict(total=total,items=out,errors=errors[:50],errorCount=len(errors))

if __name__=='__main__':
    print(json.dumps(run(json.load(sys.stdin)),ensure_ascii=True))
