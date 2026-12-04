import numpy as np
import pytest
from aethersignal import Clock,Signal,Engine
from aethersignal.core import filters as f,resampling as r, generators as g,spectrum as s,correlation as c,modulation as m
from aethersignal.core.types import ValidationError
from aethersignal.experiments import catalog,measurements
from aethersignal.export import write_npy,read_npy

@pytest.mark.parametrize("kind",["butter","cheby1","cheby2","ellip"])
def test_sos_independent_response(kind):
    b=f.design_iir(kind,4,"lowpass",1000,8000)
    hz=np.array([0.,400.,1000.,2000.,3900.]); z=np.exp(-2j*np.pi*hz/8000)
    expected=np.ones_like(z)
    for row in b.coefficients:
        expected*=(row[0]+row[1]*z+row[2]*z*z)/(row[3]+row[4]*z+row[5]*z*z)
    np.testing.assert_allclose(f.response(b,hz)["response"],expected,atol=1e-12,rtol=1e-10)
    assert b.max_pole_radius<1

@pytest.mark.parametrize("btype,cutoff",[("lowpass",1000),("highpass",1000),("bandpass",[1000,2000]),("bandstop",[1000,2000])])
def test_fir_direct_response_delay(btype,cutoff):
    b=f.design_fir(101,cutoff,8000,btype)
    hz=np.array([300.,1500.,3000.]); z=np.exp(-2j*np.pi*hz/8000)
    expected=np.array([sum(v*x**k for k,v in enumerate(b.coefficients)) for x in z])
    out=f.response(b,hz)
    np.testing.assert_allclose(out["response"],expected,atol=1e-12)
    valid=abs(expected)>1e-6
    np.testing.assert_allclose(out["group_delay_samples"][valid],50,atol=1e-7)
    np.testing.assert_allclose(f.impulse_step(b,128)["step"][0,:101],np.cumsum(b.coefficients),atol=1e-12)

@pytest.mark.parametrize("up,down",[(2,3),(3,2),(4,6)])
def test_resample_direct(up,down):
    from fractions import Fraction
    ratio=Fraction(up,down); L,M=ratio.numerator,ratio.denominator
    x=Signal([1+2j,3,-2j,2],Clock(7,3))
    h=np.array([.1,.2,.4,.2,.1])
    y=r.resample(x,up,down,window=h)
    u=np.zeros(x.n*L,dtype=complex); u[::L]=x.data[0]
    direct=np.convolve(u,h*L)
    expected=direct[len(h)//2:len(h)//2+y.n*M:M]
    np.testing.assert_allclose(y.data[0],expected,atol=1e-12)
    assert y.clock.rate==x.clock.rate*ratio
    assert y.metadata["resampling"]["fir_taps"]==tuple(h)

def test_shift_power_and_convolution():
    x=Signal([1+2j,3,4j],Clock(9))
    p=s.spectrum(x,nfft=7,sides="two",shift=True,mode="power")
    assert np.all(np.diff(p.frequency_hz)>0)
    assert np.sum(p.values)==pytest.approx(np.mean(abs(x.data)**2))
    np.testing.assert_allclose(s.inverse(p),x.data,atol=1e-12)
    y=Signal([2,4,1,7],Clock(9))
    full=np.convolve(x.data[0],y.data[0])
    for mode in ("full","same","valid"):
        out=c.convolution_result(x,y,mode)
        k=out["crop_start"]; np.testing.assert_allclose(out["values"][0],full[k:k+out["values"].shape[-1]])
    lag,v=c.correlation(Signal([0,0],Clock(9)),Signal([0,0],Clock(9)),normalization="coefficient")
    assert v.mask.all()

def test_experiment_invariants():
    cat=catalog()
    runs={id:Engine().run(p) for id,p in cat.items()}
    assert measurements(runs["aliasing"])["s.out"]["channels"][0]["peak_hz"]==500
    p=runs["fourier"].outputs["s.out"]
    assert p.values[0,440]==pytest.approx(1,abs=1e-10)
    assert p.values[0,660]==pytest.approx(.5,abs=1e-10)
    assert runs["leakage"].outputs["hann.out"].metadata["enbw_hz"]==pytest.approx(1.5)
    assert runs["fir"].outputs["f.out"].delay_samples==50
    assert measurements(runs["correlation"])["r.out"]["peak_lag_samples"]==17
    x=runs["notch"].outputs["y.out"]; n=np.arange(2000,x.n)
    amplitude=lambda hz: abs(2*np.mean(x.data[0,2000:]*np.exp(-2j*np.pi*hz*n/1000)))
    assert amplitude(50)<10**(-30/20)
    assert 20*np.log10(amplitude(100))>-1
    assert runs["resampling"].outputs["y.out"].clock.rate==16000
    np.testing.assert_allclose(runs["am"].outputs["e.out"].data,1+.5*runs["am"].outputs["x.out"].data,atol=1e-8)
    np.testing.assert_allclose(runs["fm"].outputs["f.out"].data,1000+100*runs["fm"].outputs["x.out"].data[:,:-1],rtol=1e-9)
    z=runs["chirp-stft"]; np.testing.assert_allclose(z.outputs["x.out"].data,z.outputs["y.out"].data,atol=1e-10)
    assert 0<=runs["qpsk"].outputs["q.out"]["ber"]<.1
    x=runs["noise-welch"].outputs["x.out"].data[0]; p=runs["noise-welch"].outputs["s.out"]
    w=.5-.5*np.cos(2*np.pi*np.arange(1024)/1024)
    expected=np.mean([np.sum(abs(x[i:i+1024]*w)**2)/np.sum(w*w) for i in range(0,len(x)-1024+1,512)])
    assert p.values.sum()*p.metadata["bin_hz"]==pytest.approx(expected,rel=1e-10)

def test_npy_explicit_clock_and_sidecar(tmp_path):
    x=Signal([1+2j,3],Clock(7,3),("V",))
    p=tmp_path/"x.npy"; write_npy(x,p)
    assert read_npy(p).digest()==x.digest()
    p.with_suffix(".npy.json").unlink()
    with pytest.raises(ValidationError): read_npy(p)
    assert read_npy(p,x.clock,x.units).digest()==x.digest()
