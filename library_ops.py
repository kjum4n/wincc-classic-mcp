"""Project-bound ODK and GDO tools. No direct database writes."""
import os,json,sys,subprocess,re,uuid
from pathlib import Path
root=Path(__file__).resolve().parent
sys.path.insert(0,str(root))
import graphics,tag_ops
from tag_ops import check,sha,integer,TYPES
def ident(v):
    check(isinstance(v,str) and re.fullmatch('[A-Za-z][A-Za-z0-9_]{0,29}',v),'Short identifier required')
    return v
def run(r):
    tag_ops.r=r
    q=r['request'];a=q['action'];p=r['project']
    def native(mode,*args,stdin=None):
        proc=subprocess.run([str(root/('logging%d.exe'%r['sdk'])),mode,p,*map(str,args)],input=stdin,capture_output=True,timeout=18,cwd=r['bin'],creationflags=subprocess.CREATE_NO_WINDOW)
        check(proc.returncode==0,'ODK exit '+str(proc.returncode))
        data=json.loads(proc.stdout)
        check(data['ok'],str(data))
        return data
    def get(k):return graphics.archives(p,k)
    if a=='session':return native('session',integer(q.get('level',1),1,999))
    if a=='runtimeText':return native('text_rt',integer(q['id'],1,2147483647))
    if a=='users':return dict(accounts=get('users'),wholeLines=get('rights'))
    if a=='structures':return dict(types=get('structures'))
    job=dict(action=a,project=p)
    if a in ('text','texts','newText','setText','languages'):
        languages=native('text_languages',0,0)
        if a=='languages':return languages
        lang=integer(q.get('lcid',1033),1,65535)
        check(lang in [x['id'] for x in languages['rows']],'Unknown language')
        if a=='texts':return native('text_list',integer(q.get('offset',0),0,2000000),lang)
        i=0 if a=='newText' else integer(q['id'],1,2147483647)
        old=native('text_get',i,lang) if i else None
        if a=='text':return old
        value=q['text']
        check(isinstance(value,str) and 0<len(value)<=1024 and '\0' not in value,'Text length')
        check(set(q)<={'action','id','text','lcid'} and (i or 'id' not in q),'Invalid text fields')
        job.update(id=i,lcid=lang,text=value)
        if not i:
            old=native('text_list',0,lang)
            check(all(t['text']!=value for t in old['rows']),'Text already exists')
            old=old['total']
    elif a in ('addUser','removeUser','changePassword'):
        n=ident(q['name'])
        check(len(n)<=24,'User name too long')
        old=get('users')
        own=next((t for t in old if t['name'].lower()==n.lower()),None)
        job.update(name=n)
        if a=='addUser':
            check(not own and set(q)=={'action','name','group','timeout'},'New account, group and timeout required')
            group=next((t for t in old if t['groupId']==-1 and t['name']==q['group'] and t['id']>1000),None)
            check(group,'Non-administrator group required')
            job.update(group=group['name'],timeout=integer(q['timeout'],1,60))
        else:
            check(set(q)=={'action','name','id'} and own and own['id']==q['id'] and own['groupId']>1000 and own['id']!=10,'Select a matching non-admin account')
            check(not any(t['id']==q['id'] and t['line']==1 for t in get('rights')),'Protected account')
            job.update(id=own['id'])
    elif a in ('group','removeGroup'):
        check(set(q)=={'action','name','id'},'Group id and name required')
        i=integer(q['id'],1001,9999);n=ident(q['name'])
        check(len(n)<=24,'Group name too long')
        old=get('users')
        if a=='group':check(all(t['id']!=i and t['name'].lower()!=n.lower() for t in old),'Already exists')
        else:
            check(any(t['id']==i and t['name']==n and t['groupId']==-1 for t in old),'Not a matching group')
            check(not any(t['groupId']==i for t in old) and not any(t['id']==i for t in get('rights')),'Group in use')
        job.update(id=i,name=n)
    elif a in ('structure','instance'):
        old=get('structures');n=ident(q['name']);job.update(name=n)
        tags=tag_ops.odk('read')['items']
        check(not any(t['name'].lower()==n.lower() for t in tags+old),'Name in use')
        if a=='structure':
            members=[];seen=set()
            check(set(q)=={'action','name','members'} and 1<=len(q['members'])<=64,'1..64 members')
            for f in q['members']:
                m=ident(f['name']);ty=f['type']
                check(set(f)=={'name','type'} and ty in TYPES[1:10] and m.lower() not in seen,'Unknown or duplicate member')
                code=TYPES.index(ty);seen.add(m.lower())
                members.append(dict(name=m,code=code,size=[0,1,1,1,2,2,4,4,4,8][code]))
            job.update(members=members,size=sum(f['size'] for f in members))
        else:
            check(set(q)=={'action','name','type'},'Instance fields')
            typ=next((t for t in old if t['name']==ident(q['type'])),None)
            check(typ and typ.get('members') and all(f['code'] in range(1,10) and f['flags']==2 for f in typ['members']),'Expected a flat internal type')
            job.update(type=typ['name'],typeId=typ['id'],size=typ['size'])
    else:raise ValueError('Unknown library request')
    digest=sha([job,old])
    result=dict(planHash=digest,job=job)
    if not r['expectedHash']:return result
    check(r['expectedHash']==digest,'Preview has changed')
    log=Path(r['lab'])/('Library_'+uuid.uuid4().hex+'.json')
    log.write_text(json.dumps(dict(before=old,**result),ensure_ascii=False),encoding='utf8')
    try:
        if a in ('addUser','removeUser','changePassword'):
            if a=='removeUser':native('user_remove',n)
            else:
                def secret(k):
                    v=os.environ.get('WINCC_MCP_'+k+'_'+n,'')
                    check(0<len(v)<=64 and v.isprintable(),'Provide WINCC_MCP_'+k+'_'+n+' in the server process')
                    return (v+'\n').encode('utf8')
                password=secret('NEW')
                if a=='addUser':native('user_add',n,job['group'],job['timeout'],stdin=password)
                else:native('user_password',n,stdin=password+secret('OLD'))
            item=next((t for t in get('users') if t['name']==n),None)
            check(item is None if a=='removeUser' else item and (a!='addUser' or item['groupId']==group['id'] and (item['timeout']&1023)==job['timeout']),'Account readback failed')
        elif a in ('newText','setText'):
            v=native('text_new' if not i else 'text_set',i,lang,value)
            item=native('text_get',v['id'],lang)
            check(item['text']==value,'Text mismatch')
        else:
            tag_ops.odk('read')
            proc=subprocess.run([str(root/'ProjectGdo.exe')],input=json.dumps(job).encode(),capture_output=True,cwd=r['bin'],timeout=35,creationflags=subprocess.CREATE_NO_WINDOW)
            msg=proc.stdout.decode('ascii','replace')
            if a in ('group','removeGroup'):
                item=next((t for t in get('users') if t['id']==i),None)
                ok=item is None if a=='removeGroup' else item and item['name']==n and item['groupId']==-1
            elif a=='structure':
                item=next((t for t in get('structures') if t['name']==n),None)
                ok=item and item['size']==job['size'] and [dict(name=f['name'],code=f['code'],size=f['size']) for f in item.get('members',[])]==members
            else:
                item={t['name']:t['type'] for t in tag_ops.odk('read')['items'] if t['name']==n or t['name'].startswith(n+'.')}
                ok=item=={n:typ['id'],**{n+'.'+f['name']:f['code'] for f in typ['members']}}
            check(ok,'Readback failed '+msg)
            if msg!='ok':result['gdoWarning']=msg
        return dict(verified=True,item=item,journal=str(log),**result)
    except Exception as e:raise ValueError(f'Inspect project and {log} before retry: {e}') from e
if __name__=='__main__':
    try:print(json.dumps(run(json.load(sys.stdin))))
    except Exception as e:sys.exit(str(e)[:700])
