"""ShortTimeFFT frame coordinates, calibrated density and exact inverse."""
from dataclasses import dataclass
import numpy as np
from scipy.signal import ShortTimeFFT
from .types import Signal, readonly, ValidationError, ResourceLimit, MAX_BYTES, freeze, NumericalError
from .spectrum import window_array

@dataclass(frozen=True,eq=False)
class TimeFrequency:
    time_s: np.ndarray
    frequency_hz: np.ndarray
    coefficients: np.ndarray
    power: np.ndarray
    frame_metadata: dict
    original: Signal
    def __post_init__(self):
        object.__setattr__(self,"frame_metadata",freeze(self.frame_metadata))
    @property
    def valid_mask(self):
        m=self.frame_metadata
        centers=np.arange(m["p_min"],m["p_max"],dtype=np.int64)*m["hop"]
        left=centers-m["window_mid"]
        return (left>=0)&(left+len(m["window"])<=self.original.n)

def _transform(fs,window,hop,nfft,mode):
    return ShortTimeFFT(np.asarray(window),hop,fs=fs,fft_mode=mode,mfft=nfft)

def stft(s,window="hann",length=256,hop=64,nfft=None,sides="auto"):
    if type(length) is not int or type(hop) is not int or not 1<=hop<=length<=s.n: raise ValidationError("invalid STFT dimensions")
    m=length if nfft is None else nfft
    if type(m) is not int or not length<=m<=2**20 or sides not in ("one","two","auto"): raise ValidationError("invalid STFT FFT length/sides")
    one=sides=="one" or (sides=="auto" and not np.iscomplexobj(s.data))
    if one and np.iscomplexobj(s.data): raise ValidationError("one-sided complex input")
    mode="onesided" if one else "centered"
    w=window_array(window,length); fs=float(s.clock.rate)
    if (s.n//hop+2*length//hop+4)*m*s.data.shape[0]*40>MAX_BYTES: raise ResourceLimit("STFT budget")
    tr=_transform(fs,w,hop,m,mode)
    X=tr.stft(s.data,padding="zeros",axis=-1)
    P=abs(X)**2/(fs*np.dot(w,w))
    if one: P[:,1:-1 if m%2==0 else None,:]*=2
    if not np.all(np.isfinite(X)) or not np.all(np.isfinite(P)): raise NumericalError("STFT overflow")
    metadata={"window":w.tolist(),"window_mid":tr.m_num_mid,"hop":hop,"nfft":m,"fft_mode":mode,"n":s.n,"padding":"zeros","invertible":bool(tr.invertible),"p_min":tr.p_min,"p_max":tr.p_max(s.n)}
    return TimeFrequency(readonly(tr.t(s.n)+float(s.clock.t0)),readonly(tr.f),readonly(X),readonly(P),metadata,s)

def istft(result):
    m=result.frame_metadata
    tr=_transform(float(result.original.clock.rate),m["window"],m["hop"],m["nfft"],m["fft_mode"])
    expected=(result.original.data.shape[0],tr.f_pts,tr.p_max(m["n"])-tr.p_min)
    if result.coefficients.shape!=expected or m["n"]!=result.original.n: raise ValidationError("incompatible STFT coefficient shape")
    if not tr.invertible: raise ValidationError("noninvertible STFT")
    y=tr.istft(result.coefficients,k0=0,k1=m["n"],f_axis=-2,t_axis=-1)
    return result.original.replace(y)

def ridge(result,channel=0,interior_only=True):
    """Dominant stored frequency bin per frame; no interpolation."""
    if type(channel) is not int or not 0<=channel<result.power.shape[0]: raise ValidationError("invalid ridge channel")
    p=result.power[channel]; k=np.argmax(p,axis=0); peak=p[k,np.arange(p.shape[1])]
    valid=(peak>0)&(result.valid_mask if interior_only else True)
    return {"time_s":result.time_s,"frequency_hz":np.ma.array(result.frequency_hz[k],mask=~valid),"density":np.ma.array(peak,mask=~valid)}
