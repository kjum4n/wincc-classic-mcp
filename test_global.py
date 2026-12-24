"""End-to-end test for an open laboratory copy of DemoProject. No Runtime."""
from pathlib import Path
import json,hashlib,os,sys,subprocess,uuid
project=Path(sys.argv[1])
cli=os.getenv("GRAPHICS_TEST_CLI",str(Path(__file__).with_name("cli.py")))
fn="Mcp"+uuid.uuid4().hex[:8]
f=fn+".fct"
a=fn+".pas"
h=project.parent/"Library"/"AP_PBIB.H"
def digest(path):return hashlib.sha256(path.read_bytes()).hexdigest().upper()
def run(op,file=None,reject=False,**params):
    if file:params["file"]=file
    p=subprocess.run([sys.executable,"-X","utf8",cli,"global_"+op,json.dumps(dict(project=str(project),**params))],capture_output=True,encoding="utf-8",timeout=60)
    if reject:
        assert p.returncode and "isError" in p.stderr,p.stdout
        return
    assert not p.returncode,p.stderr[-600:]
    return json.loads(p.stdout)
def undo(file,r):
    z=run("restore",file,backupId=r["backupId"],after=r["after"])
    assert z["verified"] and z["after"]==r["before"],z
def save(file,source,before):
    z=run("edit",file,source=source,expectedHash=before)
    assert z.get("verified"),z
    q=run("read",file)
    assert q["hash"]==z["after"] and q["source"].replace("\r","").strip()==source.strip(),q
    c=run("compile",file)["compiler"]
    assert c["ok"] and c["streamBytes"]>0,c
    return z
if __name__=='__main__':
    base=digest(h)
    src='#include "apdefap.h"\nint '+fn+'(int x)\n{\n return x*2;\n}'
    act='#include "apdefap.h"\nint '+fn+'(int x);\nint gscAction(void)\n{\n return '+fn+'(10);\n}'
    assert run("edit",f,source=src)["preview"] and digest(h)==base
    r=save(f,src,"NEW")
    assert fn in h.read_text(encoding='latin1')
    print('PASS .fct write, header, ODK read, recompile',flush=True)
    s=save(a,act,"NEW")
    assert {a,f} <= {v["file"] for v in run("list")["files"]}
    print('PASS .pas with explicit function declaration',flush=True)
    for file,code,item in [(a,act,s),(f,src,r)]:
        d=run("edit",file,expectedHash=item["after"],source=code.replace("return ","return + ; // "))["compiler"]
        assert not d["ok"] and d["errors"] and d["diagnostics"][0]["line"]>0,d
        assert run("read",file)["hash"]==item["after"]
        z=save(file,code.replace('return ','return 1 + '),item["after"])
        run("edit",file,reject=True,expectedHash=item["after"],source=code)
        undo(file,z)
        print("PASS edit, compile error, stale hash, rollback",file,flush=True)
    undo(a,s)
    undo(f,r)
    assert digest(h)==base and not (project.parent/"Library"/f).exists() and not (project.parent/"PAS"/a).exists()
    print('PASS original header and file set restored')
