import numpy as np
import pytest
from aethersignal import Clock,Signal
from aethersignal.core.types import UnitMismatch,ValidationError,add
from aethersignal.core import filters as f, generators as g, modulation as m, timefreq as t, spectrum as s, correlation as c

def test_calibration_and_unknown_unit():
    x=Signal([1,2],Clock(8000),("count",))
    y=x.calibrated(.25,-.1,("V",))
    np.testing.assert_allclose(y.data,[[.15,.4]])
    assert y.metadata["calibration"]["source_units"]==("count",)
    with pytest.raises(UnitMismatch): add(Signal([1],Clock(1),("unknown",)),Signal([2],Clock(1),("unknown",)))

def test_explicit_state_and_transients():
    f1=f.FilterSpec(1000,[[.5,0,0,1,-.5,0]],"sos")
    x=g.constant(Clock(1000),64)
    y=f.apply(x,f1,initial="explicit",state=[[[.5,0]]])
    np.testing.assert_allclose(y.data,1,atol=1e-12)
    assert y.metadata["filter"]["mode"]=="causal"
    with pytest.raises(ValidationError): f.apply(x,f1,initial="explicit",state=[0])
    x=g.tone(Clock(8000),16000,400)
    b=f.design_iir("butter",4,"lowpass",1000,8000)
    y=f.apply(x,b,mode="zero_phase")
    h=abs(f.response(b,[400])["response"][0])**2
    n=np.arange(1000,x.n-1000); amp=abs(2*np.mean(y.data[0,1000:-1000]*np.exp(-2j*np.pi*400*n/8000)))
    assert amp==pytest.approx(h,rel=.005)
    assert y.metadata["filter"]["effective_magnitude"]=="abs(H)^2"

def test_stft_frame_direct():
    rng=np.random.default_rng(42); a=rng.normal(size=512)+1j*rng.normal(size=512)
    z=t.stft(Signal(a,Clock(1000)),length=32,hop=8,nfft=33)
    j=int(np.flatnonzero(z.valid_mask)[3])
    center=round(z.time_s[j]*1000); w=np.array(z.frame_metadata["window"])
    segment=a[center-16:center+16]*w
    # ShortTimeFFT phase_shift=0 moves the center to index zero before DFT.
    padded=np.zeros(33,dtype=complex); padded[:32]=segment
    expected=np.fft.fftshift(np.array([sum(padded[n]*np.exp(-2j*np.pi*k*(n-16)/33) for n in range(33)) for k in range(33)]))
    np.testing.assert_allclose(z.coefficients[0,:,j],expected,atol=1e-10,rtol=1e-10)

def test_measurement_masks_and_lag_ties():
    x=Signal([1+0j,0,1j,1j],Clock(1000))
    y=m.frequency_measurement(x)
    assert list(y["frequency_hz"].mask[0])==[True,True,False]
    x=g.impulse(Clock(100),32,17); y=g.impulse(Clock(100),32,0)
    assert c.estimate_delay(x,y)[0]["lag_samples"]==17
    p=s.periodogram(g.tone(Clock(1000),1000,100))
    assert s.spectral_metrics(p)[0]["integrated_power"]==pytest.approx(.5)
