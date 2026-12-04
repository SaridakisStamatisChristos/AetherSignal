"""Headless command line; Qt is imported only by studio."""
import argparse, importlib.util, json, shutil, sys
from pathlib import Path
from . import __version__, Project, Engine
from .core.types import ValidationError, NumericalError, ResourceLimit, CapabilityUnavailable, Cancelled
from .experiments import catalog, iter_sweep, measurements
from .project import canonical
def doctor(profile=None):
    result={"version":__version__,"python":sys.version.split()[0],"backend":"cpu","numpy":importlib.util.find_spec("numpy") is not None,"scipy":importlib.util.find_spec("scipy") is not None,"studio":all(importlib.util.find_spec(x) is not None for x in ("PySide6","pyqtgraph")),"export":importlib.util.find_spec("matplotlib") is not None,"ffmpeg":shutil.which("ffmpeg"),"ffprobe":shutil.which("ffprobe")}
    result["supported_python"]=sys.version_info[:2] in ((3,11),(3,12))
    result["core_ready"]=result["supported_python"] and result["numpy"] and result["scipy"]
    result["movie_ready"]=bool(result["export"] and result["ffmpeg"] and result["ffprobe"])
    result["missing_capabilities"]=[name for name in ("studio","export","ffmpeg","ffprobe") if not result[name]]
    if profile in ("studio","dev"):
        import subprocess,os
        env={**os.environ,"QT_QPA_PLATFORM":"offscreen","MPLBACKEND":"Agg"}
        command="from PySide6.QtWidgets import QApplication,QWidget; from matplotlib.figure import Figure; from matplotlib.backends.backend_agg import FigureCanvasAgg; app=QApplication([]); w=QWidget(); w.resize(64,64); assert not w.grab().isNull(); f=Figure(); FigureCanvasAgg(f).draw()"
        try:
            result["offscreen_ready"]=result["studio"] and result["export"] and subprocess.run([sys.executable,"-c",command],env=env,capture_output=True,timeout=30).returncode==0
        except (OSError,subprocess.TimeoutExpired): result["offscreen_ready"]=False
    result["profile"]=profile
    result["profile_ready"]=bool(result["core_ready"] and (profile not in ("studio","dev") or result.get("offscreen_ready",False)) and (profile!="dev" or importlib.util.find_spec("pytest") is not None))
    return result

def parser():
    p=argparse.ArgumentParser(prog="aethersignal"); s=p.add_subparsers(dest="cmd",required=True)
    q=s.add_parser("doctor"); q.add_argument("--json",action="store_true"); q.add_argument("--profile",choices=["core","studio","dev"])
    q=s.add_parser("migrate"); q.add_argument("project"); q.add_argument("--out",required=True)
    q=s.add_parser("schema"); q.add_argument("kind")
    q=s.add_parser("studio"); q.add_argument("project",nargs="?")
    q=s.add_parser("examples"); z=q.add_subparsers(dest="action",required=True); z.add_parser("list"); o=z.add_parser("open"); o.add_argument("id"); o.add_argument("--out",required=True); o.add_argument("--overwrite",action="store_true")
    for name in ("validate","run","sweep"):
        q=s.add_parser(name); q.add_argument("project"); q.add_argument("--json",action="store_true")
        if name!="validate": q.add_argument("--out",required=True)
        if name=="run": q.add_argument("--seed",type=int)
        if name=="sweep": q.add_argument("--param",required=True); q.add_argument("--values",required=True)
    q=s.add_parser("inspect"); q.add_argument("run"); q.add_argument("--json",action="store_true")
    q=s.add_parser("export"); q.add_argument("run"); q.add_argument("--format",required=True); q.add_argument("--out",required=True); q.add_argument("--overwrite",action="store_true")
    q=s.add_parser("render"); q.add_argument("run"); q.add_argument("--scene",default="chirp"); q.add_argument("--duration",type=float,default=5); q.add_argument("--fps",type=int,default=30); q.add_argument("--size",default="1920x1080"); q.add_argument("--out",required=True); q.add_argument("--overwrite",action="store_true")
    q=s.add_parser("import"); q.add_argument("input"); q.add_argument("--format",choices=["wav","csv","npz","npy"],required=True); q.add_argument("--out",required=True); q.add_argument("--overwrite",action="store_true"); q.add_argument("--fs"); q.add_argument("--unit",default="1"); q.add_argument("--pcm-counts",action="store_true")
    q=s.add_parser("verify"); q.add_argument("--suite",choices=["smoke","science","full"],default="smoke"); q.add_argument("--out",required=True)
    return p
def main(argv=None):
    a=parser().parse_args(argv)
    try:
        if a.cmd=="doctor":
            result=doctor(a.profile)
            if a.profile and not result["profile_ready"]: print(json.dumps(result)); return 4
        elif a.cmd=="migrate":
            p=Project.migrate_file(a.project,a.out); result={"project":a.out,"hash":p.hash}
        elif a.cmd=="schema":
            from .contracts import node_schema
            result=node_schema(a.kind)
        elif a.cmd=="studio":
            from .studio import launch
            return launch(a.project)
        elif a.cmd=="examples":
            c=catalog()
            if a.action=="list": result={k:v.document["title"] for k,v in c.items()}
            else:
                if a.id not in c: raise ValidationError("unknown example")
                c[a.id].save(a.out,a.overwrite); result={"project":a.out}
        elif a.cmd=="import":
            from .export import read_wav,read_csv,load_signal,read_npy
            from .core.types import Clock,rational
            if a.format=="npy":
                rate=rational(a.fs) if a.fs is not None else None
                s=read_npy(a.input,Clock(rate.numerator,rate.denominator) if rate is not None else None,(a.unit,))
            elif a.format=="wav": s=read_wav(a.input,normalized=not a.pcm_counts)
            else: s={"csv":read_csv,"npz":load_signal}[a.format](a.input)
            Project.from_signal(s,Path(a.input).stem).save(a.out,a.overwrite); result={"project":a.out,"samples":s.n}
        elif a.cmd in ("validate","run","sweep"):
            p=Project.load(a.project)
            if a.cmd=="validate":
                diagnostics=Engine().diagnostics(p)
                if diagnostics:
                    print(json.dumps({"valid":False,"diagnostics":diagnostics})); return 5 if any(x["code"]=="RESOURCE_LIMIT" for x in diagnostics) else 2
                result={"valid":True,"hash":p.hash}
            elif a.cmd=="run":
                if a.seed is not None:
                    d=p.document; d["root_seed"]=a.seed; p=p.edited(d)
                run=Engine().run(p); run.export(a.out); result={"run_id":run.run_id,"out":a.out}
            else:
                vals=[json.loads(x) for x in a.values.split(",")]
                out=Path(a.out); out.mkdir(parents=True,exist_ok=False); rows=[]
                from .project import atomic_write
                status="complete"
                try:
                    for i,(v,run,error) in enumerate(iter_sweep(p,a.param,vals)):
                        if run: run.export(out/f"point-{i:04d}")
                        rows.append({"value":v,"run_id":run.run_id if run else None,"error":error,"measurements":measurements(run) if run else None})
                        atomic_write(out/"sweep.json",canonical({"status":"running","rows":rows}),overwrite=True)
                except (KeyboardInterrupt,Cancelled): status="cancelled"
                except BaseException:
                    atomic_write(out/"sweep.json",canonical({"status":"failed","rows":rows}),overwrite=True)
                    raise
                if status=="complete" and any(r["error"] for r in rows): status="partial"
                result={"status":status,"rows":rows}
                atomic_write(out/"sweep.json",canonical(result),overwrite=True)
                if status=="cancelled": print(json.dumps(result)); return 5
        elif a.cmd in ("inspect","export","render"):
            from .export import inspect_run,restore_run,render_movie
            if a.cmd=="inspect": result=inspect_run(a.run)
            else:
                run=restore_run(a.run)
                if a.cmd=="export": run.export(a.out,tuple(a.format.split(",")),overwrite=a.overwrite); result={"out":a.out}
                else: result=render_movie(run,a.out,a.duration,a.fps,tuple(map(int,a.size.split("x"))),a.scene,a.overwrite)
        elif a.cmd=="verify":
            import subprocess
            if importlib.util.find_spec("pytest") is None: raise CapabilityUnavailable("install dev extra for verification")
            args=[sys.executable,"-m","pytest","-q"]
            if a.suite=="smoke": args+=["-k","smoke"]
            elif a.suite=="science": args+=["-k","not studio and not movie"]
            proc=subprocess.run(args,capture_output=True,text=True)
            result={"suite":a.suite,"returncode":proc.returncode,"stdout":proc.stdout,"stderr":proc.stderr}
            from .project import atomic_write
            atomic_write(a.out,canonical(result)); print(json.dumps(result)); return 0 if proc.returncode==0 else 6
        print(json.dumps(result,ensure_ascii=False,allow_nan=False)); return 0
    except KeyboardInterrupt: code=5; message="interrupted"
    except (ResourceLimit,Cancelled) as e: code=5; message=str(e)
    except NumericalError as e: code=3; message=str(e)
    except (OSError,ImportError,CapabilityUnavailable) as e: code=4; message=str(e)
    except (ValidationError,ValueError,KeyError,TypeError) as e: code=2; message=str(e)
    except RuntimeError as e: code=3; message=str(e)
    # Exception variable is cleared at the end of each except suite.
    print(json.dumps({"error":message,"code":code}),file=sys.stderr); return code
