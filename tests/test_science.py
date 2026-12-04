import numpy as np
import pytest
from fractions import Fraction
from math import erfc,sqrt
from aethersignal import Clock,Signal,Engine,Project
from aethersignal.core import generators as g,spectrum as s,filters as f,resampling as r,modulation as m,timefreq as t,correlation as c
from aethersignal.core.types import ValidationError, NumericalError, ClockMismatch, add
from aethersignal.experiments import catalog

def test_clocks_immutable():
    rng=np.random.default_rng(42)
    for num,den in rng.integers(1,100000,size=(500,2)):
        clock=Clock(int(num),int(den))
        assert clock.rate==Fraction(int(num),int(den))
        assert clock.converted(160,147).rate==clock.rate*Fraction(160,147)
    a=np.array([1+2j,3+4j]); x=Signal(a,Clock(44100,t0=Fraction(2,3)),("V",))
    a[:]=0
    assert x.data[0,0]==1+2j
    with pytest.raises(ValueError): x.data.flags.writeable=True
    assert x.last_time==Fraction(2,3)+Fraction(1,44100)
    assert Signal([0],Clock(3)).duration==Fraction(1,3)
    with pytest.raises(ValidationError): Clock(0)
    with pytest.raises(NumericalError): Signal([np.nan],Clock(1))
    with pytest.raises(ClockMismatch): add(x,Signal([1,2],Clock(48000)))
    assert np.allclose(add(Signal([1],Clock(1),("V",)),Signal([500],Clock(1),("mV",))).data,1.5)

@pytest.mark.parametrize("n",[7,8,31,32])
@pytest.mark.parametrize("complex_input",[False,True])
def test_fft_direct_oracle(n,complex_input):
    rng=np.random.default_rng(n); a=rng.normal(size=n)
    if complex_input: a=a+1j*rng.normal(size=n)
    x=Signal(a,Clock(8000))
    M=n+3; actual=s.fft(x,nfft=M,sides="two")
    expected=np.array([sum(a[j]*np.exp(-2j*np.pi*k*j/M) for j in range(n)) for k in range(M)])
    np.testing.assert_allclose(actual.complex_coefficients[0],expected,atol=1e-11,rtol=1e-11)
    np.testing.assert_allclose(s.inverse(actual)[0],a,atol=1e-12)
    if not complex_input:
        z=s.fft(x,nfft=M,sides="one")
        np.testing.assert_allclose(s.inverse(z)[0],a,atol=1e-12)

@pytest.mark.parametrize("n",[7,8,31,32])
@pytest.mark.parametrize("window",["boxcar","hann"])
@pytest.mark.parametrize("complex_input",[False,True])
def test_parseval(n,window,complex_input):
    rng=np.random.default_rng(551); a=rng.normal(size=n)
    if complex_input: a=a+1j*rng.normal(size=n)
    w=np.ones(n) if window=="boxcar" else .5-.5*np.cos(2*np.pi*np.arange(n)/n)
    p=s.periodogram(Signal(a,Clock(1000)),window=window)
    assert np.isclose(p.values.sum()*p.metadata["bin_hz"],np.sum(abs(a*w)**2)/np.sum(w*w),rtol=1e-10)
    if window=="hann": assert np.isclose(p.metadata["enbw_hz"]/p.metadata["bin_hz"],1.5)

def test_endpoints_and_alias():
    for n,k in [(7,3),(8,4),(8,0),(32,5)]:
        x=g.tone(Clock(n),n,k,amplitude=2)
        p=s.spectrum(x,sides="one")
        assert p.values[0,k]==pytest.approx(2,abs=1e-10)
    x=g.tone(Clock(1500),1500,1000,allow_alias=True)
    p=s.spectrum(x)
    assert p.frequency_hz[np.argmax(p.values)]==500
    with pytest.raises(ValidationError): g.tone(Clock(1500),1500,1000)
    with pytest.raises(ValidationError): s.spectrum(g.tone(Clock(100),100,1,mode="complex"),sides="one")
    assert s.spectrum(Signal(np.zeros(8),Clock(8))).phase.mask.all()

def test_welch_direct():
    a=np.array([1.,2.,-3.,4.,5.,-6.,7.,8.])
    p=s.welch(Signal(a,Clock(8)),segment=4,hop=2,window="boxcar",sides="two")
    expected=[]
    for start in [0,2,4]:
        expected.append([abs(sum(a[start+j]*np.exp(-2j*np.pi*j*k/4) for j in range(4)))**2/32 for k in range(4)])
    np.testing.assert_allclose(p.values[0],np.mean(expected,axis=0),atol=1e-10)
    assert p.metadata["segments"]==3

def test_sources_and_noise():
    fs=8000;n=4096;x=g.chirp(Clock(fs),n,20,1000)
    tt=np.arange(n)/fs
    np.testing.assert_allclose(x.data[0],np.cos(2*np.pi*(20*tt+980*tt**2/(2*n/fs))),atol=1e-10)
    assert g.impulse(Clock(8),8,3).data[0,3]==1
    assert np.count_nonzero(g.impulse(Clock(8),8,3).data)==1
    for mode in ["real","complex"]:
        a=g.noise(Clock(fs),100000,seed=53,mode=mode).data[0]
        assert abs(a.mean())<5/np.sqrt(len(a))
        assert np.var(a)==pytest.approx(1,rel=.03)
        if mode=="complex": assert np.var(a.real)==pytest.approx(np.var(a.imag),rel=.05)
        np.testing.assert_array_equal(a,g.noise(Clock(fs),100000,seed=53,mode=mode).data[0])

def test_convolution_correlation():
    x=Signal([1,2],Clock(10)); h=Signal([3,4],Clock(10))
    np.testing.assert_array_equal(c.convolution(x,h)[0],[3,10,8])
    a=np.array([1+2j,2-3j,5]); b=np.array([2j,1])
    lag,v=c.correlation(Signal(a,Clock(10)),Signal(b,Clock(10)))
    expected=[sum(a[j+k]*np.conj(b[j]) for j in range(len(b)) if 0<=j+k<len(a)) for k in lag]
    np.testing.assert_allclose(v[0],expected,atol=1e-12)
    x=g.impulse(Clock(10),100,21); y=g.impulse(Clock(10),100,4)
    lag,v=c.correlation(x,y)
    assert lag[np.argmax(abs(v[0]))]==17

def test_filter_oracles():
    fir=f.design_fir(101,1000,8000)
    h=f.response(fir,[0,2000])["response"]
    assert abs(h[0]-1)<1e-10 and abs(h[1])<.01 and fir.delay_samples==50
    x=g.impulse(Clock(8000),200)
    np.testing.assert_allclose(f.apply(x,fir).data[0,:101],fir.coefficients,atol=1e-12)
    filt=f.design_iir("butter",4,"lowpass",1000,8000)
    assert 20*np.log10(abs(f.response(filt,[1000])["response"][0]))==pytest.approx(-3.0103,abs=.02)
    notch=f.notch(50,30,1000)
    assert abs(f.response(notch,[50])["response"][0])<.001
    one=f.FilterSpec(1000,[[.5,0,0,1,-.5,0]],"sos")
    out=f.apply(g.constant(Clock(1000),64),one)
    np.testing.assert_allclose(out.data[0],1-.5**np.arange(1,65),atol=1e-12)
    with pytest.raises(ValidationError): f.FilterSpec(1000,[[1,0,0,1,-1,0]],"sos")
    with pytest.raises(ValidationError): f.design_fir(100,1000,8000,"highpass")
    with pytest.raises(ClockMismatch): f.apply(x,notch)

def test_resample_alias():
    def amp(x,freq):
        n=np.arange(100,x.n-100); a=x.data[0,100:-100]
        return abs(2*np.mean(a*np.exp(-2j*np.pi*freq*n/float(x.clock.rate))))
    for freq,target in [(1000,1000),(12000,4000)]:
        x=g.tone(Clock(48000,t0=Fraction(2,3)),48000,freq)
        y=r.resample(x,1,3)
        assert y.n==16000 and y.clock.rate==16000 and y.clock.t0==x.clock.t0
        if freq==1000: assert amp(y,target)==pytest.approx(1,rel=.005)
        else: assert amp(y,target)<10**(-50/20)

def test_am_fm():
    x=g.tone(Clock(8000),8000,100)
    y=m.am(x,1000,mu=.5)
    p=s.spectrum(y)
    assert p.values[0,1000]==pytest.approx(1,abs=1e-10)
    for k in [900,1100]: assert p.values[0,k]==pytest.approx(.25,abs=1e-10)
    np.testing.assert_allclose(m.envelope(y).data,1+.5*x.data,atol=1e-8)
    z=m.fm(x,1000,100); v=m.instantaneous_frequency(z)
    assert v.n==x.n-1 and v.clock==x.clock
    np.testing.assert_allclose(v.data,1000+100*x.data[:,:-1],rtol=1e-9)
    with pytest.raises(ValidationError): m.am(x,1000,mu=2)
    with pytest.raises(ValidationError): m.fm(x,3900,100)

@pytest.mark.parametrize("n,mfft",[(501,63),(512,64)])
@pytest.mark.parametrize("complex_input",[False,True])
def test_stft_roundtrip(n,mfft,complex_input):
    rng=np.random.default_rng(121); a=rng.normal(size=n)
    if complex_input: a=a+1j*rng.normal(size=n)
    x=Signal(a,Clock(1000))
    z=t.stft(x,length=48,hop=12,nfft=mfft)
    np.testing.assert_allclose(t.istft(z).data,x.data,atol=1e-10,rtol=1e-10)
    assert z.coefficients.shape[-1]==len(z.time_s)

@pytest.mark.parametrize("scheme",["bpsk","qpsk"])
def test_symbol_statistical(scheme):
    bits=np.random.default_rng(321).integers(0,2,200000)
    assert m.symbol_experiment(bits[:8],scheme)["errors"]==0
    z=m.symbol_experiment(bits,scheme,samples_per_symbol=3,ebn0_db=4,seed=141)
    p=.5*erfc(sqrt(10**.4))
    assert abs(z["ber"]-p)<=5*sqrt(p*(1-p)/len(bits))

@pytest.mark.parametrize("id",list(catalog()))
def test_smoke_examples(id):
    p=catalog()[id]; run=Engine().run(p)
    assert run.outputs and run.manifest["status"]=="complete"
    assert Engine().run(p).manifest["node_hashes"]==run.manifest["node_hashes"]
