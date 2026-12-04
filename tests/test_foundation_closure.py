import json, os, stat, zipfile
from fractions import Fraction
import numpy as np
import pytest
from aethersignal import Clock,Signal,Engine,Project
from aethersignal.core.types import ValidationError,ResourceLimit,Cancelled
from aethersignal.experiments import catalog,make,node,edge,tone
from aethersignal.project import strict_json

def test_normalized_defaults_and_order():
    p=catalog()["fourier"]; d=p.document
    d["nodes"].reverse(); d["edges"].reverse()
    n=next(n for n in d["nodes"] if n["id"]=="a")
    n["params"].pop("phase_rad"); n["params"]["fs"]={"num":16000,"den":2}
    q=Project.from_dict(d)
    assert p.hash==q.hash
    assert Engine().run(p).manifest["node_hashes"]==Engine().run(q).manifest["node_hashes"]

def test_fanout_and_unreachable(monkeypatch):
    from aethersignal.engine import REGISTRY
    from aethersignal.core import generators as g
    original=REGISTRY["tone"]; count=[]
    def wrapped(p,i,s,n):
        count.append(n); return original[2](p,i,s,n)
    monkeypatch.setitem(REGISTRY,"tone",(original[0],original[1],wrapped,original[3],original[4]))
    p=make("fan","fanout",[tone("a",440),tone("unused",200),node("x","add"),node("y","multiply")],[edge("a","x","x"),edge("a","x","y"),edge("a","y","x"),edge("a","y","y")],["x","y"])
    run=Engine().run(p)
    assert count==["a"]
    a=g.tone(Clock(8000),8000,440).data
    np.testing.assert_allclose(run.outputs["x.out"].data,2*a)
    np.testing.assert_allclose(run.outputs["y.out"].data,a*a)
    with pytest.raises(Cancelled):
        flag=[False]
        Engine().run(p,cancel=lambda:flag[0],progress=lambda a,b:flag.__setitem__(0,True))

def test_atomic_replace_failure(tmp_path,monkeypatch):
    p=catalog()["fourier"]; f=tmp_path/"space δοκιμή.asig"; p.save(f)
    original=f.read_bytes()
    def fail(*a): raise OSError("injected replace failure")
    monkeypatch.setattr(os,"replace",fail)
    with pytest.raises(OSError): p.save(f,overwrite=True)
    assert f.read_bytes()==original
    assert not list(tmp_path.glob(".aethersignal-*"))

@pytest.mark.parametrize("kind",["case","duplicate","symlink","ratio","absolute"])
def test_archive_attacks(tmp_path,kind):
    f=tmp_path/"bad.asig"; data=catalog()["fourier"]._canonical
    with zipfile.ZipFile(f,"w",compression=zipfile.ZIP_DEFLATED) as z:
        z.writestr("project.json",data)
        if kind=="case": z.writestr("PROJECT.JSON",data)
        elif kind=="duplicate": z.writestr("project.json",data)
        elif kind=="symlink":
            m=zipfile.ZipInfo("arrays/link.npy"); m.create_system=3; m.external_attr=(stat.S_IFLNK|0o777)<<16; z.writestr(m,"/tmp/no")
        elif kind=="ratio": z.writestr("arrays/bomb.npy",b"0"*2**20)
        else: z.writestr("/absolute",b"x")
    with pytest.raises((ValidationError,ResourceLimit)): Project.load(f)

@pytest.mark.parametrize("rate",[(0,1),(-1,1),(1,0),(1,-1),(2**63,1)])
def test_bad_clocks(rate):
    with pytest.raises(ValidationError): Clock(*rate)

def test_signal_bounds():
    with pytest.raises(ValidationError): Clock(1,t0=Fraction(2**63))
    with pytest.raises(ValidationError): Signal([1,2],Clock(1,t0=Fraction(2**63-1)))
    with pytest.raises(ValidationError): Signal([1],Clock(1),channels=("a","a"))
    with pytest.raises(ValidationError): Signal(np.array([object()]),Clock(1))
    with pytest.raises(ResourceLimit): Signal(np.zeros((17,1)),Clock(1))
    with pytest.raises(ValidationError): Clock(1).converted(1,0)
    with pytest.raises(ValidationError): strict_json(b'{"x":1e999}')
