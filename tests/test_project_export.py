import json, zipfile
from pathlib import Path
import numpy as np
import pytest
from aethersignal import Clock,Signal,Project,Engine
from aethersignal.experiments import catalog,sweep
from aethersignal.export import save_signal,load_signal,write_csv,read_csv,write_wav,read_wav,inspect_run,export_exchange,import_exchange,render_movie
from aethersignal.core.types import ValidationError,Cancelled
from aethersignal.project import strict_json

def test_project_roundtrip(tmp_path):
    p=catalog()["chirp-stft"]; path=tmp_path/"δοκιμή project.asig"; p.save(path)
    assert Project.load(path).hash==p.hash
    with pytest.raises(FileExistsError): p.save(path)
    before=path.read_bytes()
    d=p.document; d["root_seed"]=22; Project.from_dict(d).save(path,overwrite=True)
    assert before!=path.read_bytes()
    with pytest.raises(ValidationError): strict_json(b'{"x":1,"x":2}')
    with pytest.raises(ValidationError): strict_json(b'{"x":NaN}')
    z=tmp_path/"evil.asig"
    with zipfile.ZipFile(z,"w") as f: f.writestr("../bad","oops")
    with pytest.raises(ValidationError): Project.load(z)
    assert not (tmp_path.parent/"bad").exists()

def test_graph_rejects_bad_edges_and_cancel():
    d=catalog()["fourier"].document; d["edges"].append(d["edges"][0])
    with pytest.raises(ValidationError): Engine().validate(Project.from_dict(d))
    with pytest.raises(Cancelled): Engine().run(catalog()["fourier"],cancel=lambda:True)
    d=catalog()["fourier"].document; next(n for n in d["nodes"] if n["id"]=="b")["params"]["fs"]={"num":4000}
    with pytest.raises(ValidationError): Engine().run(Project.from_dict(d))

def test_signal_files(tmp_path):
    from fractions import Fraction
    x=Signal([[1+2j,-3+4j],[.1+.2j,3-4j]],Clock(44100,1,Fraction(1,3)),("V","Pa"),("left","right"))
    p=tmp_path/"x.npz"; save_signal(x,p); y=load_signal(p)
    assert x.digest()==y.digest()
    p=tmp_path/"x.csv"; write_csv(x,p); y=read_csv(p)
    assert x.digest()==y.digest()
    p=tmp_path/"exchange"; export_exchange(x,p)
    assert import_exchange(p).digest()==x.digest()
    (p/"signal.npz").write_bytes(b"corrupt")
    with pytest.raises(ValidationError): import_exchange(p)
    x=Signal(np.linspace(-.9,.9,200),Clock(8000))
    p=tmp_path/"x.wav"; write_wav(x,p,mode="int16")
    np.testing.assert_allclose(read_wav(p).data,x.data,atol=1/32768)

def test_smoke_export(tmp_path):
    run=Engine().run(catalog()["fourier"])
    path=tmp_path/"out"; run.export(path,("npz","csv","svg","png"))
    assert inspect_run(path)["run_id"]==run.run_id
    from xml.etree import ElementTree as ET
    root=ET.parse(path/"figure.svg").getroot()
    assert root.tag.endswith("svg") and any(x.tag.endswith("path") for x in root.iter())
    from PIL import Image
    with Image.open(path/"figure.png") as im: assert im.size==(1920,1080)
    with pytest.raises(FileExistsError): run.export(path)
    (path/"figure.svg").write_bytes(b"bad")
    with pytest.raises(ValidationError): inspect_run(path)

def test_movie(tmp_path):
    p=tmp_path/"movie.mp4"
    out=render_movie(Engine().run(catalog()["chirp-stft"]),p,duration=.5,fps=8,size=(640,360))
    assert out["frames"]==4 and p.stat().st_size>1000

def test_sweep_partial():
    p=catalog()["am"]; result=sweep(p,"y.mu",[.2,.5,2])
    assert result[0][1] is not None and result[1][1] is not None and result[2][2]
    for v,run,_ in result[:2]: assert run.outputs["s.out"].values[0,900]==pytest.approx(v/2,abs=1e-8)
