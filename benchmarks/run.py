"""Measured CPU smoke workloads, not a superiority comparison."""
import json, platform,time
import numpy as np
import scipy
from aethersignal import Clock
from aethersignal.core.generators import tone
from aethersignal.core.spectrum import fft,welch
from aethersignal.core.timefreq import stft
def main():
    x=tone(Clock(48000),2**18,1000)
    workloads={"fft":lambda:fft(x),"welch":lambda:welch(x,segment=1024,hop=512),"stft":lambda:stft(x,length=1024,hop=256)}
    data={}
    for name,fn in workloads.items():
        times=[]
        for _ in range(5):
            start=time.perf_counter(); fn(); times.append(time.perf_counter()-start)
        data[name]={"seconds":times,"median_s":float(np.median(times))}
    print(json.dumps({"platform":platform.platform(),"numpy":np.__version__,"scipy":scipy.__version__,"n":x.n,"workloads":data},indent=2))
if __name__=="__main__": main()
