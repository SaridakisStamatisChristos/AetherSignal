"""Linear convolution and signed correlation."""
import numpy as np
from scipy import signal as sp
from .types import aligned, admit, ValidationError, unit_definition, NumericalError

def convolution(x,h,mode="full"):
    aligned(x,h,False)
    for u in (*x.units,*h.units): unit_definition(u)
    if mode not in ("full","same","valid"): raise ValidationError("invalid convolution mode")
    admit(x.data.shape[0],x.n+h.n-1,arrays=3)
    out=np.stack([sp.convolve(a,b,mode=mode) for a,b in zip(x.data,h.data)])
    if not np.all(np.isfinite(out)): raise NumericalError("convolution overflow")
    return out

def correlation(x,y,normalization="raw"):
    aligned(x,y,False)
    for u in (*x.units,*y.units): unit_definition(u)
    admit(x.data.shape[0],x.n+y.n-1,arrays=3)
    lags=sp.correlation_lags(x.n,y.n)
    r=np.stack([sp.correlate(a,b) for a,b in zip(x.data,y.data)])
    if normalization=="biased" or normalization=="unbiased":
        if x.n!=y.n: raise ValidationError("equal lengths required")
        r=r/(x.n if normalization=="biased" else x.n-np.abs(lags))
    elif normalization=="coefficient":
        d=np.sqrt(np.sum(abs(x.data)**2,axis=-1)*np.sum(abs(y.data)**2,axis=-1))
        r=np.ma.array(r/np.where(d>0,d,1)[:,None],mask=np.broadcast_to((d==0)[:,None],r.shape))
    elif normalization!="raw": raise ValidationError("invalid normalization")
    if not np.all(np.isfinite(np.ma.asarray(r).compressed())): raise NumericalError("correlation overflow")
    return lags,r

def metrics(s):
    a=s.data; rms=np.sqrt(np.mean(abs(a)**2,axis=-1)); peak=np.max(abs(a),axis=-1)
    out={"rms":rms,"peak":peak,"mean":np.mean(a,axis=-1),"variance":np.var(a,axis=-1),
            "energy":np.sum(abs(a)**2,axis=-1),"crest":np.ma.array(peak/np.where(rms>0,rms,1),mask=rms==0)}
    if any(not np.all(np.isfinite(np.ma.asarray(v).compressed())) for v in out.values()): raise NumericalError("metric overflow")
    return out

def estimate_delay(x,y,normalization="raw"):
    lags,values=correlation(x,y,normalization)
    results=[]
    for row in values:
        a=np.ma.asarray(abs(row))
        if a.count()==0 or a.max()==0:
            results.append({"valid":False,"lag_samples":None,"lag_seconds":None,"ambiguous":False}); continue
        indices=np.flatnonzero(np.isclose(a.filled(-1),a.max(),rtol=1e-12,atol=0))
        k=int(lags[indices[0]])
        results.append({"valid":True,"lag_samples":k,"lag_seconds":k/float(x.clock.rate),"ambiguous":len(indices)>1})
    return results

def convolution_result(x,h,mode="full"):
    """Return exact crop relative to full linear convolution and declared units."""
    a=convolution(x,h,mode)
    start=0 if mode=="full" else (h.n-1)//2 if mode=="same" else min(x.n,h.n)-1
    units=tuple(b if u=="1" else u if b=="1" else u+"*"+b for u,b in zip(x.units,h.units))
    return {"values":a,"crop_start":start,"full_length":x.n+h.n-1,"mode":mode,
            "sample_indices":np.arange(start,start+a.shape[-1]),"units":units}
