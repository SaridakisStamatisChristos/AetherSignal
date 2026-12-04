from fractions import Fraction
import numpy as np
import pytest
from aethersignal import Engine
from aethersignal.experiments import catalog
from aethersignal.presentation import SceneSpec
from aethersignal.core.types import Cancelled,ValidationError
from aethersignal.export import render_movie

def test_scene_oracle():
    run=Engine().run(catalog()["chirp-stft"])
    scene=SceneSpec.from_run(run,"chirp",5,30,(1920,1080))
    assert scene.frame_count==150
    x=run.outputs["x.out"]
    for i in [0,75,149]:
        state=scene.frame(run,i)
        t=Fraction(i,149)*x.last_time
        j=int(round(t*x.clock.rate))
        assert state["cursor_time_s"]==float(t)
        assert state["signals"]["x.out"]["index"]==j
        assert state["signals"]["x.out"]["real"][0]==x.data[0,j]
        tf=run.outputs["t.out"]; k=int(np.argmin(abs(tf.time_s-float(t))))
        assert state["stft"]["t.out"]["index"]==k
        assert state["stft"]["t.out"]["time_s"]==tf.time_s[k]

def test_cancel_before_publication(tmp_path):
    r=Engine().run(catalog()["chirp-stft"])
    p=tmp_path/"run"
    with pytest.raises(Cancelled): r.export(p,cancel=lambda:True)
    assert not p.exists() and not list(tmp_path.glob(".asig-run-*"))
    p=tmp_path/"film.mp4"
    with pytest.raises(Cancelled): render_movie(r,p,cancel=lambda:True)
    assert not p.exists()
    with pytest.raises(ValidationError): SceneSpec.from_run(r,"chirp",5,30,(641,360))
