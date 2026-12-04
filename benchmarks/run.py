"""Measured CPU workloads; no superiority claims or silently reduced release fixtures."""
import argparse, hashlib, json, os, platform, statistics, time
from pathlib import Path
import numpy as np
import scipy
from aethersignal import Clock
from aethersignal.core.generators import tone
from aethersignal.core.spectrum import spectrum,welch
from aethersignal.core.timefreq import stft
from aethersignal.core.filters import design_iir,apply
from aethersignal.core.resampling import resample

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--suite",choices=["smoke","core"],default="smoke")
    parser.add_argument("--repetitions",type=int,default=5)
    parser.add_argument("--warmups",type=int,default=1)
    parser.add_argument("--workers",type=int,choices=[1],default=1)
    parser.add_argument("--out",type=Path)
    a=parser.parse_args()
    if not 1<=a.repetitions<=100 or not 0<=a.warmups<=20: parser.error("invalid repetition count")
    n=2**20 if a.suite=="core" else 2**15
    x=tone(Clock(48000),n,1000); z=tone(Clock(48000),n,1000,mode="complex")
    w=tone(Clock(48000),1000000 if a.suite=="core" else n,1000)
    t=tone(Clock(48000),480000 if a.suite=="core" else n,1000)
    f=design_iir("butter",8,"lowpass",2000,w.clock.rate)
    workloads={
      "real_fft":(x,lambda:spectrum(x),.300),
      "complex_fft":(z,lambda:spectrum(z),.500),
      "welch":(w,lambda:welch(w,segment=1024,hop=512),1.0),
      "sos":(w,lambda:apply(w,f),.500),
      "resample":(w,lambda:resample(w,1,3),1.0),
      "stft":(t,lambda:stft(t,length=1024,hop=256),1.0)}
    data={}
    for name,(signal,fn,target) in workloads.items():
        for _ in range(a.warmups): fn()
        times=[]
        for _ in range(a.repetitions):
            start=time.perf_counter(); result=fn(); times.append(time.perf_counter()-start)
        median=statistics.median(times)
        data[name]={"seconds":times,"min_s":min(times),"median_s":median,"p95_s":float(np.percentile(times,95)),"max_s":max(times),"samples":signal.n,"samples_per_s":signal.n/median,"input_sha256":signal.digest(),"target_s":target if a.suite=="core" else None,"target_met":median<=target if a.suite=="core" else None}
    try:
        import resource
        peak_rss_bytes=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss*(1 if platform.system()=="Darwin" else 1024)
    except ImportError: peak_rss_bytes=None
    report={"suite":a.suite,"platform":platform.platform(),"cpu":platform.processor(),"logical_cpus":os.cpu_count(),"numpy":np.__version__,"scipy":scipy.__version__,"workers":a.workers,"warmups":a.warmups,"repetitions":a.repetitions,"workloads":data,"peak_rss_bytes":peak_rss_bytes,"memory_scope":"process high-water mark including inputs; unavailable on Windows"}
    result=json.dumps(report,indent=2)
    if a.out: a.out.parent.mkdir(parents=True,exist_ok=True); a.out.write_text(result,encoding="utf-8")
    print(result)
if __name__=="__main__": main()
