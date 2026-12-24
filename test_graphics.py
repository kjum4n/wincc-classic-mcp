"""Integration test. Requires an open clone of DemoProject. No Runtime or UI automation."""
import hashlib,json,subprocess,sys,uuid,os
from pathlib import Path

def check(cond,detail):
    if not cond:raise AssertionError(detail)

def call(mode,error=False,**kwargs):
    payload=dict(project=str(project),screen=screen,**kwargs)
    p=subprocess.run([sys.executable,'-X','utf8',str(cli),'graphics_'+mode,json.dumps(payload)],
                     capture_output=True,encoding="utf8",timeout=150)
    if error:
        check(p.returncode!=0 and 'isError' in p.stderr,p.stderr or p.stdout)
        return
    check(not p.returncode,p.stderr)
    return json.loads(p.stdout)

def digest(f):return hashlib.sha256(f.read_bytes()).hexdigest().upper()

def save(ops):
    prev=digest(file)
    result=call("edit",operations=ops,expectedHash=prev)
    check(result["verified"] and result["after"]==digest(file) and result["before"]==prev,result)
    return result

def restore(saved):
    response=call("restore",backupId=saved["backupId"],after=saved["after"])
    check(response["verified"] and digest(file)==saved["before"],response)

if __name__=='__main__':
    cli=Path(os.environ.get("GRAPHICS_TEST_CLI",str(Path(__file__).with_name("cli.py"))))
    project=Path(sys.argv[1]).resolve()
    screen="Lab"+uuid.uuid4().hex[:12]+".pdl"
    file=project.parent/'GraCS'/screen
    original=file.with_name('4-AI.Pdl')
    before=digest(original)
    ops=[dict(op="set",name="I/O 字段6",values={"Left":256}),
         dict(op="unbind",name="I/O 字段6",property="OutputValue"),
         dict(op="bind",name="I/O 字段6",property="OutputValue",tag="AI48",cycle=4)]
    check(call("edit",operations=ops,source=original.name)["preview"] and not file.exists(),"preview wrote destination")
    duplicate=call("edit",operations=ops,source=original.name,expectedHash=before)
    check(duplicate['verified'] and digest(original)==before,"source changed")
    info=call("read",name="I/O 字段6")["result"]
    check(info["object"]["Left"]==256 and info["properties"]["OutputValue"]["dynamic"]["tag"]=="AI48",info)
    print("PASS clone, preview, I/O field rebind and read",screen,flush=True)
    old=digest(file)
    call("edit",True,operations=ops,expectedHash="stale")
    call("edit",True,operations=[ops[0],dict(op="delete",name="missing")],expectedHash=old)
    check(digest(file)==old,"partial write")
    print("PASS stale hash and rejected partial write",flush=True)
    ops=[dict(op='add',name='Box',type='HMIRectangle',values={'Left':10,'Top':15,'BackColor':255}),
         dict(op='duplicate',name='Box',to='Box2',values={'Top':110}),
         dict(op='move',names=['Box','Box2'],dx=5,dy=10),
         dict(op='arrange',names=['Box','Box2'],command='AlignLeft'),
         dict(op='group',name='Pair',names=['Box','Box2'])]
    a=save(ops)
    check(set(call("read",name="Pair")["result"]["object"]["members"])=={"Box","Box2"},"group")
    b=save([dict(op="ungroup",name="Pair"),dict(op="rename",name="Box2",to="Other"),dict(op="delete",name="Box")])
    check(call("read",name="Other")["result"]["object"]["Left"]==15,"move")
    restore(b)
    restore(a)
    check(digest(file)==old,"rollback")
    print("PASS group, ungroup, move, arrange, rename, delete, nested undo",flush=True)
    pts=[[30,10],[70,10],[70,65],[110,65]]
    c=save([dict(op="add",name="Line",type="HMIPolyLine"),dict(op="points",name="Line",points=pts),
            dict(op="expression",name="Line",property="Visible",code="'AI48' > 1"),
            dict(op="script",name="Line",event="OnClick",language="vbs",code="' Offline check")])
    data=call("read",name="Line")["result"]
    check(data["object"]["points"]==pts and data["events"]["OnClick"][0]["language"]=="vbs","events")
    e=save([dict(op="unlink",name="Line",event="OnClick"),
            dict(op="link",name="Line",event="OnClick",source=dict(type=0,object="1"),destination=dict(type=1,object="静态文本1",property="Visible"))])
    check(call("read",name="Line")["result"]["events"]["OnClick"][0]["destination"]["property"]=="Visible","link")
    restore(e)
    restore(c)
    check(digest(file)==old and digest(original)==before,"final hashes")
    print("PASS points, expression, VBScript, direct connection, source hashes",flush=True)
