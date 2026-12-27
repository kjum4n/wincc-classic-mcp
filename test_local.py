import asyncio as a, asyncssh, json, tempfile, tomllib, hashlib, sys, subprocess, time, os
from pathlib import Path
from profile_ssh import profile
base=Path(__file__).resolve().parent
exe=(Path(sys.argv[1]) if len(sys.argv)>1 else base/'WinCC.Mcp.exe').resolve(strict=True)
def require(x,msg):
    if not x: raise RuntimeError(msg)
async def main(tmp):
    host='127.0.0.1'
    def key(): return asyncssh.generate_private_key('ssh-ed25519')
    server,other=key(),key()
    user='local_mcp_qa'
    ident=tmp/'id_ed25519'
    sid=subprocess.check_output(['whoami.exe','/user','/fo','csv','/nh']).split(b',')[-1].strip().strip(b'"').decode('ascii')
    subprocess.run(['icacls.exe',str(tmp),'/inheritance:r','/grant:r','*'+sid+':(OI)(CI)F'],check=True,stdout=-1)
    subprocess.run(['ssh-keygen.exe','-q','-t','ed25519','-f',str(ident),'-N',''],check=True)
    client=asyncssh.read_public_key(str(ident)+'.pub')
    project=tmp/'Fixture'/'Sample.mcp'
    project.parent.mkdir()
    project.touch()
    (project.parent/'ДГУ_тест.pdl').touch()
    server.write_public_key(tmp/'host.pub')
    other.write_public_key(tmp/'wrong.pub')
    starts=[]; exits=[]
    class Auth(asyncssh.SSHServer):
        def begin_auth(self,u): return True
        def public_key_auth_supported(self): return True
        def validate_public_key(self,u,k): return u==user and k==client
    async def run(ch):
        if ch.command not in (str(exe),str(exe)+' --ssh-audit') or ch.term_type:
            ch.exit(126);return
        proc=await a.create_subprocess_exec(str(exe),*(['--ssh-audit'] if ch.command.endswith(' --ssh-audit') else []),cwd=tmp,stdin=-1,stdout=-1,stderr=-1)
        starts.append(proc.pid)
        async def pump(src,dst):
            while data:=await src.read(65536):
                dst.write(data);await dst.drain()
        async def feed():
            try: await pump(ch.stdin,proc.stdin)
            finally: proc.stdin.close()
        inp=a.create_task(feed())
        try:
            await a.gather(pump(proc.stdout,ch.stdout),pump(proc.stderr,ch.stderr))
            rc=await proc.wait();exits.append(rc);ch.exit(rc)
        finally:
            inp.cancel()
            if proc.returncode is None: proc.kill();await proc.wait()
    result={}
    async with asyncssh.listen(host,0,server_factory=Auth,server_host_keys=[server],process_factory=run,encoding=None) as listener:
        port=listener.get_port()
        def generate(label,pub,full=False):
            out=tmp/label
            profile(out,host,port,user,ident,tmp/pub,str(exe),full)
            cfg=tomllib.loads((out/'codex.toml').read_text('utf8'))['mcp_servers']['wincc_ssh']
            return [cfg['command'],*cfg['args']]
        cmd=generate('local profile','host.pub')
        async def spawn(args):
            return await a.create_subprocess_exec(*args,stdin=-1,stdout=-1,stderr=-1,limit=16*1024*1024)
        bad=await spawn(generate('bad','wrong.pub'))
        _,err=await bad.communicate()
        require(bad.returncode!=0 and b'Host key verification failed' in err and not starts,err[:500])
        result['wrong_host_key_rejected']=True
        for n in range(2):
            p=await spawn(cmd if n==0 else generate('full','host.pub',True))
            async def rpc(idx,method,params):
                req=dict(jsonrpc='2.0',method=method,params=params)
                if idx: req['id']=idx
                p.stdin.write(json.dumps(req).encode()+b'\n');await p.stdin.drain()
                if not idx: return
                while True:
                    line=await p.stdout.readline()
                    if not line: raise RuntimeError((await p.stderr.read())[:800])
                    obj=json.loads(line)
                    if obj.get('id')==idx:
                        if idx==4 and n==0 and 'error' in obj: return dict(isError=True)
                        require('result' in obj,str(obj)[:350]);return obj['result']
            try:
                info=await rpc(1,'initialize',dict(protocolVersion='2025-06-18',capabilities={},clientInfo=dict(name='ssh-test',version='1')))
                await rpc(None,'notifications/initialized',{})
                tools=await rpc(2,'tools/list',{})
                names=sorted(t['name'] for t in tools['tools'])
                require('wincc_environment' in names,'tools')
                env=await rpc(3,'tools/call',dict(name='wincc_environment',arguments={}))
                require(not env.get('isError') and env['content'],str(env)[:250])
                if n==0:
                    require('wincc_inventory' not in names and 'wincc_alarm_ack' not in names,'audit leak')
                    denied=await rpc(4,'tools/call',dict(name='wincc_inventory',arguments=dict(project=str(project))))
                    require(denied.get('isError'),'unexpected access')
                else:
                    inv=await rpc(4,'tools/call',dict(name='wincc_inventory',arguments=dict(project=str(project),extension='.pdl')))
                    require(not inv.get('isError') and json.loads(inv['content'][0]['text'])['files'][0]['path']=='ДГУ_тест.pdl',str(inv)[:300])
                    result['fixture_inventory_cyrillic']=True
                result['session'+str(n+1)]=dict(server=info['serverInfo'],protocol=info['protocolVersion'],tools=len(names),environment_bytes=len(json.dumps(env).encode()))
            finally:
                p.stdin.close()
                try: await a.wait_for(p.wait(),10)
                except TimeoutError: p.kill();await p.wait();raise
            require(p.returncode==0,str(await p.stderr.read())[:400])
        from check_profile import check
        await a.to_thread(check,tmp/'local profile'/'codex.toml')
        result['profile_check']=True
    require(len(starts)==3 and exits==[0,0,0],str(exits))
    result.update(loopback=host,ssh_server='AsyncSSH '+asyncssh.__version__,client=subprocess.getoutput('ssh.exe -V'),mcp_sha256=hashlib.sha256(exe.read_bytes()).hexdigest(),exit_codes=exits,time=time.strftime('%Y-%m-%dT%H:%M:%S%z'),listener_closed=not listener.is_serving() if hasattr(listener,'is_serving') else None)
    try: await a.open_connection(host,port)
    except ConnectionRefusedError: result['listener_closed']=True
    else: raise RuntimeError('port still open')
    print(json.dumps(result,indent=2))
    (base/'Proof.json').write_text(json.dumps(result,indent=2),'utf8')
with tempfile.TemporaryDirectory() as tmp:
    a.run(a.wait_for(main(Path(tmp)),75))
