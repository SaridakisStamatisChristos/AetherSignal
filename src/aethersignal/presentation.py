"""Pure scientific movie timeline, independent of GUI and encoder."""
from dataclasses import dataclass
from fractions import Fraction
from math import ceil
import numpy as np
from .core.types import Signal,ValidationError,rational
from .core.timefreq import TimeFrequency

@dataclass(frozen=True)
class SceneSpec:
    run_id:str
    kind:str
    duration:Fraction
    fps:int
    width:int
    height:int
    start:Fraction
    end:Fraction
    @classmethod
    def from_run(cls,run,kind,duration,fps,size):
        if kind not in ("chirp","waveform","filter"): raise ValidationError("unknown scene")
        d=rational(duration); w,h=size
        if not (0<d<=120 and type(fps) is int and 1<=fps<=60 and type(w) is int and type(h) is int and 2<=w<=3840 and 2<=h<=2160 and w%2==h%2==0):
            raise ValidationError("invalid movie settings")
        signals=[v for v in run.outputs.values() if isinstance(v,Signal)]
        if not signals: raise ValidationError("movie needs a sampled signal")
        if kind=="chirp" and not any(isinstance(v,TimeFrequency) for v in run.outputs.values()): raise ValidationError("chirp scene needs a time-frequency output")
        if kind=="filter" and not any(isinstance(v,dict) and "response" in v for v in run.outputs.values()): raise ValidationError("filter scene needs a filter response")
        s=signals[0]
        return cls(run.run_id,kind,d,fps,w,h,s.clock.t0,s.last_time)
    @property
    def frame_count(self): return ceil(self.duration*self.fps)
    def cursor(self,i):
        if type(i) is not int or not 0<=i<self.frame_count: raise ValidationError("frame index outside scene")
        return self.start+(self.end-self.start)*Fraction(i,max(1,self.frame_count-1))
    def frame(self,run,i):
        if run.run_id!=self.run_id: raise ValidationError("scene/run mismatch")
        t=self.cursor(i); signals={}; frames={}
        for name,v in run.outputs.items():
            if isinstance(v,Signal):
                if not v.clock.t0<=t<=v.last_time: continue
                j=int(round((t-v.clock.t0)*v.clock.rate))
                signals[name]={"index":j,"time_s":float(v.clock.t0+j/v.clock.rate),"real":v.data[:,j].real.tolist(),"imag":v.data[:,j].imag.tolist() if np.iscomplexobj(v.data) else None,"units":list(v.units)}
            elif isinstance(v,TimeFrequency):
                if len(v.time_s):
                    m=v.frame_metadata; rate=v.original.clock.rate; origin=v.original.clock.t0
                    q=(t-origin)*rate/m["hop"]-m["p_min"]
                    nearest=q.numerator//q.denominator
                    if q-nearest>Fraction(1,2): nearest+=1
                    j=min(len(v.time_s)-1,max(0,nearest))
                    center=(m["p_min"]+j)*m["hop"]; left=center-m["window_mid"]; right=left+len(m["window"])
                    peak=int(np.argmax(v.power[0,:,j]))
                    frames[name]={"index":j,"time_s":float(origin+center/rate),"interior":bool(v.valid_mask[j]),"ridge_hz":float(v.frequency_hz[peak]) if v.power[0,peak,j]>0 else None,"window_start_sample":left,"window_end_sample_exclusive":right,"window_start_s":float(origin+left/rate),"window_end_s":float(origin+right/rate)}
        return {"frame":i,"video_time_s":i/self.fps,"cursor_time_s":float(t),"signals":signals,"stft":frames}
    def metadata(self):
        return {"run_id":self.run_id,"scene":self.kind,"duration":str(self.duration),"fps":self.fps,"size":[self.width,self.height],"frame_count":self.frame_count,"cursor_start":str(self.start),"cursor_end":str(self.end),"font":"DejaVu Sans (Matplotlib bundled)","cursor_convention":"nearest available sample and exact rational STFT frame; no synthesized measurement","window_convention":"half-open source sample interval; padded regions explicitly marked"}
