"""Linear convolution and signed correlation."""
import numpy as np
from scipy import signal as sp
from .types import aligned, admit, ValidationError

def convolution(x,h,mode="full"):
    aligned(x,h,False)
    if mode not in ("full","same","valid"): raise ValidationError("invalid convolution mode")
    admit(x.data.shape[0],x.n+h.n-1,arrays=3)
    return np.stack([sp.convolve(a,b,mode=mode) for a,b in zip(x.data,h.data)])

def correlation(x,y,normalization="raw"):
    aligned(x,y,False)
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
    return lags,r

def metrics(s):
    a=s.data; rms=np.sqrt(np.mean(abs(a)**2,axis=-1)); peak=np.max(abs(a),axis=-1)
    return {"rms":rms,"peak":peak,"mean":np.mean(a,axis=-1),"variance":np.var(a,axis=-1),
            "energy":np.sum(abs(a)**2,axis=-1),"crest":np.ma.array(peak/np.where(rms>0,rms,1),mask=rms==0)}
