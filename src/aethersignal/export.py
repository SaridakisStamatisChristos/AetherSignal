"""Hash-checked run bundles, exact signal metadata and publication exports."""
import csv, hashlib, io, json, os, shutil, subprocess, tempfile, re
from pathlib import Path
from math import ceil
import numpy as np
from scipy.io import wavfile
from .core.types import Signal, Clock, rational, ValidationError, CapabilityUnavailable, ResourceLimit, Cancelled, admit, MAX_BYTES, freeze, readonly
from .core.spectrum import Spectrum
from .core.timefreq import TimeFrequency
from .core.filters import FilterSpec
from .project import canonical, atomic_write, strict_json, bounded_npy, digest

def sha(path):
    h=hashlib.sha256()
    with Path(path).open("rb") as f:
        for b in iter(lambda:f.read(2**20),b""): h.update(b)
    return h.hexdigest()
def signal_meta(s):
    return {"clock":s.clock.as_dict(),"units":list(s.units),"channels":list(s.channels),"dtype":s.data.dtype.str,"shape":list(s.data.shape),"metadata":s.metadata}
def _clock(meta):
    c=meta["clock"]; return Clock(c["num"],c["den"],rational(c["t0"]))
def save_signal(s,path,overwrite=False):
    buf=io.BytesIO()
    np.savez(buf,data=s.data,metadata=np.frombuffer(canonical(signal_meta(s)),dtype=np.uint8))
    atomic_write(path,buf.getvalue(),overwrite)

def load_signal(path):
    import zipfile
    from numpy.lib import format as fmt
    with zipfile.ZipFile(path) as z:
        infos=z.infolist()
        if len(infos)!=2 or {x.filename for x in infos}!={"data.npy","metadata.npy"} or sum(x.file_size for x in infos)>MAX_BYTES:
            raise ValidationError("invalid signal archive")
        with z.open("data.npy") as f:
            ver=fmt.read_magic(f)
            if ver==(1,0): shape,fortran,dtype=fmt.read_array_header_1_0(f)
            elif ver==(2,0): shape,fortran,dtype=fmt.read_array_header_2_0(f)
            else: raise ValidationError("unsupported NPY header")
            if len(shape)!=2 or dtype.kind not in "iufc" or dtype.itemsize>16: raise ValidationError("invalid signal dtype/shape")
            admit(*shape,arrays=2)
            if int(np.prod(shape))*dtype.itemsize>infos[[x.filename for x in infos].index("data.npy")].file_size: raise ValidationError("truncated array")
        with z.open("metadata.npy") as f:
            if z.getinfo("metadata.npy").file_size>2**20: raise ResourceLimit("metadata size")
            meta_arr=bounded_npy(f.read(),2**20)
            if meta_arr.dtype!=np.uint8 or meta_arr.ndim!=1: raise ValidationError("invalid metadata")
            meta=strict_json(meta_arr.tobytes())
        with z.open("data.npy") as f: a=bounded_npy(f.read())
    if list(a.shape)!=meta["shape"] or a.dtype.str!=meta["dtype"]: raise ValidationError("metadata mismatch")
    return Signal(a,_clock(meta),tuple(meta["units"]),tuple(meta["channels"]),meta.get("metadata",{}))

def _publish_pair(path,data,side,metadata,overwrite=False):
    """Stage both files; rollback on publication errors. Hash rejects crash-torn pairs."""
    path,side=Path(path),Path(side)
    if path.parent!=side.parent: raise ValidationError("sidecar must share directory")
    path.parent.mkdir(parents=True,exist_ok=True)
    if not overwrite and (path.exists() or side.exists()): raise FileExistsError(path)
    if any(p.is_symlink() or p.exists() and not p.is_file() for p in (path,side)): raise ValidationError("unsafe pair destination")
    stage=Path(tempfile.mkdtemp(prefix=".asig-pair-",dir=path.parent)); published=[]; backups=[]; retain=False
    try:
        for i,(target,raw) in enumerate(((path,data),(side,metadata))):
            atomic_write(stage/str(i),raw)
            if target.exists():
                if not overwrite: raise FileExistsError(target)
                backup=stage/("old"+str(i)); os.link(target,backup); backups.append((target,backup))
        for i,target in enumerate((path,side)):
            if overwrite: os.replace(stage/str(i),target)
            else: os.link(stage/str(i),target)
            published.append(target)
    except BaseException:
        try:
            for target in reversed(published):
                backup=next((b for t,b in backups if t==target),None)
                if backup is not None: os.replace(backup,target)
                else: target.unlink(missing_ok=True)
        except BaseException as exc:
            retain=True
            raise OSError("pair rollback failed; recover staged files at "+str(stage)) from exc
        raise
    finally:
        if not retain: shutil.rmtree(stage)

def write_csv(s,path,overwrite=False):
    buf=io.StringIO(newline=""); w=csv.writer(buf)
    cx=np.iscomplexobj(s.data)
    w.writerow(["time_s"]+[v for ch in s.channels for v in ([ch+".real",ch+".imag"] if cx else [ch])])
    for t,values in zip(s.time,s.data.T):
        w.writerow([repr(float(t))]+[repr(float(v)) for x in values for v in ([x.real,x.imag] if cx else [x])])
    path=Path(path); side=path.with_suffix(path.suffix+".json")
    if not overwrite and (path.exists() or side.exists()): raise FileExistsError(path)
    data=buf.getvalue().encode()
    _publish_pair(path,data,side,canonical({**signal_meta(s),"complex":cx,"sha256":hashlib.sha256(data).hexdigest()}),overwrite)

def read_csv(path):
    path=Path(path)
    if path.stat().st_size>64*2**20: raise ResourceLimit("CSV limit")
    m=strict_json(path.with_suffix(path.suffix+".json").read_bytes()); shape=m["shape"]; admit(*shape,arrays=3)
    if "sha256" in m and sha(path)!=m["sha256"]: raise ValidationError("CSV checksum mismatch")
    with path.open(newline="",encoding="utf-8") as f:
        rd=csv.reader(f); header=next(rd); cx=m["complex"]
        expected=["time_s"]+[v for ch in m["channels"] for v in ([ch+".real",ch+".imag"] if cx else [ch])]
        if header!=expected: raise ValidationError("CSV header mismatch")
        rows=[]
        for row in rd:
            if len(rows)>=shape[1] or len(row)!=len(header): raise ValidationError("CSV shape mismatch")
            rows.append([float(x) for x in row])
    a=np.asarray(rows)
    if a.shape!=(shape[1],len(header)) or not np.all(np.isfinite(a)): raise ValidationError("invalid CSV data")
    c=_clock(m); times=float(c.t0)+np.arange(shape[1])/float(c.rate)
    if not np.allclose(a[:,0],times,rtol=0,atol=1e-10/float(c.rate)): raise ValidationError("nonuniform CSV timestamps")
    v=a[:,1:]; v=v[:,::2]+1j*v[:,1::2] if cx else v
    return Signal(v.T,c,tuple(m["units"]),tuple(m["channels"]),m.get("metadata",{}))

def wav_format(path):
    """Read RIFF/RIFX fmt chunk without trusting or loading data chunks."""
    import struct
    with Path(path).open("rb") as f:
        header=f.read(12)
        if len(header)!=12 or header[:4] not in (b"RIFF",b"RIFX",b"RF64") or header[8:]!=b"WAVE": raise ValidationError("invalid WAV header")
        endian=">" if header[:4]==b"RIFX" else "<"
        for _ in range(4096):
            h=f.read(8)
            if len(h)!=8: break
            kind,size=struct.unpack(endian+"4sI",h)
            if kind==b"fmt ":
                if not 16<=size<=65536: raise ValidationError("invalid WAV format chunk")
                data=f.read(size)
                if len(data)!=size: raise ValidationError("truncated WAV format")
                tag,ch,rate,byte_rate,align,bits=struct.unpack(endian+"HHIIHH",data[:16])
                valid=struct.unpack(endian+"H",data[18:20])[0] if tag==65534 and size>=40 else bits
                if not 0<valid<=bits<=64 or not 1<=ch<=16 or rate<=0: raise ValidationError("invalid WAV format values")
                return {"format_tag":tag,"declared_bits":bits,"valid_bits":valid,"channels":ch,"sample_rate_hz":rate,"block_align":align}
            if kind==b"data": break
            f.seek(size+(size%2),1)
    raise ValidationError("missing WAV format chunk")

def read_wav(path,normalized=True):
    if Path(path).stat().st_size>256*2**20: raise ResourceLimit("WAV size")
    fmt=wav_format(path)
    fs,a=wavfile.read(path); a=np.asarray(a)
    source_dtype=a.dtype.str; container_bits=a.dtype.itemsize*8
    if a.ndim==1: a=a[:,None]
    if a.ndim!=2: raise ValidationError("invalid WAV rank")
    admit(a.shape[1],a.shape[0],arrays=3)
    if normalized and a.dtype.kind=="u": a=(a.astype(float)-2**(8*a.dtype.itemsize-1))/2**(8*a.dtype.itemsize-1)
    elif normalized and a.dtype.kind=="i": a=a.astype(float)/2**(8*a.dtype.itemsize-1)
    return Signal(a.T,Clock(int(fs)),("1" if normalized or a.dtype.kind=="f" else "count",),metadata={"wav":{**fmt,"source_dtype":source_dtype,"container_bits":container_bits,"mode":"normalized" if normalized else "count","source_sha256":sha(path)}})

def write_wav(s,path,mode="float32",clip=False,overwrite=False):
    if np.iscomplexobj(s.data) or s.clock.den!=1 or s.clock.num>2**31-1 or any(u!="1" for u in s.units):
        raise ValidationError("WAV requires real normalized dimensionless data and integer clock")
    peak=float(np.max(abs(s.data))); clipped=int(np.count_nonzero((s.data>1)|(s.data< -1)))
    if clipped and not clip: raise ValidationError("WAV exceeds full scale")
    a=np.clip(s.data,-1,1) if clip else s.data
    if mode=="int16": a=np.clip(np.rint(a*32768),-32768,32767).astype(np.int16)
    elif mode=="float32": a=a.astype(np.float32)
    else: raise ValidationError("unsupported WAV format")
    buf=io.BytesIO(); wavfile.write(buf,s.clock.num,a.T); atomic_write(path,buf.getvalue(),overwrite)
    return {"peak":peak,"clipped":clipped,"mode":mode}

def arrays_for(value):
    if isinstance(value,Signal): return {"data":value.data,"time_s":value.time}, {"kind":"signal",**signal_meta(value)}
    if isinstance(value,Spectrum):
        a={"frequency_hz":value.frequency_hz,"values":value.values}
        if value.complex_coefficients is not None: a["coefficients"]=value.complex_coefficients
        return a,{"kind":"spectrum","scale":value.scale,"units":list(value.units),**value.metadata}
    if isinstance(value,TimeFrequency):
        return {"time_s":value.time_s,"frequency_hz":value.frequency_hz,"coefficients":value.coefficients,"power":value.power,"valid_frames":value.valid_mask,"original_data":value.original.data},{"kind":"time_frequency",**value.frame_metadata,"signal":signal_meta(value.original)}
    if isinstance(value,FilterSpec): return {"coefficients":value.coefficients,"poles":value.poles},{"kind":"filter","fs":str(value.fs),"realization":value.kind,"label":value.label,"delay_samples":value.delay_samples}
    if isinstance(value,tuple):
        a={"lags":np.asarray(value[0]),"values":np.asarray(value[1])}
        if np.ma.isMaskedArray(value[1]): a["values_valid"]=~np.ma.getmaskarray(value[1])
        return a,{"kind":"correlation"}
    if isinstance(value,np.ndarray): return {"values":value},{"kind":"array"}
    if isinstance(value,dict):
        a={}; m={"kind":"metrics"}
        for k,v in value.items():
            if isinstance(v,np.ndarray):
                a[k]=np.asarray(v)
                if np.ma.isMaskedArray(v): a[k+"_valid"]=~np.ma.getmaskarray(v)
            elif isinstance(v,(str,float,int,bool,list,tuple,dict)) or v is None: m[k]=v
        return a,m
    raise ValidationError("unsupported output type")

def _figure(run):
    from matplotlib.figure import Figure
    from matplotlib.backends.backend_agg import FigureCanvasAgg
    selected=[(k,v) for k,v in run.outputs.items() if isinstance(v,(Signal,Spectrum,TimeFrequency)) or isinstance(v,dict) and ("received" in v or "response" in v)]
    if not selected: raise ValidationError("no plottable output")
    fig=Figure(figsize=(16,9),dpi=120,layout="constrained"); FigureCanvasAgg(fig)
    for i,(k,v) in enumerate(selected):
        ax=fig.add_subplot(len(selected),1,i+1); ax.set_title(k,loc="left"); ax.grid(alpha=.2)
        if isinstance(v,Signal):
            for j,ch in enumerate(v.channels):
                ax.plot(v.time,v.data[j].real,label=ch)
                if np.iscomplexobj(v.data): ax.plot(v.time,v.data[j].imag,label=ch+" Q",ls="--")
            ax.set(xlabel="Time (s)",ylabel=", ".join(v.units)); ax.legend(loc="upper right")
        elif isinstance(v,Spectrum):
            for a in v.values: ax.plot(v.frequency_hz,a)
            ax.set(xlabel="Frequency (Hz)",ylabel=", ".join(v.units))
        elif isinstance(v,TimeFrequency):
            p=v.power[0]; im=ax.pcolormesh(v.time_s,v.frequency_hz,10*np.log10(np.maximum(p,1e-16)),shading="nearest",cmap="viridis",vmin=-100,vmax=0)
            ax.set(xlabel="Time (s)",ylabel="Frequency (Hz)"); fig.colorbar(im,ax=ax,label="PSD (dB re 1 unit²/Hz; floor −160)")
            from .core.timefreq import ridge
            r=ridge(v); ax.plot(r["time_s"],r["frequency_hz"],color="#ffcc66",lw=1,label="Interior ridge")
        elif "received" in v:
            a=v["received"]; ax.scatter(a.real,a.imag,s=5,alpha=.4); ax.set(xlabel="I",ylabel="Q",aspect="equal")
        else:
            ax.plot(v["frequency_hz"],20*np.log10(np.maximum(abs(v["response"]),1e-8)))
            ax.set(xlabel="Frequency (Hz)",ylabel="Magnitude (dB)")
    fig.suptitle("AetherSignal | "+run.manifest["project"]["title"],fontweight="bold")
    return fig

def export_run(run,path,formats=("npz","csv"),overwrite=False,cancel=None):
    path=Path(path); path.parent.mkdir(parents=True,exist_ok=True)
    if path.exists() and not overwrite: raise FileExistsError(path)
    if path.is_symlink() or path.exists() and not path.is_dir(): raise ValidationError("unsafe export destination")
    if path.exists():
        previous=inspect_run(path)
        if {f.name for f in path.iterdir()}!=set(previous["files"])|{"run.json"}: raise ValidationError("run destination contains unrelated files")
    allowed={"npz","csv","svg","png","npy","wav"}
    if set(formats)-allowed: raise ValidationError("unknown export format")
    temp=Path(tempfile.mkdtemp(prefix=".asig-run-",dir=path.parent))
    try:
        index={}
        for name,value in run.outputs.items():
            if cancel and cancel(): raise Cancelled("export cancelled")
            stem=name.replace(".","_"); arrays,meta=arrays_for(value); entry={"metadata":meta,"artifacts":{}}
            snapshot=temp/(stem+".snapshot.npz"); np.savez(snapshot,**arrays)
            entry["snapshot"]=snapshot.name
            if "npz" in formats:
                f=temp/(stem+".npz")
                if isinstance(value,Signal): save_signal(value,f)
                else: np.savez(f,**arrays)
                entry["artifacts"]["npz"]=f.name
            if "npy" in formats and isinstance(value,Signal):
                f=temp/(stem+".npy"); write_npy(value,f); entry["artifacts"]["npy"]=f.name
            elif "npy" in formats:
                for k,v in arrays.items():
                    f=temp/(stem+"_"+k+".npy"); np.save(f,v,allow_pickle=False); entry["artifacts"]["npy_"+k]=f.name
            if "csv" in formats and isinstance(value,Signal):
                f=temp/(stem+".csv"); write_csv(value,f); entry["artifacts"]["csv"]=f.name
            if "wav" in formats and isinstance(value,Signal):
                f=temp/(stem+".wav"); write_wav(value,f); entry["artifacts"]["wav"]=f.name
            index[name]=entry
        if set(formats)&{"svg","png"}:
            import matplotlib as mpl
            with mpl.rc_context({"svg.hashsalt":run.run_id,"svg.fonttype":"none"}):
                fig=_figure(run)
                for fmt in sorted(set(formats)&{"svg","png"}):
                    if cancel and cancel(): raise Cancelled("export cancelled")
                    fig.savefig(temp/("figure."+fmt),format=fmt,metadata={"Date":None} if fmt=="svg" else {"Software":"AetherSignal"})
        if run.project is not None: run.project.save(temp/"project.asig")
        from .experiments import measurements
        (temp/"measurements.json").write_bytes(canonical(measurements(run)))
        manifest={**run.manifest,"outputs":index,"files":{f.name:sha(f) for f in sorted(temp.iterdir())}}
        (temp/"run.json").write_bytes(canonical(manifest))
        if cancel and cancel(): raise Cancelled("export cancelled")
        if overwrite and path.exists():
            backup=Path(tempfile.mkdtemp(prefix=".asig-backup-",dir=path.parent)); backup.rmdir()
            os.rename(path,backup)
            try: os.rename(temp,path)
            except BaseException: os.rename(backup,path); raise
            else: shutil.rmtree(backup)
        else: os.rename(temp,path)
    finally:
        if temp.exists(): shutil.rmtree(temp)
    return path

def _safe_filename(name):
    return isinstance(name,str) and bool(re.fullmatch(r"[A-Za-z0-9_.-]{1,200}",name)) and name not in (".","..") and not name.endswith(".") and name.split(".")[0].upper() not in {"CON","PRN","AUX","NUL",*(f"COM{i}" for i in range(1,10)),*(f"LPT{i}" for i in range(1,10))}

def inspect_run(path):
    path=Path(path); manifest=path/"run.json"
    if path.is_symlink(): raise ValidationError("unsafe run directory")
    if manifest.is_symlink() or manifest.stat().st_size>64*2**20: raise ValidationError("unsafe run manifest")
    m=strict_json(manifest.read_bytes())
    if m.get("schema")!="aethersignal.run/1.0": raise ValidationError("unknown run schema")
    identity={k:v for k,v in m.items() if k not in ("run_id","outputs","files")}
    if digest(identity)!=m.get("run_id"): raise ValidationError("run identity mismatch")
    if not isinstance(m.get("files"),dict) or not isinstance(m.get("outputs"),dict) or not isinstance(m.get("project"),dict): raise ValidationError("invalid run index")
    expected=set(m["project"]["outputs"])
    if set(m["outputs"])!=expected or "project.asig" not in m["files"]: raise ValidationError("run output index mismatch")
    if len({f.casefold() for f in m["files"]})!=len(m["files"]): raise ValidationError("case-colliding artifact index")
    used=set()
    for name,e in m["outputs"].items():
        if not isinstance(e,dict) or not isinstance(e.get("artifacts"),dict) or not isinstance(e.get("metadata"),dict): raise ValidationError("invalid output index")
        snapshot=e.get("snapshot")
        if not isinstance(snapshot,str) or snapshot in used or snapshot not in m["files"]: raise ValidationError("missing or duplicate snapshot index")
        used.add(snapshot)
        if any(not isinstance(f,str) or f not in m["files"] for f in e["artifacts"].values()): raise ValidationError("unindexed output artifact")
    for f,h in m["files"].items():
        if not _safe_filename(f) or not isinstance(h,str) or not re.fullmatch("[0-9a-f]{64}",h) or (path/f).is_symlink() or not (path/f).is_file() or sha(path/f)!=h:
            raise ValidationError("artifact hash/path mismatch: "+f)
    return m

def _safe_npz(path):
    import zipfile
    with zipfile.ZipFile(path) as z:
        infos=z.infolist(); names=[i.filename for i in infos]
        if len(infos)>64 or len({n.casefold() for n in names})!=len(names) or sum(i.file_size for i in infos)>MAX_BYTES:
            raise ResourceLimit("snapshot array budget")
        arrays={}
        for i in infos:
            if not i.filename.endswith(".npy") or not _safe_filename(i.filename) or i.file_size>MAX_BYTES:
                raise ValidationError("invalid snapshot member")
            with z.open(i) as f: arrays[i.filename[:-4]]=bounded_npy(f.read(MAX_BYTES+1))
        return arrays

def _restore_value(a,m):
    kind=m["kind"]
    if kind=="signal":
        s=Signal(a["data"],_clock(m),tuple(m["units"]),tuple(m["channels"]),m.get("metadata",{}))
        if list(s.data.shape)!=m["shape"] or s.data.dtype.str!=m["dtype"] or a["data"].dtype.str!=m["dtype"] or not np.array_equal(a["time_s"],s.time): raise ValidationError("signal snapshot axis/shape/dtype mismatch")
        return s
    if kind=="spectrum":
        meta={k:v for k,v in m.items() if k not in ("kind","scale","units")}
        hz,v=a["frequency_hz"],a["values"]
        if hz.ndim!=1 or v.ndim!=2 or v.shape!=(len(m["units"]),len(hz)) or np.iscomplexobj(v) or np.any(v<0) or not np.all(np.isfinite(hz)) or not np.all(np.isfinite(v)): raise ValidationError("invalid spectrum axes or values")
        if "coefficients" in a and (a["coefficients"].shape!=v.shape or not np.all(np.isfinite(a["coefficients"]))): raise ValidationError("invalid spectrum coefficients")
        return Spectrum(readonly(hz),readonly(v),readonly(a["coefficients"]) if "coefficients" in a else None,m["scale"],meta,tuple(m["units"]))
    if kind=="time_frequency":
        sm=m["signal"]; s=Signal(a["original_data"],_clock(sm),tuple(sm["units"]),tuple(sm["channels"]),sm.get("metadata",{}))
        meta={k:v for k,v in m.items() if k not in ("kind","signal")}
        time,hz,X,P=a["time_s"],a["frequency_hz"],a["coefficients"],a["power"]
        if time.ndim!=1 or hz.ndim!=1 or X.shape!=(s.data.shape[0],len(hz),len(time)) or P.shape!=X.shape or np.iscomplexobj(P) or np.any(P<0) or any(not np.all(np.isfinite(v)) for v in (time,hz,X,P)): raise ValidationError("invalid time-frequency axes or values")
        result=TimeFrequency(readonly(time),readonly(hz),readonly(X),readonly(P),meta,s)
        if not np.array_equal(a["valid_frames"],result.valid_mask): raise ValidationError("invalid STFT frame mask")
        return result
    if kind=="filter": return FilterSpec(rational(m["fs"]),a["coefficients"],m["realization"],m["label"])
    if kind=="correlation":
        v=a["values"]
        if "values_valid" in a: v=np.ma.array(v,mask=~a["values_valid"])
        return freeze((a["lags"],v))
    if kind=="array": return readonly(a["values"])
    if kind=="metrics":
        data={k:v for k,v in m.items() if k!="kind"}
        for k,v in a.items():
            if k.endswith("_valid") and k[:-6] in a: continue
            data[k]=np.ma.array(v,mask=~a[k+"_valid"]) if k+"_valid" in a else v
        return freeze(data)
    raise ValidationError("unsupported snapshot kind")

def restore_run(path):
    """Load authoritative numerical snapshots; never silently rerun computation."""
    from .engine import RunResult, _hash
    from .project import Project
    from types import MappingProxyType
    path=Path(path); m=inspect_run(path); outputs={}
    for name,e in m["outputs"].items():
        f=e["snapshot"]
        if f not in m["files"]: raise ValidationError("unindexed snapshot")
        v=_restore_value(_safe_npz(path/f),e["metadata"])
        if _hash(v)!=m["node_hashes"][name.removesuffix(".out")]: raise ValidationError("snapshot result hash mismatch: "+name)
        outputs[name]=v
    p=Project.load(path/"project.asig")
    if set(outputs)!=set(p.document["outputs"]): raise ValidationError("snapshot outputs differ from project")
    if p.hash!=m["project_hash"]:
        # Pre-normalization v1 bundles retain the original manifest hash.
        from .project import digest, normalize_document
        if digest(m["project"])!=m["project_hash"] or digest(normalize_document(m["project"]))!=p.hash:
            raise ValidationError("snapshot project mismatch")
    manifest={k:v for k,v in m.items() if k not in ("outputs","files")}
    return RunResult(m["run_id"],MappingProxyType(outputs),freeze(manifest),p)

def render_movie(run,path,duration=5.,fps=30,size=(1920,1080),scene="chirp",overwrite=False,cancel=None,progress=None):
    ffmpeg=shutil.which("ffmpeg"); ffprobe=shutil.which("ffprobe")
    if not ffmpeg or not ffprobe: raise CapabilityUnavailable("local FFmpeg and ffprobe required")
    from .presentation import SceneSpec
    from types import MappingProxyType
    from dataclasses import replace
    timeline=SceneSpec.from_run(run,scene,duration,fps,size)
    w,h=size
    if cancel and cancel(): raise Cancelled("movie cancelled")
    path=Path(path); path.parent.mkdir(parents=True,exist_ok=True)
    if path.exists() and not overwrite: raise FileExistsError(path)
    if scene=="waveform": chosen={k:v for k,v in run.outputs.items() if isinstance(v,Signal)}
    elif scene=="filter": chosen={k:v for k,v in run.outputs.items() if isinstance(v,Signal) or isinstance(v,dict) and "response" in v}
    else: chosen={k:v for k,v in run.outputs.items() if isinstance(v,(Signal,TimeFrequency))}
    fig=_figure(replace(run,outputs=MappingProxyType(chosen))); fig.set_size_inches(w/120,h/120); fig.set_dpi(120)
    axes=[ax for ax in fig.axes if ax.get_xlabel()=="Time (s)"]
    if not axes: raise ValidationError("movie needs a time-domain panel")
    times=[(float(v.time[0]),float(v.time[-1])) for v in run.outputs.values() if isinstance(v,Signal)]
    if not times: raise ValidationError("movie needs sampled signal")
    a=float(timeline.start); cursors=[ax.axvline(a,color="#f97316",lw=2) for ax in axes]
    count=timeline.frame_count
    annotation=fig.text(.01,.008,"",fontsize=9,color="#334155")
    markers=[ax.plot([],[],marker="o",color="#f97316",linestyle="none",markersize=5)[0] for ax in axes]
    from matplotlib.patches import Rectangle
    spans=[]
    if scene=="chirp":
        for ax in axes:
            patch=Rectangle((a,0),0,1,transform=ax.get_xaxis_transform(),facecolor="#f59e0b",alpha=.12,edgecolor="none",zorder=0)
            ax.add_artist(patch); spans.append(patch)
    states=[]
    fd,tmp=tempfile.mkstemp(suffix=".mp4",dir=path.parent); os.close(fd)
    log=tempfile.TemporaryFile()
    proc=None
    try:
        proc=subprocess.Popen([ffmpeg,"-v","error","-y","-f","rawvideo","-pix_fmt","rgba","-s",f"{w}x{h}","-r",str(fps),"-i","-","-an","-c:v","mpeg4","-q:v","3","-pix_fmt","yuv420p",tmp],stdin=subprocess.PIPE,stderr=log)
        for i in range(count):
            if cancel and cancel(): raise Cancelled("movie cancelled")
            state=timeline.frame(run,i); t=state["cursor_time_s"]
            for line in cursors: line.set_xdata([t,t])
            for ax,marker in zip(axes,markers):
                item=state["signals"].get(ax.get_title(loc="left"))
                if item: marker.set_data([item["time_s"]],[item["real"][0]])
                else: marker.set_data([],[])
            note=f"Physical cursor {t:.6f} s | video {state['video_time_s']:.3f} s"
            if state["stft"]:
                frame=next(iter(state["stft"].values()))
                if frame["ridge_hz"] is not None: note+=f" | STFT bin peak {frame['ridge_hz']:.3f} Hz"
                else: note+=" | STFT peak undefined"
                note+="" if frame["interior"] else " (padded)"
                for patch in spans:
                    patch.set_x(frame["window_start_s"]); patch.set_width(frame["window_end_s"]-frame["window_start_s"])
            annotation.set_text(note)
            fig.canvas.draw()
            if i in (0,count//2,count-1):
                states.append({**state,"rgba_sha256":hashlib.sha256(fig.canvas.buffer_rgba()).hexdigest()})
            proc.stdin.write(fig.canvas.buffer_rgba())
            if progress: progress(i+1,count)
        proc.stdin.close()
        if proc.wait()!=0:
            log.seek(0); raise RuntimeError(log.read().decode(errors="replace"))
        probe=subprocess.run([ffprobe,"-v","error","-count_frames","-select_streams","v:0","-show_entries","stream=nb_read_frames,width,height,duration,pix_fmt,codec_name","-of","json",tmp],capture_output=True,check=True)
        s=json.loads(probe.stdout)["streams"][0]
        if int(s["nb_read_frames"])!=count or (s["width"],s["height"])!=(w,h) or s.get("pix_fmt")!="yuv420p" or abs(float(s["duration"])-count/fps)>1/fps: raise RuntimeError("encoded frame verification failed")
        if cancel and cancel(): raise Cancelled("movie cancelled")
        if overwrite: os.replace(tmp,path)
        else: os.link(tmp,path)
        return {"frames":count,"fps":fps,"width":w,"height":h,"codec":s["codec_name"],"duration_s":float(s["duration"]),"pixel_format":s["pix_fmt"],"sha256":sha(path),"scene":timeline.metadata(),"reference_frames":states}
    finally:
        if proc and proc.poll() is None: proc.kill(); proc.wait()
        log.close()
        if os.path.exists(tmp): os.unlink(tmp)

def export_exchange(s,path,run_id="external"):
    path=Path(path); path.mkdir(parents=True,exist_ok=False)
    f=path/"signal.npz"; save_signal(s,f)
    (path/"exchange.json").write_bytes(canonical({"schema":"aether.exchange/1.0","record_type":"uniform_series","producer":"AetherSignal","source_run_id":run_id,"artifact":"signal.npz","sha256":sha(f),"signal":signal_meta(s)}))
def import_exchange(path):
    path=Path(path); m=strict_json((path/"exchange.json").read_bytes())
    if m.get("schema")!="aether.exchange/1.0" or m.get("record_type")!="uniform_series" or m.get("artifact")!="signal.npz": raise ValidationError("unsupported exchange")
    f=path/"signal.npz"
    if f.is_symlink() or sha(f)!=m["sha256"]: raise ValidationError("exchange hash mismatch")
    s=load_signal(f)
    if signal_meta(s)!=m["signal"]: raise ValidationError("exchange metadata mismatch")
    return s

def import_control_response(times, values, clock, units=("1",), channels=()):
    """Fixture-level bridge; no dependency on or live conformance claim for AetherControl."""
    s=Signal(values,clock,units,channels)
    ts=np.asarray(times,dtype=float)
    if ts.shape!=(s.n,) or not np.all(np.isfinite(ts)) or not np.allclose(ts,s.time,rtol=0,atol=1e-10/float(clock.rate)):
        raise ValidationError("nonuniform or mismatched response timestamps; explicit sampling required")
    return s

def export_exchange_record(value,path,record_type,run_id="external"):
    """Versioned array manifest exchange for finite scientific records."""
    supported={"uniform_series","spectrum","time_frequency","sweep","experiment"}
    if record_type not in supported: raise ValidationError("unsupported exchange record type")
    arrays,meta=arrays_for(value)
    kinds={"uniform_series":"signal","spectrum":"spectrum","time_frequency":"time_frequency","sweep":"metrics","experiment":"metrics"}
    if meta["kind"]!=kinds[record_type]: raise ValidationError("record type/value mismatch")
    path=Path(path); path.parent.mkdir(parents=True,exist_ok=True)
    if path.exists(): raise FileExistsError(path)
    tmp=Path(tempfile.mkdtemp(prefix=".exchange-",dir=path.parent))
    try:
        (tmp/"arrays").mkdir(); records=[]; total=0; seen=set()
        for k,a in sorted(arrays.items()):
            if not isinstance(k,str) or not re.fullmatch("[A-Za-z0-9_]{1,64}",k) or not _safe_filename(k+".npy") or k.casefold() in seen: raise ValidationError("invalid array ID")
            seen.add(k.casefold())
            a=np.asarray(a)
            if a.dtype.kind not in "biufc" or a.ndim>4 or a.nbytes>MAX_BYTES: raise ValidationError("invalid exchange array")
            f=tmp/"arrays"/(k+".npy"); np.save(f,a,allow_pickle=False)
            total+=f.stat().st_size
            if total>MAX_BYTES: raise ResourceLimit("exchange budget")
            records.append({"id":k,"path":"arrays/"+k+".npy","shape":list(a.shape),"dtype":a.dtype.str,"size":f.stat().st_size,"sha256":sha(f)})
        manifest={"schema":"aether.exchange/1.0","producer":{"name":"AetherSignal","version":"1.0.0rc1"},"record_type":record_type,"source_run_id":run_id,"metadata":meta,"arrays":records}
        (tmp/"exchange.json").write_bytes(canonical(manifest))
        os.rename(tmp,path)
    finally:
        if tmp.exists(): shutil.rmtree(tmp)
    return path

def import_exchange_record(path):
    path=Path(path); f=path/"exchange.json"
    if f.is_symlink() or f.stat().st_size>64*2**20: raise ValidationError("unsafe exchange manifest")
    m=strict_json(f.read_bytes())
    kinds={"uniform_series":"signal","spectrum":"spectrum","time_frequency":"time_frequency","sweep":"metrics","experiment":"metrics"}
    if m.get("schema")!="aether.exchange/1.0" or m.get("record_type") not in kinds or m["metadata"]["kind"]!=kinds[m["record_type"]]: raise ValidationError("unsupported exchange record")
    if not isinstance(m.get("arrays"),list) or len(m["arrays"])>512: raise ValidationError("invalid exchange array index")
    arrays={}; total=0; seen=set()
    for a in m["arrays"]:
        id=a["id"]
        if not isinstance(id,str) or not re.fullmatch("[A-Za-z0-9_]{1,64}",id) or not _safe_filename(id+".npy") or id.casefold() in seen or a["path"]!="arrays/"+id+".npy": raise ValidationError("unsafe array ID/path")
        seen.add(id.casefold())
        f=path/a["path"]
        if f.is_symlink() or f.parent.is_symlink() or f.stat().st_size!=a["size"] or sha(f)!=a["sha256"]: raise ValidationError("array integrity mismatch")
        total+=a["size"]
        if total>MAX_BYTES: raise ResourceLimit("exchange budget")
        x=bounded_npy(f.read_bytes())
        if list(x.shape)!=a["shape"] or x.dtype.str!=a["dtype"]: raise ValidationError("array metadata mismatch")
        arrays[id]=x
    value=_restore_value(arrays,m["metadata"])
    from .core.types import unit_definition
    if isinstance(value,Signal):
        for u in value.units: unit_definition(u)
    if m["record_type"]=="sweep" and "valid_rows" in value:
        rows=value.get("parameters"); metrics=value.get("metrics"); valid=value["valid_rows"]; status=value.get("status",())
        if not isinstance(rows,np.ndarray) or not isinstance(metrics,np.ndarray) or rows.ndim!=2 or metrics.ndim!=2 or len(rows)!=len(metrics) or valid.shape!=(len(rows),) or valid.dtype.kind!="b" or len(status)!=len(rows) or any(s not in ("complete","failed","cancelled") for s in status) or not np.array_equal(valid,[s=="complete" for s in status]): raise ValidationError("invalid sweep rows or validity")
        if len(value.get("units",()))!=metrics.shape[1]: raise ValidationError("invalid sweep metric units")
        for field,width in (("parameter_names",rows.shape[1]),("metric_names",metrics.shape[1])):
            if field in value and (len(value[field])!=width or len(set(value[field]))!=width or any(not isinstance(n,str) or not n for n in value[field])): raise ValidationError("invalid sweep column names")
        for u in value["units"]: unit_definition(u)
    return value

def write_npy(s,path,overwrite=False):
    path=Path(path); side=path.with_suffix(path.suffix+".json")
    if not overwrite and (path.exists() or side.exists()): raise FileExistsError(path)
    buf=io.BytesIO(); np.save(buf,s.data,allow_pickle=False); data=buf.getvalue()
    _publish_pair(path,data,side,canonical({**signal_meta(s),"sha256":hashlib.sha256(data).hexdigest()}),overwrite)

def read_npy(path,clock=None,units=("1",),channels=()):
    path=Path(path)
    if path.stat().st_size>MAX_BYTES: raise ResourceLimit("NPY size")
    raw=path.read_bytes(); a=bounded_npy(raw)
    side=path.with_suffix(path.suffix+".json")
    if side.exists():
        if side.stat().st_size>2**20: raise ResourceLimit("NPY metadata size")
        m=strict_json(side.read_bytes())
        if m["sha256"]!=hashlib.sha256(raw).hexdigest() or m["shape"]!=list(a.shape) or m["dtype"]!=a.dtype.str: raise ValidationError("NPY metadata/hash mismatch")
        if clock is not None and clock!=_clock(m): raise ValidationError("explicit clock conflicts with sidecar")
        return Signal(a,_clock(m),tuple(m["units"]),tuple(m["channels"]),m.get("metadata",{}))
    if clock is None: raise ValidationError("NPY has no sampling clock: supply explicit clock or sidecar")
    return Signal(a,clock,units,channels)
