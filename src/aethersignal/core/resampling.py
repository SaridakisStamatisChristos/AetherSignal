"""Offline centered polyphase resampling; not streaming."""
from math import gcd
import numpy as np
from scipy import signal as sp
from .types import admit, ValidationError, ResourceLimit

def resample(s,up,down,window=("kaiser",5.),padtype="constant"):
    if type(up) is not int or type(down) is not int or min(up,down)<=0: raise ValidationError("positive integer ratio required")
    g=gcd(up,down); up//=g; down//=g
    if max(up,down)>10000: raise ResourceLimit("resampling factor limit")
    n=(s.n*up+down-1)//down
    admit(s.data.shape[0],n,arrays=4)
    if isinstance(window,list) and window and isinstance(window[0],str): window=tuple(window)
    if isinstance(window,list) or isinstance(window,np.ndarray):
        if np.iscomplexobj(window): raise ValidationError("custom resampling taps must be real")
        w=np.asarray(window,dtype=float)
        if w.ndim!=1 or len(w)%2!=1 or len(w)>200001 or not np.all(np.isfinite(w)) or not np.allclose(w,w[::-1],rtol=1e-12,atol=1e-14):
            raise ValidationError("custom filter must be odd symmetric real")
        window=w
    if padtype not in ("constant","line","mean"): raise ValidationError("unsupported padding")
    if padtype=="line" and s.n<2: raise ValidationError("line extension needs two samples")
    if up==down==1: taps=np.array([1.])
    elif isinstance(window,np.ndarray): taps=window
    else:
        half=10*max(up,down)
        taps=sp.firwin(2*half+1,1/max(up,down),window=window)
    y=sp.resample_poly(s.data,up,down,axis=-1,window=taps,padtype=padtype)
    return s.replace(y,clock=s.clock.converted(up,down),metadata={**s.metadata,"resampling":{"up":up,"down":down,"window":window.tolist() if isinstance(window,np.ndarray) else window,"padding":padtype,"fir_taps":taps.tolist(),"interpolation_scale":up,"mode":"offline_centered_polyphase","output_count":n}})

def decimate_naive(s,down):
    if type(down) is not int or down<1: raise ValidationError("invalid factor")
    return s.replace(s.data[:,::down],clock=s.clock.converted(1,down),metadata={**s.metadata,"resampling":{"up":1,"down":down,"mode":"naive_alias_demo"}})
