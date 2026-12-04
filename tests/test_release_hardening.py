import numpy as np
import pytest
from fractions import Fraction
from aethersignal import Clock,Signal,Engine,Project
from aethersignal.core import filters as f, generators as g, timefreq as t, correlation as c, modulation as m
from aethersignal.core.types import ValidationError,NumericalError
from aethersignal.experiments import make,node,tone,edge,catalog,iter_sweep

def test_invalid_unreachable_parameters_rejected():
    p=make("p","schema",[tone("a",1),node("bad","noise",fs={"num":8000},n=4,sigma=-1)],[],["a"])
    assert Engine().diagnostics(p)[0]["code"]=="PARAMETER"
    with pytest.raises(ValidationError,match="bad"): Engine().run(p)

def test_rational_filter_rate():
    fs={"num":16000,"den":3}
    for filter in (f.design_fir(11,100,fs),f.design_iir("butter",3,"lowpass",100,fs),f.notch(100,30,fs)):
        assert filter.fs==Fraction(16000,3)

def test_large_origin_frame_validity():
    x=Signal(np.arange(128.),Clock(1000,t0=Fraction(2**52)))
    z=t.stft(x,length=16,hop=4)
    assert np.unique(z.time_s).size<len(z.time_s)  # Float coordinates collapse; index validity must not.
    indices=np.arange(z.frame_metadata["p_min"],z.frame_metadata["p_max"])*4
    np.testing.assert_array_equal(z.valid_mask,(indices>=8)&(indices+8<=128))
    np.testing.assert_allclose(t.istft(z).data,x.data,atol=1e-10)

def test_overflow_is_numerical_failure():
    x=Signal([1e200,1e200],Clock(8))
    with np.errstate(over="ignore",invalid="ignore"):
        with pytest.raises(NumericalError): c.metrics(x)
        with pytest.raises(NumericalError): c.convolution(x,x)
        with pytest.raises(NumericalError): t.stft(Signal(np.full(128,1e200),Clock(1000)),length=16,hop=4)

@pytest.mark.parametrize("kind",["square","triangle","saw"])
def test_periodic_harmonics(kind):
    x=g.waveform(Clock(128),128,4,kind=kind,bandlimited=True,harmonics=3)
    theta=2*np.pi*4*np.arange(128)/128
    if kind=="square": expected=4/np.pi*(np.sin(theta)+np.sin(3*theta)/3)
    elif kind=="triangle": expected=-8/np.pi**2*(np.cos(theta)+np.cos(3*theta)/9)
    else: expected=-2/np.pi*(np.sin(theta)+np.sin(2*theta)/2+np.sin(3*theta)/3)
    np.testing.assert_allclose(x.data[0],expected,atol=1e-12)
    with pytest.raises(ValidationError): g.waveform(Clock(128),128,64,kind=kind,bandlimited=True)

def test_fm_mapping_and_sweep():
    x=g.tone(Clock(8000),8000,123,mode="complex")
    np.testing.assert_allclose(m.instantaneous_frequency(x).data,123,atol=1e-8)
    bits=np.array([0,0,0,1,1,1,1,0])
    z=m.symbols(bits)
    np.testing.assert_allclose(z,(np.array([1+1j,1-1j,-1-1j,-1+1j]))/np.sqrt(2))
    np.testing.assert_array_equal(m.decide(z),bits)
    for v,run,error in iter_sweep(catalog()["am"],"y.mu",[.2,.5,.8,2]):
        if v==2: assert error and run is None
        else: assert run.outputs["s.out"].values[0,900]==pytest.approx(v/2,abs=1e-8)

def test_zero_phase_interior_amplitude():
    x=g.tone(Clock(8000),8000,800)
    filt=f.design_iir("butter",4,"lowpass",1000,8000)
    y=f.apply(x,filt,mode="zero_phase")
    n=np.arange(1000,7000)
    actual=abs(2*np.mean(y.data[0,n]*np.exp(-2j*np.pi*800*n/8000)))
    expected=abs(f.response(filt,[800])["response"][0])**2
    assert actual==pytest.approx(expected,rel=.005)
