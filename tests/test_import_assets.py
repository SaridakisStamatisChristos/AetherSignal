import numpy as np
import pytest
from aethersignal import Clock,Signal,Project,Engine
from aethersignal.core.types import ValidationError
from aethersignal.project import bounded_npy
from aethersignal.export import restore_run

def test_import_project_and_run(tmp_path):
    s=Signal(np.array([[1+1j,2-3j],[0,2]]),Clock(44100,1),("V","Pa"))
    p=Project.from_signal(s)
    f=tmp_path/"test.asig"; p.save(f)
    p=Project.load(f); run=Engine().run(p)
    assert run.outputs["source.out"].digest()==s.digest()
    out=tmp_path/"run"; run.export(out,("npz",))
    assert restore_run(out).outputs["source.out"].digest()==s.digest()
    d=p.document; d["assets"][0]["sha256"]="0"*64
    with pytest.raises(ValidationError): p.edited(d)

def test_bad_npy_shape():
    import io
    from numpy.lib import format
    f=io.BytesIO()
    format.write_array_header_1_0(f,{"descr":"<f8","fortran_order":False,"shape":(10**12,)})
    with pytest.raises(ValidationError): bounded_npy(f.getvalue())

def test_immutable_metadata():
    from aethersignal.experiments import catalog
    result=Engine().run(catalog()["fourier"])
    with pytest.raises(TypeError): result.manifest["status"]="fake"
    with pytest.raises(TypeError): result.outputs["s.out"].metadata["n"]=0
