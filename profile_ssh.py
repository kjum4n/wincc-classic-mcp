"""Generate a separate Codex stdio transport. Never edits the active config."""
import argparse, base64, hashlib, json, os, re, struct
from pathlib import Path

def profile(folder,host,port,user,identity,public,remote,full=False):
    folder=Path(folder).resolve()
    identity=Path(identity).resolve(strict=True)
    if not identity.is_file() or not 1<=port<=65535: raise ValueError('key/port')
    if not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9.-]*',host) or not re.fullmatch(r'[a-zA-Z0-9_][a-zA-Z0-9_.-]*',user): raise ValueError('host/user')
    if not re.fullmatch(r'[A-Za-z]:\\(?:[A-Za-z0-9_-][A-Za-z0-9_.-]*\\)+WinCC\.Mcp\.exe',remote): raise ValueError('Use absolute Windows path without spaces')
    if any(c in str(folder)+str(identity) for c in '%\r\n$'): raise ValueError('Unsafe SSH path expansion')
    kind,key,*_=Path(public).read_text(encoding='utf-8-sig').split()
    blob=base64.b64decode(key,validate=True)
    if kind!='ssh-ed25519' or len(blob)!=51 or blob[:19]!=struct.pack('>I',11)+b'ssh-ed25519'+struct.pack('>I',32): raise ValueError('Expected server Ed25519 public key')
    fp='SHA256:'+base64.b64encode(hashlib.sha256(blob).digest()).decode().rstrip('=')
    ssh=Path(os.environ['SystemRoot'])/'System32/OpenSSH/ssh.exe'
    if not ssh.is_file(): raise FileNotFoundError(ssh)
    folder.mkdir(parents=True,exist_ok=False)
    pin=folder/'known_hosts'
    pin.write_text(f"{host if port==22 else f'[{host}]:{port}'} {kind} {key}\n",encoding='ascii')
    options=['BatchMode=yes','IdentitiesOnly=yes','PreferredAuthentications=publickey','StrictHostKeyChecking=yes',
        'HostKeyAlgorithms=ssh-ed25519','UpdateHostKeys=no','GlobalKnownHostsFile=none',
        'UserKnownHostsFile="'+pin.as_posix()+'"','ClearAllForwardings=yes','ForwardAgent=no','ForwardX11=no',
        'ConnectTimeout=10','ServerAliveInterval=15','ServerAliveCountMax=3','ConnectionAttempts=1']
    args=['-F','none','-T','-p',str(port),'-i',str(identity)]
    for opt in options: args.extend(['-o',opt])
    args.extend(['-l',user,host,remote if full else remote+' --ssh-audit'])
    config='[mcp_servers.wincc_ssh]\ncommand = '+json.dumps(str(ssh))+'\nargs = '+json.dumps(args,ensure_ascii=False)+'\nstartup_timeout_sec = 45\ntool_timeout_sec = 180\n'
    (folder/'codex.toml').write_text(config,encoding='utf8')
    return fp

if __name__=='__main__':
    p=argparse.ArgumentParser()
    for k in ['folder','host','user','identity','public']: p.add_argument('--'+k,required=True)
    p.add_argument('--remote',default=r'C:\WinCC_MCP\server06\WinCC.Mcp.exe')
    p.add_argument('--port',type=int,default=22)
    p.add_argument('--full',action='store_true',help='Expose normal tool set only on an isolated engineering copy')
    print(profile(**vars(p.parse_args())))
