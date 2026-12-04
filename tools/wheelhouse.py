"""Prepare platform-native wheels, lock actual hashes, and inventory dependencies."""
import argparse, hashlib, json, os, platform, subprocess, sys
from pathlib import Path
from packaging.utils import parse_wheel_filename

def sha(path):
    h=hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda:f.read(1024*1024),b""): h.update(chunk)
    return h.hexdigest()
def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--out",required=True,type=Path)
    parser.add_argument("--profile",choices=["core","studio","dev"],default="studio")
    a=parser.parse_args(); out=a.out.resolve(); out.mkdir(parents=True,exist_ok=False)
    target={"core":".","studio":".[studio,export]","dev":".[studio,export,dev]"}[a.profile]
    subprocess.run([sys.executable,"-m","pip","wheel","--only-binary=:all:","--wheel-dir",str(out),target],check=True)
    records={}; locks=[]
    for f in sorted(out.glob("*.whl")):
        name,version,_,_=parse_wheel_filename(f.name); checksum=sha(f)
        records[f.name]={"name":str(name),"version":str(version),"sha256":checksum,"size":f.stat().st_size}
        locks.append(f"{name}=={version} --hash=sha256:{checksum}")
    if not any(x.startswith("aethersignal==") for x in locks): raise RuntimeError("application wheel missing")
    if len({x.split("==")[0] for x in locks})!=len(locks): raise RuntimeError("ambiguous dependency versions")
    (out/"requirements.lock").write_text("\n".join(sorted(locks))+"\n",encoding="utf-8")
    (out/"manifest.json").write_text(json.dumps({"schema":"aethersignal.wheelhouse/1","profile":a.profile,"platform":platform.platform(),"python":sys.version,"wheels":records},indent=2),encoding="utf-8")
if __name__=="__main__": main()
