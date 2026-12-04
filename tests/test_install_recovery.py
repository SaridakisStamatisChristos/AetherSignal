import json,sys,subprocess
from pathlib import Path
import importlib.util
import pytest

def installer():
    spec=importlib.util.spec_from_file_location("install_profile",Path(__file__).resolve().parents[1]/"tools/install_profile.py")
    mod=importlib.util.module_from_spec(spec); spec.loader.exec_module(mod); return mod

def test_install_failure_restores_old_venv(tmp_path):
    root=tmp_path/"space δοκιμή"; root.mkdir()
    target=root/".venv"; target.mkdir(); (target/"pyvenv.cfg").write_text("old"); (target/"marker").write_text("keep")
    calls=[]
    def runner(args,**kw):
        calls.append(args)
        if args[1:3]==["-m","venv"]:
            target.mkdir(); (target/"pyvenv.cfg").write_text("new")
        else: raise subprocess.CalledProcessError(1,args)
    with pytest.raises(subprocess.CalledProcessError): installer().install(root,"core",runner=runner)
    assert (target/"marker").read_text()=="keep"
    assert (target/"pyvenv.cfg").read_text()=="old"
    assert not (root/".venv.previous").exists()
    assert not (root/".aethersignal-install.lock").exists()
    assert len(calls)==2

def test_wheelhouse_invalid_profile_before_touch(tmp_path):
    root=tmp_path/"work"; root.mkdir()
    target=root/".venv"; target.mkdir(); (target/"pyvenv.cfg").write_text("old")
    wh=tmp_path/"wheelhouse"; wh.mkdir()
    (wh/"manifest.json").write_text(json.dumps({"schema":"aethersignal.wheelhouse/1","profile":"studio"}))
    with pytest.raises(ValueError,match="profile"): installer().install(root,"core",wheelhouse=wh)
    assert (target/"pyvenv.cfg").read_text()=="old"

def test_doctor_missing_encoder(monkeypatch):
    from aethersignal.cli import doctor
    import shutil
    monkeypatch.setattr(shutil,"which",lambda name:None)
    r=doctor("core"); assert r["profile_ready"] and not r["movie_ready"]
    assert set(r["missing_capabilities"])>={"ffmpeg","ffprobe"}
