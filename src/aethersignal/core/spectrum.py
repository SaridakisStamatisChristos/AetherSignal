"""Calibrated DFT, amplitude, periodogram and Welch."""
from dataclasses import dataclass
import numpy as np
from scipy import fft as sf, signal as sp
from .types import readonly, admit, ValidationError, freeze

@dataclass(frozen=True, eq=False)
class Spectrum:
    frequency_hz: np.ndarray
    values: np.ndarray
    complex_coefficients: np.ndarray | None
    scale: str
    metadata: dict
    units: tuple
    def __post_init__(self):
        object.__setattr__(self,"metadata",freeze(self.metadata))
    @property
    def validity(self): return self.values>0
    @property
    def phase(self):
        if self.complex_coefficients is None: raise ValidationError("no coherent phase for averaged PSD")
        return np.ma.array(np.angle(self.complex_coefficients),mask=np.abs(self.complex_coefficients)==0)

def window_array(window,n):
    if isinstance(window,list) and window and isinstance(window[0],str): window=tuple(window)
    w=sp.get_window(window,n,fftbins=True) if isinstance(window,(str,tuple)) else np.asarray(window,dtype=float)
    if w.shape!=(n,) or not np.all(np.isfinite(w)) or np.sum(w*w)<=0: raise ValidationError("invalid window")
    return w

def _fft(s,window,nfft,sides,detrend,shift):
    n=s.n; m=n if nfft is None else nfft
    if type(m) is not int or m<n: raise ValidationError("nfft must be >= N")
    admit(s.data.shape[0],m,arrays=5)
    if sides not in ("one","two","auto") or detrend not in ("none","constant","linear"):
        raise ValidationError("invalid FFT convention")
    one=sides=="one" or (sides=="auto" and not np.iscomplexobj(s.data))
    if one and (np.iscomplexobj(s.data) or shift): raise ValidationError("one-sided requires real unshifted data")
    w=window_array(window,n); x=s.data if detrend=="none" else sp.detrend(s.data,type=detrend,axis=-1)
    fs=float(s.clock.rate)
    X=(sf.rfft if one else sf.fft)(x*w,n=m,axis=-1,workers=1)
    f=(sf.rfftfreq if one else sf.fftfreq)(m,1/fs)
    if shift: X=sf.fftshift(X,axes=-1); f=sf.fftshift(f)
    gain=float(w.sum()); U=float(np.dot(w,w))
    meta={"n":n,"nfft":m,"window":window if isinstance(window,(str,tuple)) else w.tolist(),"coherent_gain":gain/n,"window_power":U,
          "enbw_hz":fs*U/gain**2 if gain else None,"bin_hz":fs/m,"duration_s":n/fs,
          "sides":"one" if one else "two","shift":shift,"detrend":detrend}
    factor=np.ones(f.size)
    if one: factor[1: -1 if m%2==0 else None]=2
    return f,X,meta,factor

def spectrum(s,window="boxcar",nfft=None,sides="auto",detrend="none",shift=False,mode="amplitude"):
    f,X,meta,k=_fft(s,window,nfft,sides,detrend,shift)
    if mode=="amplitude":
        gain=meta["coherent_gain"]*s.n
        if abs(gain)<=np.finfo(float).eps*np.sqrt(meta["window_power"]*s.n): raise ValidationError("zero coherent gain")
        v=np.abs(X)/abs(gain)*k; units=s.units
    elif mode in ("density","power"):
        v=np.abs(X)**2/(float(s.clock.rate)*meta["window_power"])*k
        if mode=="power": v*=meta["bin_hz"]
        units=tuple(f"{u}^2/Hz" if mode=="density" else f"{u}^2" for u in s.units)
    elif mode=="raw": v=np.abs(X); units=s.units
    else: raise ValidationError("invalid spectrum mode")
    if not np.all(np.isfinite(v)): raise ValidationError("spectral overflow")
    return Spectrum(readonly(f),readonly(v),readonly(X),mode,meta,units)

def fft(s,**kwargs): return spectrum(s,mode="raw",**kwargs)

def inverse(result):
    if result.complex_coefficients is None: raise ValidationError("inverse needs coefficients")
    m=result.metadata; X=result.complex_coefficients
    if m["shift"]: X=sf.ifftshift(X,axes=-1)
    x=(sf.irfft if m["sides"]=="one" else sf.ifft)(X,n=m["nfft"],axis=-1,workers=1)
    return x[...,:m["n"]]

def periodogram(s,**kwargs): return spectrum(s,mode="density",**kwargs)

def welch(s,segment=256,hop=128,window="hann",nfft=None,sides="auto",detrend="none"):
    if type(segment) is not int or type(hop) is not int or not 1<=hop<=segment<=s.n:
        raise ValidationError("invalid segment/hop")
    m=segment if nfft is None else nfft
    acc=None; count=0
    for start in range(0,s.n-segment+1,hop):
        p=periodogram(s.replace(s.data[:,start:start+segment]),window=window,nfft=m,sides=sides,detrend=detrend)
        if acc is None: acc=np.zeros_like(p.values)
        acc+=p.values; count+=1
    meta={**p.metadata,"segments":count,"hop":hop,"unused_tail":s.n-((count-1)*hop+segment)}
    return Spectrum(p.frequency_hz,readonly(acc/count),None,"density",meta,p.units)

def decibels(result,reference=1.,floor=-160.):
    if not np.isfinite(reference) or reference<=0 or not np.isfinite(floor): raise ValidationError("invalid dB reference")
    with np.errstate(divide="ignore"): v=(10 if result.scale in ("density","power") else 20)*np.log10(result.values/reference)
    return np.maximum(v,floor)

def spectral_metrics(result):
    f=result.frequency_hz
    rows=[]
    for row in result.values:
        i=int(np.argmax(row)); valid=bool(row[i]>0)
        rows.append({"peak_hz":float(f[i]) if valid else None,"peak_value":float(row[i]) if valid else None,"integrated_power":float(row.sum()*result.metadata["bin_hz"]) if result.scale=="density" else float(row.sum()) if result.scale=="power" else None,"valid":valid})
    return rows
