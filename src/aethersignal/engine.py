"""Stable typed finite DAG evaluation, with no executable project expressions."""
from dataclasses import dataclass
from types import MappingProxyType
from graphlib import TopologicalSorter, CycleError
import hashlib, inspect, platform
import numpy as np
import scipy
from .project import Project, digest
from .core import generators as gen, spectrum as spec, filters, resampling, modulation, timefreq, correlation
from .core.types import Clock, Signal, ValidationError, ResourceLimit, Cancelled, MAX_BYTES, add, multiply, rational, freeze, conversion, admit, NumericalError, ClockMismatch

def clock(value):
    if not isinstance(value,dict) or set(value)-{"num","den","t0"} or "num" not in value: raise ValidationError("invalid clock")
    return Clock(value["num"],value.get("den",1),rational(value.get("t0",0)))
def source(fn):
    def run(p,inputs,seed,node):
        p=dict(p); p["clock"]=clock(p.pop("fs"))
        if fn is gen.noise: p.update(seed=seed,node_id=node)
        return fn(**p)
    return run
def unary(fn):
    return lambda p,i,s,n: fn(i["in"],**p)
def binary(fn,a="x",b="y"):
    return lambda p,i,s,n: fn(i[a],i[b],**p)
def design(fn):
    return lambda p,i,s,n: fn(**p)
# Input port type, result type, callable, public parameter function.
REGISTRY={}
def register(kind,ports,result,fn,signature,excluded=()):
    REGISTRY[kind]=(ports,result,fn,signature,set(excluded))
for name,fn in [("tone",gen.tone),("constant",gen.constant),("waveform",gen.waveform),("impulse",gen.impulse),("pulse",gen.pulse),("chirp",gen.chirp),("noise",gen.noise)]:
    register(name,{},"signal",source(fn),fn,("clock","seed","node_id"))
for name,fn,typ in [("spectrum",spec.spectrum,"spectrum"),("welch",spec.welch,"spectrum"),("resample",resampling.resample,"signal"),("decimate_naive",resampling.decimate_naive,"signal"),("am",modulation.am,"signal"),("fm",modulation.fm,"signal"),("envelope",modulation.envelope,"signal"),("analytic",modulation.analytic,"signal"),("frequency",modulation.instantaneous_frequency,"signal"),("frequency_measurement",modulation.frequency_measurement,"metrics"),("stft",timefreq.stft,"timefreq"),("metrics",correlation.metrics,"metrics")]:
    register(name,{"in":"signal"},typ,unary(fn),fn,("s",))
register("ridge",{"in":"timefreq"},"metrics",unary(timefreq.ridge),timefreq.ridge,("result",))
register("istft",{"in":"timefreq"},"signal",unary(timefreq.istft),timefreq.istft,("result",))
for name,fn in [("add",add),("multiply",multiply)]:
    register(name,{"x":"signal","y":"signal"},"signal",binary(fn),fn,("x","y"))
for name,fn in [("fir",filters.design_fir),("iir",filters.design_iir),("notch",filters.notch),("manual_fir",filters.manual_fir),("manual_sos",filters.manual_sos)]:
    register(name,{},"filter",design(fn),fn)
register("apply",{"in":"signal","filter":"filter"},"signal",binary(filters.apply,"in","filter"),filters.apply,("s","f"))
register("coherent_demod",{"in":"signal","filter":"filter"},"signal",binary(modulation.coherent_demod,"in","filter"),modulation.coherent_demod,("s","lowpass"))
register("calibrate",{"in":"signal"},"signal",unary(Signal.calibrated),Signal.calibrated,("self",))
register("response",{"in":"filter"},"response",unary(filters.response),filters.response,("f",))
register("correlation",{"x":"signal","y":"signal"},"correlation",binary(correlation.correlation),correlation.correlation,("x","y"))
register("convolution",{"x":"signal","y":"signal"},"array",binary(correlation.convolution),correlation.convolution,("x","h"))
register("convolution_details",{"x":"signal","y":"signal"},"metrics",binary(correlation.convolution_result),correlation.convolution_result,("x","h"))
def _delay(s,samples):
    if type(samples) is not int or not 0<=samples<s.n: raise ValidationError("invalid delay")
    a=np.zeros_like(s.data); a[:,samples:]=s.data[:,:s.n-samples]; return s.replace(a)
register("delay",{"in":"signal"},"signal",unary(_delay),_delay,("s",))
def _symbols(p,i,seed,node):
    p=dict(p); bits=p.pop("bits",None); count=p.pop("count",4096)
    if bits is None:
        if type(count) is not int or not 1<=count<=2**20: raise ResourceLimit("bit count")
        bits=gen.rng_for(seed,node+"/bits").integers(0,2,count)
    return modulation.symbol_experiment(bits,seed=seed,node_id=node+"/noise",**p)
def _symbol_params(count=4096,bits=None,scheme="qpsk",samples_per_symbol=4,ebn0_db=None):
    """Parameter signature for the symbol node."""
    return dict(count=count,bits=bits,scheme=scheme,samples_per_symbol=samples_per_symbol,ebn0_db=ebn0_db)
register("symbols",{},"symbols",_symbols,_symbol_params)
def _sample_params(asset): return asset
register("samples",{},"signal",None,_sample_params)
register("pass",{"in":"signal"},"signal",lambda p,i,s,n:i["in"],lambda s:s,("s",))

def compile_project(project):
    d=project.document; nodes={n["id"]:n for n in d["nodes"]}
    if not nodes or not d["outputs"]: raise ValidationError("select at least one graph output before running")
    from .contracts import parameter_errors
    incoming={k:{} for k in nodes}; deps={k:set() for k in nodes}
    for k,n in nodes.items():
        if n["kind"] not in REGISTRY: raise ValidationError("unknown node kind: "+n["kind"])
        ports,typ,fn,sig,excluded=REGISTRY[n["kind"]]
        params=inspect.signature(sig).parameters
        allowed=set(params)-excluded
        needed={name for name in allowed if params[name].default is inspect.Parameter.empty}
        if "clock" in excluded: allowed.add("fs"); needed.add("fs")
        if set(n["params"])-allowed or needed-set(n["params"]): raise ValidationError("invalid parameter fields: "+k)
        errors=parameter_errors(n["kind"],n["params"])
        if errors:
            error=errors[0]; message="node "+k+" parameter "+".".join(map(str,error.path))+": "+error.message
            if error.validator=="maximum" and list(error.path) in (["n"],["count"]): raise ResourceLimit(message)
            raise ValidationError(message)
    for e in d["edges"]:
        try: a,ap=e["source"].split("."); b,bp=e["target"].split(".")
        except ValueError as exc: raise ValidationError("invalid port reference") from exc
        if a not in nodes or b not in nodes or ap!="out": raise ValidationError("unknown source/target")
        ports=REGISTRY[nodes[b]["kind"]][0]
        if bp not in ports or bp in incoming[b] or ports[bp]!=REGISTRY[nodes[a]["kind"]][1]:
            raise ValidationError("incompatible or duplicate port: "+e["target"])
        incoming[b][bp]=a; deps[b].add(a)
    for k,n in nodes.items():
        if set(incoming[k])!=set(REGISTRY[n["kind"]][0]): raise ValidationError("missing input: "+k)
    try: order=list(TopologicalSorter({k:sorted(deps[k]) for k in sorted(nodes)}).static_order())
    except CycleError as exc: raise ValidationError("graph cycle") from exc
    # Metadata-only clock/length propagation prior to numerical allocation.
    meta={}
    assets={a["id"]:a for a in d.get("assets",[])}
    for k in order:
        node=nodes[k]; kind=node["kind"]; p=node["params"]; ins={port:meta[a] for port,a in incoming[k].items()}
        if kind=="samples":
            if p["asset"] not in assets: raise ValidationError("unknown asset: "+str(p["asset"]))
            a=assets[p["asset"]]; meta[k]=(clock(a["clock"]),a["shape"][1],tuple(a["units"]),a["shape"][0])
        elif "clock" in REGISTRY[kind][4]:
            c=clock(p["fs"]); n=p["n"]; admit(1,n,arrays=4); meta[k]=(c,n,(p.get("unit","1"),),1)
            if kind in ("tone","waveform") and abs(p["frequency_hz"])>float(c.rate)/2 and not p.get("allow_alias",False): raise ValidationError("above Nyquist: "+k)
        elif kind in ("fir","iir","notch","manual_fir","manual_sos"):
            rate=rational(p["fs"])
            if rate<=0: raise ValidationError("invalid filter clock: "+k)
            meta[k]=rate
        elif kind in ("add","multiply","convolution","convolution_details","correlation"):
            x,y=ins["x"],ins["y"]
            if x[0]!=y[0]: raise ClockMismatch("incompatible clock at "+k+"; insert explicit resampling")
            if x[3]!=y[3] or kind in ("add","multiply") and x[1]!=y[1]: raise ValidationError("incompatible signal dimensions: "+k)
            if kind=="add":
                for a,b in zip(x[2],y[2]): conversion(b,a)
            units=tuple(b if a=="1" else a if b=="1" else a+"*"+b for a,b in zip(x[2],y[2])) if kind=="multiply" else x[2]
            meta[k]=(x[0],x[1],units,x[3]) if kind in ("add","multiply") else None
        elif kind in ("apply","coherent_demod"):
            x=ins["in"]
            if x[0].rate!=ins["filter"]: raise ClockMismatch("filter clock mismatch at "+k)
            meta[k]=x
        elif kind in ("resample","decimate_naive"):
            x=ins["in"]; up=p.get("up",1); down=p["down"]
            if type(up) is not int or type(down) is not int or min(up,down)<1: raise ValidationError("invalid resampling ratio")
            from math import gcd
            g=gcd(up,down)
            if kind=="resample" and max(up//g,down//g)>10000: raise ResourceLimit("resampling factor limit at "+k)
            n=(x[1]*up+down-1)//down; admit(x[3],n,arrays=4)
            meta[k]=(x[0].converted(up,down),n,x[2],x[3])
        elif kind=="frequency":
            x=ins["in"]; admit(x[3],x[1]-1); meta[k]=(x[0],x[1]-1,("Hz",)*x[3],x[3])
        elif kind=="calibrate":
            x=ins["in"]; u=tuple(p.get("units",("1",))); u=u*x[3] if len(u)==1 else u
            if len(u)!=x[3]: raise ValidationError("calibration unit count")
            meta[k]=(x[0],x[1],u,x[3])
        elif kind in ("stft","istft","delay","pass","am","fm","envelope","analytic"):
            meta[k]=ins["in"]
        else: meta[k]=None
    selected=[]
    for o in d["outputs"]:
        if not o.endswith(".out") or o[:-4] not in nodes: raise ValidationError("unknown output")
        selected.append(o[:-4])
    reachable=set(selected); pending=list(selected)
    while pending:
        for a in deps[pending.pop()]:
            if a not in reachable: reachable.add(a); pending.append(a)
    order=[k for k in order if k in reachable]
    # Conservative live-array and temporary admission before executing any node.
    from collections import Counter
    uses=Counter(a for k in order for a in incoming[k].values()); uses.update(selected)
    estimated={}; live=0
    for k in order:
        kind=nodes[k]["kind"]; p=nodes[k]["params"]; typ=REGISTRY[kind][1]
        ins={port:meta[a] for port,a in incoming[k].items()}
        out=meta[k]
        retained=4096; temporary=4096
        if typ=="signal":
            retained=out[1]*out[3]*16; temporary=retained*4
        elif typ=="spectrum":
            x=ins["in"]; n=x[1]; segment=p.get("segment",256) if kind=="welch" else n
            if type(segment) is not int or not 1<=segment<=n: raise ValidationError("invalid spectrum segment: "+k)
            if kind=="welch":
                hop=p.get("hop",128)
                if type(hop) is not int or not 1<=hop<=segment: raise ValidationError("invalid Welch hop")
            m=segment if p.get("nfft") is None else p["nfft"]
            if type(m) is not int or m<segment: raise ValidationError("invalid nfft")
            admit(x[3],m,arrays=5); retained=m*(24*x[3]+8); temporary=m*x[3]*80
        elif typ=="timefreq":
            x=ins["in"]; n=x[1]; length=p.get("length",256); hop=p.get("hop",64); m=length if p.get("nfft") is None else p["nfft"]
            if any(type(v) is not int for v in (length,hop,m)) or not 1<=hop<=length<=n or m<length: raise ValidationError("invalid STFT dimensions")
            frames=n//hop+2*length//hop+4
            retained=frames*m*x[3]*24+n*x[3]*16; temporary=frames*m*x[3]*40
        elif typ in ("array","correlation") or kind=="convolution_details":
            x,y=ins["x"],ins["y"]; n=x[1]+y[1]-1; admit(x[3],n,arrays=3)
            retained=n*(x[3]*16+8); temporary=retained*3
        elif typ=="symbols":
            count=len(p["bits"]) if p.get("bits") is not None else p.get("count",4096); spb=p.get("samples_per_symbol",4)
            if type(count) is not int or type(spb) is not int or min(count,spb)<1: raise ValidationError("invalid symbol dimensions")
            n=(count if p.get("scheme","qpsk")=="bpsk" else (count+1)//2)*spb; admit(1,n,arrays=5)
            retained=n*16+count*32; temporary=retained*3
        elif typ=="filter":
            count=len(p.get("coefficients",[]))
            if kind=="manual_fir" and not 1<=count<=16385 or kind=="manual_sos" and not 1<=count<=32: raise ValidationError("invalid manual filter length")
            retained=max(4096,16*p.get("taps",128),count*48); temporary=retained*4
        elif kind=="frequency_measurement":
            x=ins["in"]; retained=x[1]*x[3]*24; temporary=retained*2
        elif kind=="ridge":
            x=ins["in"]; retained=x[1]*32; temporary=retained*2
        elif typ=="response":
            n=len(p["frequency_hz"]) if p.get("frequency_hz") is not None else 2048
            retained=n*80; temporary=retained*3
        if live+max(retained,temporary)>MAX_BYTES: raise ResourceLimit("preflight memory budget at node "+k)
        estimated[k]=retained; live+=retained
        for a in incoming[k].values():
            uses[a]-=1
            if uses[a]==0: live-=estimated[a]
    return nodes,incoming,order,selected

def _finite_output(v):
    if isinstance(v,np.ma.MaskedArray):
        if not np.all(np.isfinite(v.compressed())): raise NumericalError("nonfinite valid measurement")
    elif isinstance(v,np.ndarray):
        if not np.all(np.isfinite(v)): raise NumericalError("nonfinite numerical output")
    elif isinstance(v,dict):
        for x in v.values(): _finite_output(x)
    elif isinstance(v,(tuple,list)):
        for x in v: _finite_output(x)
    elif isinstance(v,(float,complex,np.number)):
        if not np.isfinite(v): raise NumericalError("nonfinite scalar measurement")

def _bytes(v):
    if isinstance(v,np.ma.MaskedArray): return v.nbytes+np.ma.getmaskarray(v).nbytes
    if isinstance(v,np.ndarray): return v.nbytes
    if isinstance(v,dict): return sum(_bytes(x) for x in v.values())
    if isinstance(v,(tuple,list)): return sum(_bytes(x) for x in v)
    if hasattr(v,"__dict__"): return _bytes(vars(v))
    return 0
def _hash(v):
    if isinstance(v,Signal): return v.digest()
    if isinstance(v,np.ndarray):
        a=np.ascontiguousarray(v); h=hashlib.sha256(a.tobytes()); h.update(repr((a.shape,a.dtype.str)).encode())
        if np.ma.isMaskedArray(v): h.update(np.ma.getmaskarray(v).tobytes())
        return h.hexdigest()
    if isinstance(v,dict): return digest({k:_hash(x) for k,x in v.items()})
    if isinstance(v,(tuple,list)): return digest([_hash(x) for x in v])
    if hasattr(v,"__dict__"): return _hash(vars(v))
    return digest(str(v))
@dataclass(frozen=True)
class RunResult:
    run_id:str
    outputs:dict
    manifest:dict
    project:Project | None = None
    def export(self,path,formats=("npz","csv"),overwrite=False,cancel=None):
        from .export import export_run
        return export_run(self,path,formats,overwrite,cancel)
class Engine:
    def validate(self,project): compile_project(project)
    def diagnostics(self,project):
        from .contracts import graph_diagnostics
        return graph_diagnostics(project)
    def run(self,project,cancel=None,progress=None):
        nodes,incoming,order,selected=compile_project(project); d=project.document
        cache={}; hashes={}; used=0
        from collections import Counter
        needed=Counter(a for k in order for a in incoming[k].values()); needed.update(selected)
        for index,k in enumerate(order):
            if cancel and cancel(): raise Cancelled("run cancelled")
            n=nodes[k]; fn=REGISTRY[n["kind"]][2]
            try:
                value=project.asset(n["params"]["asset"]) if n["kind"]=="samples" else fn(n["params"],{p:cache[a] for p,a in incoming[k].items()},d["root_seed"],k)
                _finite_output(value)
                value=freeze(value)
            except (ResourceLimit,NumericalError,ClockMismatch,Cancelled): raise
            except (TypeError,ValueError,OverflowError,KeyError) as exc: raise ValidationError(f"node {k}: {exc}") from exc
            used+=_bytes(value)
            if used>MAX_BYTES: raise ResourceLimit("graph retained array budget")
            cache[k]=value; hashes[k]=_hash(value)
            for a in incoming[k].values():
                needed[a]-=1
                if needed[a]==0: used-=_bytes(cache[a]); del cache[a]
            if progress: progress(index+1,len(order))
        if cancel and cancel(): raise Cancelled("run cancelled")
        meta={"schema":"aethersignal.run/1.0","project":d,"project_hash":project.hash,"root_seed":d["root_seed"],"numpy":np.__version__,"scipy":scipy.__version__,"platform":platform.platform(),"workers":1,"backend":"cpu","node_hashes":hashes,"status":"complete"}
        from . import __version__
        from pathlib import Path
        package=Path(__file__).parent
        source_hash=hashlib.sha256()
        for path in sorted(package.rglob("*.py")):
            source_hash.update(path.relative_to(package).as_posix().encode()); source_hash.update(path.read_bytes())
        meta.update(application_version=__version__,application_source_sha256=source_hash.hexdigest(),dtype="float64/complex128",rng="PCG64/SeedSequence(root_seed, SHA256(node_id))",normalized_project_hash=project.hash)
        run_id=digest(meta); meta["run_id"]=run_id
        return RunResult(run_id,MappingProxyType({k+".out":cache[k] for k in selected}),freeze(meta),project)
