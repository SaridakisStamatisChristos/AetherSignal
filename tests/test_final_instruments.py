import numpy as np
import pytest
from aethersignal import Clock,Engine
from aethersignal.core import generators as g,modulation as m,filters as f,timefreq as t
from aethersignal.core.types import ValidationError,ClockMismatch
from aethersignal.experiments import catalog

def test_am_alias_diagnostic():
    x=g.tone(Clock(8000),8000,1000)
    with pytest.raises(ValidationError): m.am(x,3500)
    y=m.am(x,3500,allow_alias=True); assert y.metadata["modulation"]["alias_risk"]
    z=m.am(x,2000,mu=.2,suppressed=True)
    np.testing.assert_allclose(z.data,.2*x.data*np.cos(2*np.pi*2000*np.arange(x.n)/8000),atol=1e-12)

def test_ridge_and_filter_comparison():
    x=g.tone(Clock(8000),8192,1000)
    tf=t.stft(x,length=256,hop=64)
    r=t.ridge(tf)
    assert np.all(r["frequency_hz"].compressed()==1000)
    np.testing.assert_array_equal(r["frequency_hz"].mask,~tf.valid_mask)
    a=f.design_fir(101,1000,8000); b=f.design_iir("butter",4,"lowpass",1000,8000)
    c=f.compare_filters(a,b,[1000])
    assert abs(c["first"][0])==pytest.approx(.5,abs=.01)
    assert abs(c["second"][0])==pytest.approx(2**-.5)
    with pytest.raises(ClockMismatch): f.compare_filters(a,f.design_fir(101,1000,4000))
