import numpy as np
import pytest
from fractions import Fraction
from aethersignal import Clock,Signal,Engine
from aethersignal.core import correlation as c, generators as g, timefreq as t,filters as f
from aethersignal.core.types import ValidationError,UnitMismatch
from aethersignal.experiments import catalog
from aethersignal.presentation import SceneSpec
from aethersignal.exchange import mathematical_filter,grid_sweep
from aethersignal.export import render_movie,export_exchange_record,import_exchange_record

@pytest.mark.parametrize("scale",[1e-200,1.,1e200])
def test_coefficient_normalization_dynamic_range(scale):
    x=Signal(np.array([1.,2.,-3.])*scale,Clock(8))
    lag,v=c.correlation(x,x,"coefficient")
    assert not v.mask.any()
    np.testing.assert_allclose(v[0],np.correlate([1.,2.,-3.],[1.,2.,-3.],"full")/14,atol=1e-12)

def test_broadcast_and_units():
    from aethersignal.core.types import add
    with pytest.raises(ValidationError): add(Signal([[1,2],[3,4]],Clock(8)),Signal([1,2],Clock(8)))
    with pytest.raises(UnitMismatch): add(Signal([1],Clock(8),("Pa",)),Signal([1],Clock(8),("V",)))

def test_step_uniform_and_replay():
    np.testing.assert_array_equal(g.impulse(Clock(8),8,3,step=True).data[0],[0,0,0,1,1,1,1,1])
    a=g.noise(Clock(8000),100000,seed=45,distribution="uniform",sigma=2).data[0]
    assert np.max(abs(a))<=2*np.sqrt(3)
    assert np.var(a)==pytest.approx(4,rel=.03)
    assert abs(a.mean())<10/np.sqrt(len(a))

def test_movie_window_tracks():
    r=Engine().run(catalog()["chirp-stft"])
    scene=SceneSpec.from_run(r,"chirp",5,30,(1920,1080)); frame=scene.frame(r,75)
    item=frame["stft"]["t.out"]; tf=r.outputs["t.out"]; m=tf.frame_metadata
    center=(m["p_min"]+item["index"])*m["hop"]
    assert item["window_start_sample"]==center-m["window_mid"]
    assert item["window_end_sample_exclusive"]-item["window_start_sample"]==len(m["window"])
    assert item["window_start_s"]==pytest.approx(item["window_start_sample"]/8000)

def test_movie_encoder_failure_no_publication(tmp_path,monkeypatch):
    import subprocess
    r=Engine().run(catalog()["chirp-stft"])
    def fail(*a,**kw): raise OSError("injected encoder launch failure")
    monkeypatch.setattr(subprocess,"Popen",fail)
    p=tmp_path/"film.mp4"
    with pytest.raises(OSError): render_movie(r,p,1,2,(640,360))
    assert not p.exists() and not list(tmp_path.iterdir())

def test_named_grid_and_math_coefficients(tmp_path):
    a=grid_sweep([[1],[2]],[[.25],[.5]],42,["complete","failed"],["1"],["gain"],["rms"])
    p=tmp_path/"grid"; export_exchange_record(a,p,"sweep")
    b=import_exchange_record(p); assert b["parameter_names"]==("gain",) and b["metric_names"]==("rms",)
    filt=mathematical_filter([.5],[1,-.5],Clock(8000))
    y=f.apply(Signal(np.ones(20),Clock(8000)),filt)
    np.testing.assert_allclose(y.data[0],1-.5**np.arange(1,21),atol=1e-12)
    with pytest.raises(ValidationError): mathematical_filter([1],[1,-1.1],Clock(8000))
