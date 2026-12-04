"""Stable typed finite DAG evaluation, with no executable project expressions."""
from dataclasses import dataclass
from types import MappingProxyType
from graphlib import TopologicalSorter, CycleError
import hashlib, inspect, platform
import numpy as np
import scipy
from .project import Project, digest
from .core import generators as gen, spectrum as spec, filters, resampling, modulation, timefreq, correlation
from .core.types import Clock, Signal, ValidationError, ResourceLimit, Cancelled, MAX_BYTES, add, multiply, rational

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
for name,fn in [("tone",gen.tone),("constant",gen.constant),("waveform",gen.waveform),("impulse",gen.impulse),("chirp",gen.chirp),("noise",gen.noise)]:
    register(name,{},"signal",source(fn),fn,("clock","seed","node_id"))
for name,fn,typ in [("spectrum",spec.spectrum,"spectrum"),("welch",spec.welch,"spectrum"),("resample",resampling.resample,"signal"),("decimate_naive",resampling.decimate_naive,"signal"),("am",modulation.am,"signal"),("fm",modulation.fm,"signal"),("envelope",modulation.envelope,"signal"),("analytic",modulation.analytic,"signal"),("frequency",modulation.instantaneous_frequency,"signal"),("stft",timefreq.stft,"timefreq"),("metrics",correlation.metrics,"metrics")]:
    register(name,{"in":"signal"},typ,unary(fn),fn,("s",))
register("istft",{"in":"timefreq"},"signal",unary(timefreq.istft),timefreq.istft,("result",))
for name,fn in [("add",add),("multiply",multiply)]:
    register(name,{"x":"signal","y":"signal"},"signal",binary(fn),fn,("x","y"))
for name,fn in [("fir",filters.design_fir),("iir",filters.design_iir),("notch",filters.notch)]:
    register(name,{},"filter",design(fn),fn)
register("apply",{"in":"signal","filter":"filter"},"signal",binary(filters.apply,"in","filter"),filters.apply,("s","f"))
register("response",{"in":"filter"},"response",unary(filters.response),filters.response,("f",))
register("correlation",{"x":"signal","y":"signal"},"correlation",binary(correlation.correlation),correlation.correlation,("x","y"))
register("convolution",{"x":"signal","y":"signal"},"array",binary(correlation.convolution),correlation.convolution,("x","h"))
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
def _symbol_params(count=4096,bits=None,scheme="qpsk",samples_per_symbol=4,ebn0_db=None): pass
register("symbols",{},"symbols",_symbols,_symbol_params)

def compile_project(project):
    d=project.document; nodes={n["id"]:n for n in d["nodes"]}
    incoming={k:{} for k in nodes}; deps={k:set() for k in nodes}
    for k,n in nodes.items():
        if n["kind"] not in REGISTRY: raise ValidationError("unknown node kind: "+n["kind"])
        ports,typ,fn,sig,excluded=REGISTRY[n["kind"]]
        params=inspect.signature(sig).parameters
        allowed=set(params)-excluded
        needed={name for name in allowed if params[name].default is inspect.Parameter.empty}
        if "clock" in excluded: allowed.add("fs"); needed.add("fs")
        if set(n["params"])-allowed or needed-set(n["params"]): raise ValidationError("invalid parameter fields: "+k)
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
    selected=[]
    for o in d["outputs"]:
        if not o.endswith(".out") or o[:-4] not in nodes: raise ValidationError("unknown output")
        selected.append(o[:-4])
    reachable=set(selected); pending=list(selected)
    while pending:
        for a in deps[pending.pop()]:
            if a not in reachable: reachable.add(a); pending.append(a)
    return nodes,incoming,[k for k in order if k in reachable],selected

def _bytes(v):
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
    def export(self,path,formats=("npz","csv"),overwrite=False):
        from .export import export_run
        return export_run(self,path,formats,overwrite)
class Engine:
    def validate(self,project): compile_project(project)
    def run(self,project,cancel=None,progress=None):
        nodes,incoming,order,selected=compile_project(project); d=project.document
        cache={}; hashes={}; used=0
        for index,k in enumerate(order):
            if cancel and cancel(): raise Cancelled("run cancelled")
            n=nodes[k]; fn=REGISTRY[n["kind"]][2]
            try: value=fn(n["params"],{p:cache[a] for p,a in incoming[k].items()},d["root_seed"],k)
            except (TypeError,ValueError,OverflowError,KeyError) as exc: raise ValidationError(f"node {k}: {exc}") from exc
            used+=_bytes(value)
            if used>MAX_BYTES: raise ResourceLimit("graph retained array budget")
            cache[k]=value; hashes[k]=_hash(value)
            if progress: progress(index+1,len(order))
        if cancel and cancel(): raise Cancelled("run cancelled")
        meta={"schema":"aethersignal.run/1.0","project":d,"project_hash":project.hash,"root_seed":d["root_seed"],"numpy":np.__version__,"scipy":scipy.__version__,"platform":platform.platform(),"workers":1,"backend":"cpu","node_hashes":hashes,"status":"complete"}
        run_id=digest(meta); meta["run_id"]=run_id
        return RunResult(run_id,MappingProxyType({k+".out":cache[k] for k in selected}),meta)
