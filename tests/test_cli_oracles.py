import json
import numpy as np
from aethersignal import Project
from aethersignal.cli import main
from aethersignal.experiments import catalog
from aethersignal.export import restore_run

def test_cli_two_tone_and_exit_codes(tmp_path,monkeypatch):
    p=tmp_path/"space δοκιμή.asig"; catalog()["fourier"].save(p)
    out=tmp_path/"run"
    assert main(["run",str(p),"--out",str(out)])==0
    v=restore_run(out).outputs["x.out"]; n=np.arange(8000)
    expected=np.cos(2*np.pi*440/8000*n)+.5*np.cos(2*np.pi*660/8000*n)
    np.testing.assert_allclose(v.data[0],expected,atol=1e-12,rtol=0)
    assert main(["run",str(p),"--out",str(out)])==4
    bad=tmp_path/"invalid.asig"; bad.write_bytes(b"not a zip")
    assert main(["validate",str(bad)])==2
    d=catalog()["fourier"].document; next(n for n in d["nodes"] if n["id"]=="a")["params"]["n"]=2**22+1
    huge=tmp_path/"huge.asig"; Project.from_dict(d).save(huge)
    assert main(["validate",str(huge)])==5
    assert main(["run",str(huge),"--out",str(tmp_path/"huge")])==5
    assert not (tmp_path/"huge").exists()
    from aethersignal import Engine
    def interrupt(*a,**kw): raise KeyboardInterrupt
    monkeypatch.setattr(Engine,"run",interrupt)
    assert main(["run",str(p),"--out",str(tmp_path/"interrupted")])==5
    assert not (tmp_path/"interrupted").exists()
