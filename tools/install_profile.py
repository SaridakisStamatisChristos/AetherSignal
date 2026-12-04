"""Transactional in-place virtualenv installation, with explicit crash recovery."""
import argparse,hashlib,json,os,shutil,subprocess,sys,re
from pathlib import Path

PROFILES={"core":".","studio":".[studio,export]","dev":".[studio,export,dev]"}

def validate_wheelhouse(path,profile):
    m=json.loads((path/"manifest.json").read_text(encoding="utf-8"))
    if m.get("schema")!="aethersignal.wheelhouse/1" or m.get("profile")!=profile:
        raise ValueError("wheelhouse profile/schema mismatch")
    wheels=m.get("wheels")
    if not isinstance(wheels,dict) or not wheels: raise ValueError("empty wheelhouse")
    rows=[]
    for name,record in wheels.items():
        if Path(name).name!=name or not name.endswith(".whl") or "/" in name or "\\" in name or ":" in name: raise ValueError("invalid wheel name")
        f=path/name
        if not f.is_file() or f.is_symlink() or f.stat().st_size!=record["size"]: raise ValueError("wheel missing/size mismatch: "+name)
        with f.open("rb") as stream: h=hashlib.file_digest(stream,"sha256").hexdigest()
        if h!=record["sha256"]: raise ValueError("wheel hash mismatch: "+name)
        if not re.fullmatch(r"[A-Za-z0-9_.-]+",record["name"]) or not re.fullmatch(r"[A-Za-z0-9_.+!-]+",record["version"]): raise ValueError("invalid requirement metadata")
        rows.append(f'{record["name"]}=={record["version"]} --hash=sha256:{h}')
    lock=(path/"requirements.lock").read_text(encoding="utf-8").splitlines()
    if sorted(rows)!=sorted(lock) or len({s.split("==")[0] for s in rows})!=len(rows): raise ValueError("wheelhouse lock mismatch")
    return path/"requirements.lock"

def install(root,profile,wheelhouse=None,runner=subprocess.run):
    root=Path(root).resolve()
    if sys.version_info[:2] not in ((3,11),(3,12)): raise RuntimeError("Python 3.11 or 3.12 required")
    if profile not in PROFILES: raise ValueError("unsupported profile")
    target=root/".venv"; backup=root/".venv.previous"; lock=root/".aethersignal-install.lock"
    if Path(sys.prefix).resolve()==target.resolve(): raise RuntimeError("deactivate the target virtual environment before installing")
    if backup.exists() or backup.is_symlink(): raise RuntimeError("previous installation backup exists; use recovery guide")
    if target.is_symlink() or target.exists() and (not target.is_dir() or not (target/"pyvenv.cfg").is_file()): raise RuntimeError("refusing to replace non-virtualenv .venv")
    lockfile=None
    if wheelhouse is not None:
        wheelhouse=Path(wheelhouse).resolve(); lockfile=validate_wheelhouse(wheelhouse,profile)
    fd=os.open(lock,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o600)
    os.close(fd)
    moved=False; created=False; safe=True
    try:
        if target.exists(): target.rename(backup); moved=True
        created=True
        runner([sys.executable,"-m","venv",str(target)],cwd=root,check=True)
        py=target/("Scripts/python.exe" if os.name=="nt" else "bin/python")
        args=[str(py),"-m","pip","install"]
        if lockfile: args+=["--no-index","--find-links",str(wheelhouse),"--require-hashes","-r",str(lockfile)]
        else: args+=[PROFILES[profile]]
        runner(args,cwd=root,check=True)
        runner([str(py),"-m","pip","check"],cwd=root,check=True)
        runner([str(py),"-m","aethersignal","doctor","--json","--profile",profile],cwd=root,check=True)
    except BaseException:
        try:
            if created and target.exists(): shutil.rmtree(target)
            if moved: backup.rename(target)
        except BaseException:
            safe=False
            raise RuntimeError("installation rollback failed; preserve .venv.previous and lock for manual recovery")
        raise
    else:
        if moved:
            try: shutil.rmtree(backup)
            except OSError:
                safe=False
                raise RuntimeError("installation succeeded but old backup cleanup failed; inspect before recovery")
    finally:
        if safe: lock.unlink(missing_ok=True)

def main():
    p=argparse.ArgumentParser(); p.add_argument("--profile",choices=PROFILES,default="studio"); p.add_argument("--wheelhouse",type=Path); a=p.parse_args()
    try: install(Path(__file__).resolve().parents[1],a.profile,a.wheelhouse)
    except (OSError,ValueError,RuntimeError,subprocess.CalledProcessError,KeyboardInterrupt) as e:
        print("Installation failed: "+str(e),file=sys.stderr); return 1
    return 0
if __name__=="__main__": raise SystemExit(main())
