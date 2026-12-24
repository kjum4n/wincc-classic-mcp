"""Run only with editors closed, on a dedicated test station. Creates and closes a lab session."""
import json, subprocess, sys
from pathlib import Path

def call(tool, **args):
    r = subprocess.run([sys.executable, "-X", "utf8", str(Path(__file__).with_name("cli.py")),
                        tool, json.dumps(args)], check=True, capture_output=True, encoding="utf8", timeout=170)
    result = json.loads(r.stdout)
    print(tool, result, flush=True)
    return result

def check(ok):
    if not ok:
        raise RuntimeError("Verification failed; inspect wincc_open_projects before retrying")

if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--new", help="Create a fresh project and five internal tags")
    mode.add_argument("--resume", help="Check a previously created, open test project with Local_* tags")
    opts = parser.parse_args()
    names = {f"Local_{t}": t for t in ("bit", "word", "dword", "float", "double")}
    if opts.new:
        check(call("open_projects").get("state") == "no_open_project")
        created = call("new_lab", name=opts.new)
        check(created["verified"] and created["result"]["ok"])
        project = created["project"]
        for name, kind in names.items():
            check(call("create_internal_tag", project=project, name=name, type=kind)["verified"])
    else:
        project = opts.resume
    def read():
        res = call("project_tags", project=project, filter="Local_")
        check(res["ok"] and res["total"] == len(names))
        tags = {item["name"]: item["id"] for item in res["items"]}
        check(tags.keys() == names.keys())
        return tags
    before = read()
    check(call("close_lab", project=project)["verified"])
    check(call("open_lab", project=project)["verified"])
    check(before == read())
    check(call("close_lab", project=project)["verified"])
    print("PASS")
