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
    if normalization=="coefficient":
        rows=[]; valid=[]
        def normalized(a):
            # Normalize each input before multiplying energies; avoids overflow/underflow
            # even when the raw correlation cannot be represented in float64.
            scale=max(float(np.max(abs(a.real))),float(np.max(abs(a.imag))))
            if scale==0: return np.zeros_like(a),False
            b=a/scale; return b/np.linalg.norm(b),True
        for a,b in zip(x.data,y.data):
            u,ok1=normalized(a); v,ok2=normalized(b)
            rows.append(sp.correlate(u,v)); valid.append(ok1 and ok2)
        r=np.stack(rows); r=np.ma.array(r,mask=np.broadcast_to(~np.array(valid)[:,None],r.shape))
    else:
        if normalization not in ("raw","biased","unbiased"): raise ValidationError("invalid normalization")
        r=np.stack([sp.correlate(a,b) for a,b in zip(x.data,y.data)])
        if normalization in ("biased","unbiased"):
            if x.n!=y.n: raise ValidationError("equal lengths required")
            r=r/(x.n if normalization=="biased" else x.n-np.abs(lags))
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
