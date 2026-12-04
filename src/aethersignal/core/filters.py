"""FIR and SOS filters with explicit causal/noncausal modes."""
from dataclasses import dataclass
from fractions import Fraction
import numpy as np
from scipy import signal as sp
from .types import rational, readonly, ValidationError, ClockMismatch, admit

@dataclass(frozen=True, eq=False)
class FilterSpec:
    fs: Fraction
    coefficients: np.ndarray
    kind: str
    label: str = "manual"
    def __post_init__(self):
        fs=rational(self.fs)
        if np.iscomplexobj(self.coefficients): raise ValidationError("filter coefficients must be real")
        a=np.array(self.coefficients,dtype=float,copy=True)
        if fs<=0 or not np.all(np.isfinite(a)): raise ValidationError("invalid filter")
        if self.kind=="fir":
            if a.ndim!=1 or not 1<=a.size<=16385: raise ValidationError("invalid taps")
        elif self.kind=="sos":
            if a.ndim!=2 or a.shape[1]!=6 or not 1<=a.shape[0]<=32 or np.any(a[:,3]==0):
                raise ValidationError("invalid SOS")
            a/=a[:,3,None]
            if not np.all(np.isfinite(a)): raise ValidationError("SOS normalization overflow")
            if any(np.any(np.abs(np.roots(row[3:]))>=1) for row in a):
                raise ValidationError("unstable or marginal internal pole")
        else: raise ValidationError("invalid filter realization")
        object.__setattr__(self,"fs",fs); object.__setattr__(self,"coefficients",readonly(a))
    @property
    def poles(self):
        return np.concatenate([np.roots(row[3:]) for row in self.coefficients]) if self.kind=="sos" else np.zeros(max(0,len(self.coefficients)-1))
    @property
    def max_pole_radius(self):
        poles=self.poles
        return float(np.max(np.abs(poles))) if poles.size else 0.
    @property
    def zeros(self):
        return np.concatenate([np.roots(row[:3]) for row in self.coefficients]) if self.kind=="sos" else np.roots(self.coefficients) if len(self.coefficients)<=512 else None
    @property
    def delay_samples(self):
        a=self.coefficients
        return (len(a)-1)/2 if self.kind=="fir" and (np.allclose(a,a[::-1],atol=1e-14,rtol=1e-12) or np.allclose(a,-a[::-1],atol=1e-14,rtol=1e-12)) else None

def design_fir(taps,cutoff_hz,fs,btype="lowpass",window="hann"):
    fs=rational(fs)
    if fs<=0: raise ValidationError("invalid filter clock")
    if type(taps) is not int or not 1<=taps<=16385: raise ValidationError("invalid tap count")
    if isinstance(window,list) and window and isinstance(window[0],str): window=tuple(window)
    try: coefficients=sp.firwin(taps,cutoff_hz,fs=float(fs),pass_zero=btype,window=window)
    except (ValueError,TypeError) as exc: raise ValidationError(str(exc)) from exc
    return FilterSpec(fs,coefficients,"fir","firwin: half amplitude cutoff")

def design_iir(family,order,btype,cutoff_hz,fs,rp=1.,rs=40.):
    fs=rational(fs)
    if fs<=0: raise ValidationError("invalid filter clock")
    if type(order) is not int or not 1<=order<=32: raise ValidationError("invalid order")
    if family not in ("butter","cheby1","cheby2","ellip"): raise ValidationError("invalid family")
    try: a=sp.iirfilter(order,cutoff_hz,rp=rp,rs=rs,btype=btype,ftype=family,fs=float(fs),output="sos")
    except (ValueError,TypeError) as exc: raise ValidationError(str(exc)) from exc
    return FilterSpec(fs,a,"sos",family)

def notch(frequency_hz,q,fs):
    fs=rational(fs)
    if fs<=0: raise ValidationError("invalid filter clock")
    if not 0<frequency_hz<float(fs)/2 or not np.isfinite(q) or q<=0: raise ValidationError("invalid notch")
    try: b,a=sp.iirnotch(frequency_hz,q,fs=float(fs))
    except (ValueError,TypeError) as exc: raise ValidationError(str(exc)) from exc
    return FilterSpec(fs,sp.tf2sos(b,a),"sos","notch")

def response(f,frequency_hz=None,mode="causal"):
    if mode not in ("causal","zero_phase"): raise ValidationError("invalid response mode")
    a=f.coefficients
    frequencies=2048 if frequency_hz is None else np.asarray(frequency_hz,dtype=float)
    if not isinstance(frequencies,int) and (frequencies.ndim!=1 or not np.all(np.isfinite(frequencies)) or frequencies.size>2**20): raise ValidationError("invalid response grid")
    hz,h=(sp.freqz(a,worN=frequencies,fs=float(f.fs)) if f.kind=="fir" else sp.sosfreqz(a,worN=frequencies,fs=float(f.fs)))
    if mode=="zero_phase": h=abs(h)**2+0j
    if not np.all(np.isfinite(h)): raise ValidationError("filter response overflow")
    valid=abs(h)>1e-12
    phase=np.angle(h)
    # Unwrap only contiguous valid frequency runs, never across masked zeros.
    for indices in np.split(np.flatnonzero(valid),np.flatnonzero(np.diff(np.flatnonzero(valid))>1)+1):
        if indices.size: phase[indices]=np.unwrap(phase[indices])
    # Analytic logarithmic derivative, avoiding grid-dependent finite differences.
    delay=np.zeros(h.shape,dtype=float)
    if mode=="causal":
        for b,den in [(a,np.array([1.]))] if f.kind=="fir" else [(row[:3],row[3:]) for row in a]:
            _,B=sp.freqz(b,worN=hz,fs=float(f.fs)); _,A=sp.freqz(den,worN=hz,fs=float(f.fs))
            _,Bn=sp.freqz(np.arange(len(b))*b,worN=hz,fs=float(f.fs))
            _,An=sp.freqz(np.arange(len(den))*den,worN=hz,fs=float(f.fs))
            ok=(abs(B)>1e-12*max(float(np.sum(abs(b))),np.finfo(float).tiny))&(abs(A)>1e-12)
            valid &= ok
            delay+=np.real(np.divide(Bn,B,out=np.zeros_like(Bn),where=ok)-np.divide(An,A,out=np.zeros_like(An),where=ok))
    return {"frequency_hz":hz,"response":h,"phase":np.ma.array(phase,mask=~valid),"group_delay_samples":np.ma.array(delay,mask=~valid|~np.isfinite(delay)),"poles":f.poles,"zeros":f.zeros,"mode":mode,"max_pole_radius":f.max_pole_radius}

def apply(s,f,mode="causal",initial="zero",padtype="odd",padlen=None,state=None):
    if s.clock.rate!=f.fs: raise ClockMismatch("filter rate differs from signal")
    admit(s.data.shape[0],s.n,arrays=4)
    a=np.array(f.coefficients,copy=True)
    if initial!="explicit" and state is not None: raise ValidationError("state requires explicit initialization")
    if mode=="zero_phase":
        if padlen is not None and (type(padlen) is not int or not 0<=padlen<s.n): raise ValidationError("invalid or too-long padding")
        if initial!="zero": raise ValidationError("offline padding determines initial state")
        try: y=sp.filtfilt(a,[1.],s.data,axis=-1,padtype=padtype,padlen=padlen) if f.kind=="fir" else sp.sosfiltfilt(a,s.data,axis=-1,padtype=padtype,padlen=padlen)
        except (ValueError,TypeError) as exc: raise ValidationError(str(exc)) from exc
    elif mode=="causal":
        if initial not in ("zero","steady","explicit"): raise ValidationError("invalid initial mode")
        if initial=="zero": y=sp.lfilter(a,[1.],s.data,axis=-1) if f.kind=="fir" else sp.sosfilt(a,s.data,axis=-1)
        elif initial=="explicit":
            z=np.asarray(state)
            expected=(s.data.shape[0],len(a)-1) if f.kind=="fir" else (len(a),s.data.shape[0],2)
            if z.shape!=expected or z.dtype.kind not in "iufc" or not np.all(np.isfinite(z)): raise ValidationError("initial state shape or values invalid")
            z=z.astype(np.result_type(s.data.dtype,z.dtype),copy=True)
            if f.kind=="fir": y,_=sp.lfilter(a,[1.],s.data,axis=-1,zi=z)
            else: y,_=sp.sosfilt(a,s.data,axis=-1,zi=z)
        elif f.kind=="fir":
            if len(a)==1: y=a[0]*s.data
            else:
                zi=sp.lfilter_zi(a,[1.])[None,:]*s.data[:,:1]
                y,_=sp.lfilter(a,[1.],s.data,axis=-1,zi=zi)
        else:
            zi=sp.sosfilt_zi(a)[:,None,:]*s.data[None,:,:1]
            y,_=sp.sosfilt(a,s.data,axis=-1,zi=zi)
    else: raise ValidationError("invalid filtering mode")
    if f.kind=="fir": transient=len(a)-1; exact=True
    else:
        radius=f.max_pole_radius
        transient=int(np.ceil(np.log(1e-6)/np.log(radius))) if 0<radius<1 else 0; exact=False
    effective_pad=0
    if mode=="zero_phase":
        effective_pad=padlen if padlen is not None else (3*len(a) if f.kind=="fir" else 3*(2*len(a)+1-min(np.count_nonzero(a[:,2]==0),np.count_nonzero(a[:,5]==0))))
        if padtype is None: effective_pad=0
    info={"operation":"filter","realization":f.kind,"label":f.label,"mode":mode,"initial":initial,"padtype":padtype,"padlen":int(effective_pad),"transient_samples":min(s.n,transient),"transient_exact":exact,"interior_start":min(s.n,max(effective_pad,transient)) if mode=="zero_phase" else min(s.n,transient) if initial=="zero" else 0,"interior_end_exclusive":max(0,s.n-max(effective_pad,transient)) if mode=="zero_phase" else s.n,"interior_is_estimate":mode=="zero_phase" or not exact,"max_pole_radius":f.max_pole_radius,"effective_magnitude":"abs(H)^2" if mode=="zero_phase" else "abs(H)"}
    if info["interior_end_exclusive"]<info["interior_start"]: info["interior_end_exclusive"]=info["interior_start"]
    return s.replace(y,metadata={**s.metadata,"filter":info})

def manual_fir(coefficients,fs):
    return FilterSpec(fs,coefficients,"fir","manual FIR")

def manual_sos(coefficients,fs):
    return FilterSpec(fs,coefficients,"sos","manual SOS")

def impulse_step(f,n=1024):
    from .generators import impulse,constant
    from .types import Clock
    c=Clock(f.fs.numerator,f.fs.denominator)
    return {"impulse":apply(impulse(c,n),f).data,"step":apply(constant(c,n),f).data,"time_s":np.arange(n)/float(f.fs)}

def compare_filters(a,b,frequency_hz=None,mode="causal"):
    if a.fs!=b.fs: raise ClockMismatch("filter comparison requires common sample rate")
    first=response(a,frequency_hz,mode)
    second=response(b,first["frequency_hz"],mode)
    return {"frequency_hz":first["frequency_hz"],"first":first["response"],"second":second["response"],"mode":mode,"fs":str(a.fs),"first_label":a.label,"second_label":b.label}
