import json,os,struct
import numpy as np
import pytest
from aethersignal import Project,Engine,Clock,Signal
from aethersignal.experiments import catalog,make,node,edge,tone
from aethersignal.core.types import ValidationError
from aethersignal.export import write_csv,read_csv,write_npy,read_npy,read_wav,inspect_run,restore_run

def test_migration_original_preserved(tmp_path):
    d=catalog()["fourier"].document; d["schema"]="aethersignal.project/0.9"; d.pop("root_seed")
    source=tmp_path/"old.json"; source.write_text(json.dumps(d),encoding="utf-8"); before=source.read_bytes()
    target=tmp_path/"new.asig"; p=Project.migrate_file(source,target)
    assert source.read_bytes()==before
    assert Project.load(target).hash==p.hash
    assert p.document["extensions"]["aethersignal.migration"]["source_schema"].endswith("0.9")
    with pytest.raises(ValidationError): Project.migrate_file(source,source)

@pytest.mark.parametrize("ext,write,read",[("csv",write_csv,read_csv),("npy",write_npy,read_npy)])
def test_pair_rollback(tmp_path,monkeypatch,ext,write,read):
    p=tmp_path/("signal."+ext); x=Signal([1,2],Clock(7)); write(x,p)
    before=p.read_bytes(); side=p.with_suffix(p.suffix+".json"); meta=side.read_bytes()
    original=os.replace
    def fail(src,dst):
        if str(dst)==str(side) and os.path.basename(src)=="1": raise OSError("injected sidecar failure")
        return original(src,dst)
    monkeypatch.setattr(os,"replace",fail)
    with pytest.raises(OSError): write(Signal([3,4],Clock(7)),p,overwrite=True)
    assert p.read_bytes()==before and side.read_bytes()==meta
    assert read(p).digest()==x.digest()

def test_run_identity_and_overwrite(tmp_path):
    run=Engine().run(catalog()["fourier"]); p=tmp_path/"run"; run.export(p)
    run.export(p,overwrite=True); assert restore_run(p).run_id==run.run_id
    from aethersignal.project import canonical,strict_json
    manifest=p/"run.json"
    assert inspect_run(p)["run_id"]==run.run_id
    m=strict_json(manifest.read_bytes())
    assert canonical(m)==manifest.read_bytes()
    m["root_seed"]+=1
    manifest.write_bytes(canonical(m))
    with pytest.raises(ValidationError,match="identity"): inspect_run(p)

def test_wav_24bit_provenance(tmp_path):
    samples=b"\x00\x00\x40\x00\x00\xc0"
    fmt=struct.pack("<HHIIHH",1,1,8000,24000,3,24)
    body=b"WAVEfmt "+struct.pack("<I",len(fmt))+fmt+b"data"+struct.pack("<I",len(samples))+samples
    p=tmp_path/"24.wav"; p.write_bytes(b"RIFF"+struct.pack("<I",len(body))+body)
    s=read_wav(p); assert s.metadata["wav"]["declared_bits"]==24
    np.testing.assert_allclose(s.data,[[.5,-.5]])

def test_diagnostics_and_convolution_graph(tmp_path):
    p=make("c","convolution",[tone("a",2,n=8),tone("b",3,n=8),node("c","convolution_details",mode="same")],[edge("a","c","x")],["c"])
    assert Engine().diagnostics(p)[0]["code"]=="MISSING_INPUT"
    d=p.document; d["edges"].append(edge("b","c","y"))
    r=Engine().run(p.edited(d)); assert r.outputs["c.out"]["crop_start"]==3
    target=tmp_path/"r"; r.export(target); assert restore_run(target).outputs["c.out"]["units"]==("1",)

def test_overwrite_refuses_unrelated_files(tmp_path):
    run=Engine().run(catalog()["fourier"]); p=tmp_path/"run"; run.export(p)
    (p/"personal.txt").write_text("keep")
    with pytest.raises(ValidationError,match="unrelated"): run.export(p,overwrite=True)
    assert (p/"personal.txt").read_text()=="keep"

def test_all_examples_schema_and_cli(tmp_path):
    from aethersignal.cli import main
    for name,p in catalog().items():
        assert Engine().diagnostics(p)==[],name
        f=tmp_path/(name+".asig"); p.save(f)
        assert main(["validate",str(f),"--json"])==0
        assert main(["run",str(f),"--out",str(tmp_path/name)])==0
        assert restore_run(tmp_path/name).manifest["project"]["project_id"]==name
