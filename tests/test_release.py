"""Release evidence: actual 150-frame 1080p output and guarded local computation."""
import json,os,socket,time
from pathlib import Path
import pytest
from aethersignal import Engine
from aethersignal.experiments import catalog
from aethersignal.export import render_movie,restore_run

def test_offline_python_guard(tmp_path,monkeypatch):
    def denied(*a,**kw): raise AssertionError("unexpected network operation")
    monkeypatch.setattr(socket.socket,"connect",denied)
    monkeypatch.setattr(socket,"create_connection",denied)
    monkeypatch.setattr(socket,"getaddrinfo",denied)
    r=Engine().run(catalog()["chirp-stft"])
    p=tmp_path/"run"; r.export(p,("npz","svg","png"))
    assert restore_run(p).run_id==r.run_id

def test_release_movie(tmp_path):
    if os.environ.get("AETHERSIGNAL_RELEASE")!="1":
        # Fast development lane is explicit; release lane always enables this test.
        return
    root=Path(os.environ.get("AETHERSIGNAL_EVIDENCE",str(tmp_path))); root.mkdir(parents=True,exist_ok=True)
    r=Engine().run(catalog()["chirp-stft"]); p=root/"chirp-1080p.mp4"
    start=time.perf_counter(); result=render_movie(r,p,5,30,(1920,1080))
    result["wall_seconds"]=time.perf_counter()-start
    assert result["frames"]==150 and result["width"]==1920 and result["height"]==1080
    (root/"movie.json").write_text(json.dumps(result,indent=2))
