"""Record actual candidate evidence without automatically certifying hard requirements."""
import argparse,hashlib,json,os,subprocess
from pathlib import Path
from xml.etree import ElementTree as ET

def sha(path):
    with path.open("rb") as stream: return hashlib.file_digest(stream,"sha256").hexdigest()

def main():
    p=argparse.ArgumentParser(); p.add_argument("--junit",type=Path,required=True); p.add_argument("--out",type=Path,required=True); a=p.parse_args()
    root=Path(__file__).resolve().parents[1]
    revision=subprocess.check_output(["git","rev-parse","HEAD"],cwd=root,text=True).strip()
    expected=os.environ.get("AETHERSIGNAL_CANDIDATE_SHA")
    if expected and revision!=expected: raise RuntimeError("checkout does not match candidate SHA")
    cases=[]
    for node in ET.parse(a.junit).iter("testcase"):
        status="failed" if node.find("failure") is not None or node.find("error") is not None else "skipped" if node.find("skipped") is not None else "passed"
        cases.append({"name":node.get("name"),"class":node.get("classname"),"status":status,"seconds":float(node.get("time","0"))})
    ledger=json.loads((root/"evidence/campaigns.json").read_text(encoding="utf-8"))
    groups=[]
    for group in ledger["groups"]:
        selectors=group["test_selectors"]; matches=[x for x in cases if x["name"].split("[",1)[0] in selectors]
        absent=sorted(set(selectors)-{x["name"].split("[",1)[0] for x in matches})
        group_state="missing" if absent else "failed" if any(x["status"]=="failed" for x in matches) else "skipped" if any(x["status"]=="skipped" for x in matches) else "passed"
        groups.append({"id":group["id"],"mapped_test_outcome":group_state,"missing_selectors":absent,"tests":matches,"hard_gate_state":"PARTIAL","residual":group["remaining"]})
    paths=subprocess.check_output(["git","ls-files","-z"],cwd=root).decode("utf-8").split("\0")
    manifest={rel:sha(root/rel) for rel in paths if rel and (root/rel).is_file()}
    evidence={}
    for path in sorted(a.out.parent.iterdir()):
        if path.is_file() and path!=a.out: evidence[path.name]={"sha256":sha(path),"size":path.stat().st_size}
    result={"schema":"aethersignal.qualification/1","candidate_sha":revision,"workflow_run":os.environ.get("GITHUB_RUN_ID"),"job":os.environ.get("RUNNER_OS"),"junit_sha256":sha(a.junit),"counts":{k:sum(c["status"]==k for c in cases) for k in ("passed","failed","skipped")},"groups":groups,"source_manifest_sha256":manifest,"artifact_hashes":evidence,"qualification":"Automated evidence mapping only; no release approval or human visual certification."}
    a.out.write_text(json.dumps(result,indent=2),encoding="utf-8")
    if any(x["mapped_test_outcome"]!="passed" for x in groups): raise RuntimeError("required mapped test evidence missing, failed or skipped")
if __name__=="__main__": main()
