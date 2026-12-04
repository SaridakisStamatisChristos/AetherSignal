"""Editable experiment graphs, generated from stable declarations."""
from copy import deepcopy
from .project import Project
from .engine import Engine
from .core.types import ValidationError, Cancelled

def node(id,kind,**params): return {"id":id,"kind":kind,"params":params}
def edge(src,dst,port="in"): return {"source":src+".out","target":dst+"."+port}
def tone(id,f,fs=8000,n=8000,**p): return node(id,"tone",fs={"num":fs,"den":1},n=n,frequency_hz=f,**p)
def make(id,title,nodes,edges,outputs):
    return Project.from_dict({"schema":"aethersignal.project/1.0","project_id":id,"title":title,"root_seed":20261203,"nodes":nodes,"edges":edges,"outputs":[x+".out" for x in outputs],"assets":[],"views":{},"extensions":{}})

def catalog():
    out={}
    def add(id,title,nodes,edges,outputs): out[id]=make(id,title,nodes,edges,outputs)
    add("aliasing","EX01 · Sampling and aliasing",[tone("x",1000,1500,1500,allow_alias=True),node("s","spectrum")],[edge("x","s")],["x","s"])
    add("fourier","EX02 · Fourier synthesis",[tone("a",440),tone("b",660,amplitude=.5),node("x","add"),node("s","spectrum")],[edge("a","x","x"),edge("b","x","y"),edge("x","s")],["x","s"])
    add("leakage","EX03 · Leakage and windows",[tone("x",440.35),node("rect","spectrum",window="boxcar"),node("hann","spectrum",window="hann")],[edge("x","rect"),edge("x","hann")],["x","rect","hann"])
    add("noise-welch","EX04 · Noise and Welch",[node("x","noise",fs={"num":8000},n=8192),node("s","welch",segment=1024,hop=512)],[edge("x","s")],["x","s"])
    add("fir","EX05 · FIR low-pass",[node("f","fir",taps=101,cutoff_hz=1000,fs=8000),node("x","impulse",fs={"num":8000},n=1024),node("y","apply"),node("r","response")],[edge("x","y"),edge("f","y","filter"),edge("f","r")],["x","y","f","r"])
    add("notch","EX06 · IIR notch",[tone("a",50,1000,10000),tone("b",100,1000,10000),node("x","add"),node("f","notch",frequency_hz=50,q=30,fs=1000),node("y","apply"),node("before","spectrum"),node("after","spectrum"),node("r","response")],[edge("a","x","x"),edge("b","x","y"),edge("x","y"),edge("f","y","filter"),edge("x","before"),edge("y","after"),edge("f","r")],["x","y","f","r","before","after"])
    add("resampling","EX07 · Rational resampling",[tone("a",1000,48000,48000),tone("b",12000,48000,48000),node("x","add"),node("y","resample",up=1,down=3),node("z","decimate_naive",down=3),node("sy","spectrum"),node("sz","spectrum")],[edge("a","x","x"),edge("b","x","y"),edge("x","y"),edge("x","z"),edge("y","sy"),edge("z","sz")],["x","y","z","sy","sz"])
    add("correlation","EX08 · Signed correlation",[node("x","impulse",fs={"num":1000},n=256,index=32),node("y","delay",samples=17),node("r","correlation")],[edge("x","y"),edge("y","r","x"),edge("x","r","y")],["x","y","r"])
    add("am","EX09 · AM envelope",[tone("x",100),node("y","am",fc=1000,mu=.5),node("e","envelope"),node("s","spectrum")],[edge("x","y"),edge("y","e"),edge("y","s")],["x","y","e","s"])
    add("fm","EX10 · FM instantaneous frequency",[node("x","chirp",fs={"num":8000},n=8000,f0=20,f1=100),node("y","fm",fc=1000,deviation=100),node("f","frequency")],[edge("x","y"),edge("y","f")],["x","y","f"])
    add("chirp-stft","EX11 · STFT lab",[node("x","chirp",fs={"num":8000},n=8000,f0=100,f1=2000),node("t","stft",length=256,hop=64),node("y","istft")],[edge("x","t"),edge("t","y")],["x","t","y"])
    add("qpsk","EX12 · QPSK noise",[node("q","symbols",scheme="qpsk",count=4096,ebn0_db=4) ],[],["q"])
    return out

def iter_sweep(project,param,values,cancel=None):
    """Yield one point at a time; completed points survive cancellation at the caller."""
    if not values or len(values)>256: raise ValidationError("sweep requires 1–256 values")
    try: node_id,field=param.split(".",1)
    except ValueError as exc: raise ValidationError("parameter must be node.field") from exc
    original=project.document
    if not any(n["id"]==node_id and field in n["params"] for n in original["nodes"]): raise ValidationError("unknown sweep parameter")
    from .project import digest
    for i,value in enumerate(values):
        if cancel and cancel(): raise Cancelled("sweep cancelled")
        d=project.document
        n=next(n for n in d["nodes"] if n["id"]==node_id); n["params"][field]=value
        d["root_seed"]=int(digest([d["root_seed"],param,i,value])[:16],16)
        try: run=Engine().run(project.edited(d),cancel=cancel)
        except Cancelled: raise
        except (ValueError,RuntimeError) as e:
            yield value,None,str(e)
        else: yield value,run,None

def sweep(project,param,values,cancel=None):
    """Bounded convenience API; use iter_sweep to stream large sweeps."""
    from .engine import _bytes
    from .core.types import ResourceLimit,MAX_BYTES
    results=[]; used=0
    for row in iter_sweep(project,param,values,cancel):
        if row[1] is not None:
            used+=_bytes(dict(row[1].outputs))
            if used>MAX_BYTES: raise ResourceLimit("retained sweep budget; use iter_sweep")
        results.append(row)
    return results

def measurements(run):
    """Report values derived from the completed experiment snapshot."""
    import numpy as np
    from .core.spectrum import spectral_metrics
    from .core.correlation import estimate_delay
    from .core.types import Signal
    from .core.spectrum import Spectrum
    from .core.timefreq import TimeFrequency
    from .core.filters import FilterSpec
    from .core.modulation import frequency_measurement
    from .project import canonical
    rows={}
    for id,v in run.outputs.items():
        if isinstance(v,Signal):
            rows[id]={"samples":v.n,"sample_rate_hz":float(v.clock.rate),"rms":float(np.sqrt(np.mean(abs(v.data)**2)))}
            if v.metadata.get("generator")=="tone": rows[id]["folded_hz"]=v.metadata["folded_hz"]
        elif isinstance(v,Spectrum): rows[id]={"channels":spectral_metrics(v),"enbw_hz":v.metadata["enbw_hz"],"bin_hz":v.metadata["bin_hz"]}
        elif isinstance(v,FilterSpec): rows[id]={"max_pole_radius":v.max_pole_radius,"delay_samples":v.delay_samples}
        elif isinstance(v,TimeFrequency): rows[id]={"frames":len(v.time_s),"valid_frames":int(v.valid_mask.sum()),"invertible":v.frame_metadata["invertible"]}
        elif isinstance(v,dict) and "ber" in v: rows[id]={k:v[k] for k in ("bits","errors","ber","ser","evm")}
        elif isinstance(v,tuple):
            lag,data=v; a=np.ma.asarray(abs(data[0]))
            rows[id]={"peak_lag_samples":int(lag[int(a.argmax())]) if a.count() and a.max()>0 else None}
    return rows

EXPLANATIONS={
"aliasing":"Sampling at 1500 Hz folds a 1000 Hz tone to 500 Hz; changing the clock changes the fold.",
"fourier":"The coherent-bin amplitude convention recovers peak, not RMS, sinusoidal amplitude.",
"leakage":"A Hann window lowers sidelobes at the cost of a wider main lobe; padding changes bin spacing, not observation duration.",
"noise-welch":"Welch averages linear segment densities. Overlapping segments are not independent replicates.",
"fir":"The symmetric 101-tap FIR has a 50-sample causal delay and a half-amplitude cutoff.",
"notch":"Stable SOS attenuate 50 Hz interference; causal startup transients remain in the data.",
"resampling":"Centered polyphase anti-alias filtering is offline; naive decimation intentionally folds out-of-band frequencies.",
"correlation":"Positive lag means the first signal is delayed relative to the second.",
"am":"For a spectrally separated message with modulation index at most one, the analytic envelope follows the message.",
"fm":"Phase increments use the left endpoint; discriminator samples correspond to interval starts.",
"chirp-stft":"Window length controls time/frequency localization; inversion uses complex coefficients, not displayed power.",
"qpsk":"Ideal Gray-coded symbols with rectangular pulses and seeded AWGN; no physical synchronization or RF hardware."}
