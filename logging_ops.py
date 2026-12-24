"""Guarded ODK operations with optimistic checks on the open copy."""
import json,sys,subprocess,uuid,re
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import tag_ops
from tag_ops import check,integer,sha

def name(v):
    check(isinstance(v,str) and re.fullmatch('[A-Za-z][A-Za-z0-9_]{0,30}',v),'Expected short identifier')
    return v

def run(r):
    tag_ops.r=r
    exe=Path(__file__).with_name('logging%d.exe'%r['sdk'])
    def native(mode,*args):
        proc=subprocess.run([str(exe),mode,r['project'],*map(str,args)],cwd=r['bin'],timeout=20,capture_output=True,creationflags=subprocess.CREATE_NO_WINDOW)
        check(proc.returncode==0,'ODK exited '+str(proc.returncode))
        d=json.loads(proc.stdout)
        if not d['ok']:
            if (mode,d.get('stage'),d.get('code')) in [('alarm_get','alarm_get',4101),('archive_get','archive_read',268435462),('tag_get','tag_read',268435466)]:return None
            raise ValueError(str(d)[:400])
        return d
    def vacant(i,s,b):
        other=native('alarm_conflict',i,s,b)['conflict']
        check(not other,f'{s}.{b} already assigned to alarm {other}')
    if 'action' in r:
        act=r['action']
        check(act in ('edit','delete','ack'),'Unknown action')
        i=r['alarmId'];a=r.get('archive');t=r.get('tag')
        info=dict(project=r['project'],action=act)
        if act=='ack':
            integer(i,1,2147483647)
            old=native('pending',i)
            info.update(alarmId=i,current=old,eligible=old['count']==1 and old['state']==1 and old['key']!='0-0')
        else:
            k=r['kind']
            if k=='alarm':
                check(not a and not t,'Alarm ID only')
                key=[integer(i,1,2147483647)];keys=['classId','typeId','source','bit','text']
            elif k=='tag':
                check(not i,'Archive and tag only')
                key=[name(a),name(t)];keys=['source','cycle','multiple']
            else:
                check(k=='archive' and not i and not t,'Archive only')
                key=[name(a)];keys=['comment','records']
            old=native(k+'_get',*key)
            check(old is not None,'Missing target')
            if k=='archive':
                check(old['type']==131073 and old['storage']==2,'Process disk archive required')
                check(act!='delete' or not old['children'],'Delete child tags explicitly first')
            if k=='alarm':check(old['source'] and old['status']==4,'Only archived process bit messages')
            fields=r.get('fields')
            if fields is None:fields={}
            check(type(fields)==dict and set(fields)<=set(keys) and bool(fields)==(act=='edit'),'Invalid fields')
            new=dict(old,**fields)
            args=list(key)
            if act=='edit':
                if k=='archive':
                    text=new['comment']
                    check(isinstance(text,str) and len(text)<=100 and text.isprintable() and all(ord(x)<65536 for x in text),'Invalid comment')
                    integer(new['records'],1,100000000)
                else:
                    types={x['name']:x['type'] for x in tag_ops.odk('read')['items']}
                    ty=types.get(name(new['source']))
                    if k=='tag':
                        check(ty in range(1,10),'Numeric source required')
                        check(new['cycle'] in ('500 ms','1 second','1 minute','1 hour','1 day'),'Invalid cycle')
                        integer(new['multiple'],1,1000)
                    else:
                        check(ty in range(1,8),'Integer source required')
                        integer(new['bit'],0,[0,1,8,8,16,16,32,32][ty]-1)
                        for keyname in ('classId','typeId'):integer(new[keyname],1,65535)
                        vacant(i,new['source'],new['bit'])
                        text=new['text']
                        check(isinstance(text,str) and 1<=len(text)<=64 and text.isprintable() and text.strip()==text and all(ord(x)<65536 for x in text),'Invalid text')
                args.extend(new[x] for x in keys)
            info.update(kind=k,key=key,before=old,after=new if act=='edit' else None,changes=int(act=='delete' or new!=old))
        digest=sha(info)
        info['planHash']=digest
        if not r['expectedHash']:return info
        check(r['expectedHash']==digest,'Changed preview')
        if act=='ack':check(info['eligible'],'Not a single active message')
        journal=Path(r['lab'])/('Logging_'+uuid.uuid4().hex+'.json')
        journal.write_text(json.dumps(info,ensure_ascii=False,indent=2),encoding='utf8')
        try:
            if act=='ack':
                import time
                native('ack',i,old['key'])
                for _ in range(6):
                    time.sleep(.35)
                    rows=native('events',i)['rows']
                    if rows and rows[0]['state']==3:
                        return dict(verified=True,event=rows[0],journal=str(journal),**info)
                raise ValueError('Check event history, acknowledgement not confirmed')
            if info['changes']:
                check(native(k+'_get',*key)==old,'Concurrent change')
                native(k+'_'+act,*args)
                check(native(k+'_get',*key)==info['after'],'Readback differs')
        except Exception as e:raise ValueError(f'Inspect state before retry, {journal}: {e}') from e
        return dict(verified=True,journal=str(journal),**info)
    if 'plan' not in r:
        a,t=r['archive'],r['tag']
        if a or t:
            check(not r['alarmId'],'Select one archive')
            return native('history',name(a),name(t),integer(r['seconds'],1,600))
        return native('events',integer(r['alarmId'],0,2147483647))
    p=r['plan']
    check(isinstance(p,dict) and set(p)<=set(['archives','tags','alarms']) and all(isinstance(v,list) for v in p.values()) and 1<=sum(map(len,p.values()))<=50,'Plan needs 1..50 items')
    types={t['name']:t['type'] for t in tag_ops.odk('read')['items']}
    changes=[];seen=set();current=[];archives={}
    def stage(kind,key,want,args,skip=False):
        identity=str((kind,key)).lower()
        check(identity not in seen,'Duplicate '+identity)
        seen.add(identity)
        d=None if skip else native(kind+'_get',*key)
        if d is None:changes.append([kind,key,want,args])
        else:
            check(all(d[k]==v for k,v in want.items()),'Conflict '+str(d))
            current.append(d)
        return d
    for a in p.get('archives',[]):
        archives[name(a)]=stage('archive',[a],dict(name=a,type=131073,storage=2),[a])
    for t in p.get('tags',[]):
        check(set(t)<={'archive','name','source','cycle','multiple'},'Unknown tag field')
        a=name(t['archive']);n=name(t['name']);s=name(t['source'])
        check(types.get(s) in range(1,10),'Unknown or nonnumeric tag '+s)
        if a not in archives:
            archives[a]=native('archive_get',a)
            check(archives[a] and archives[a]['type']==131073,'Include process archive in archives')
        c=t.get('cycle','1 second');m=integer(t.get('multiple',1),1,1000)
        check(c in ('500 ms','1 second','1 minute','1 hour','1 day'),'Invalid cycle')
        stage('tag',[a,n],dict(name=n,source=s,cycle=c,multiple=m),[a,n,s,c,m],archives[a] is None)
    bits=set()
    for t in p.get('alarms',[]):
        check(set(t)<={'id','source','bit','classId','typeId','text'},'Unknown alarm field')
        i=integer(t['id'],1,2147483647);s=name(t['source']);text=t['text']
        check(types.get(s) in range(1,8),'Integer alarm source required '+s)
        b=integer(t['bit'],0,[0,1,8,8,16,16,32,32][types[s]]-1)
        c=integer(t.get('classId',1),1,65535);y=integer(t.get('typeId',1),1,65535)
        check(isinstance(text,str) and 1<=len(text)<=64 and text.isprintable() and text.strip()==text and all(ord(x)<65536 for x in text),'Invalid alarm text')
        check((s.lower(),b) not in bits,'Duplicate alarm bit')
        bits.add((s.lower(),b))
        vacant(i,s,b)
        stage('alarm',[i],dict(id=i,source=s,bit=b,classId=c,typeId=y,text=text,status=4),[i,c,y,s,b,text])
    info=dict(project=r['project'],plan=p,current=current,changes=len(changes),create=[v[3] for v in changes])
    h=sha([info,types]);info.update(planHash=h)
    if not r['expectedHash']:return info
    check(r['expectedHash']==h,'Plan changed, preview again')
    journal=Path(r['lab'])/('Logging_'+uuid.uuid4().hex+'.json')
    journal.write_text(json.dumps(info,ensure_ascii=False,indent=2),encoding='utf8')
    try:
        for kind,key,want,args in changes:
            check(native(kind+'_get',*key) is None,'Already exists')
            native(kind,*args)
            d=native(kind+'_get',*key)
            check(d and all(d[k]==v for k,v in want.items()),'Readback differs '+str(d))
    except Exception as e:raise ValueError(f'Possible partial import, check {journal}: {e}') from e
    return dict(verified=True,journal=str(journal),**info)

if __name__=='__main__':
    try:print(json.dumps(run(json.load(sys.stdin))))
    except Exception as e:sys.exit(str(e)[:1000])
