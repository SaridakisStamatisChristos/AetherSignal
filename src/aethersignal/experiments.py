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

def sweep(project,param,values,cancel=None):
    if len(values)>256 or not values: raise ValidationError("sweep requires 1–256 values")
    node_id,field=param.split(".",1)
    results=[]
    for i,value in enumerate(values):
        if cancel and cancel(): raise Cancelled("sweep cancelled")
        d=project.document
        matches=[n for n in d["nodes"] if n["id"]==node_id and field in n["params"]]
        if len(matches)!=1: raise ValidationError("unknown sweep parameter")
        matches[0]["params"][field]=value
        from .project import digest
        d["root_seed"]=int(digest([d["root_seed"],param,i,value])[:16],16)
        try: results.append((value,Engine().run(project.edited(d)),None))
        except (ValueError,RuntimeError) as e: results.append((value,None,str(e)))
    return results
