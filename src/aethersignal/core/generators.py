"""Peak-amplitude sources, with explicit alias demonstrations."""
import hashlib
import numpy as np
from scipy import signal as sp
from .types import Clock, Signal, ValidationError, admit

def rng_for(seed, node_id):
    if type(seed) is not int or not 0 <= seed < 2**64: raise ValidationError("invalid root seed")
    entropy = np.frombuffer(hashlib.sha256(node_id.encode("utf-8")).digest(),dtype="<u4").tolist()
    return np.random.Generator(np.random.PCG64(np.random.SeedSequence([seed,*entropy])))

def fold(f, fs):
    remainder=f%fs
    return remainder-fs if remainder>=fs/2 else remainder

def tone(clock, n, frequency_hz, amplitude=1., phase_rad=0., unit="1", mode="real", allow_alias=False):
    admit(1,n,arrays=4)
    fs=float(clock.rate)
    if mode not in ("real","complex","sine") or not np.all(np.isfinite([frequency_hz,amplitude,phase_rad])):
        raise ValidationError("invalid tone parameters")
    if abs(frequency_hz)>fs/2 and not allow_alias: raise ValidationError("above Nyquist; explicit alias mode required")
    theta=2*np.pi*((fold(frequency_hz,fs) if abs(frequency_hz)>fs/2 else frequency_hz)/fs)*np.arange(n)+phase_rad%(2*np.pi)
    a = np.exp(1j*theta) if mode=="complex" else np.sin(theta) if mode=="sine" else np.cos(theta)
    return Signal(amplitude*a,clock,(unit,),metadata={"generator":"tone","frequency_hz":float(frequency_hz),"folded_hz":float(fold(frequency_hz,fs)),"allow_alias":bool(allow_alias),"peak_amplitude":float(amplitude),"phase_rad":float(phase_rad),"mode":mode})

def waveform(clock,n,frequency_hz,kind="square",amplitude=1.,phase_rad=0.,unit="1",bandlimited=False,harmonics=101,allow_alias=False):
    admit(1,n,arrays=4)
    fs=float(clock.rate)
    if not np.all(np.isfinite([frequency_hz,amplitude,phase_rad])) or frequency_hz<=0 or (frequency_hz>fs/2 and not allow_alias):
        raise ValidationError("invalid waveform frequency")
    if kind not in ("square","triangle","saw") or type(harmonics) is not int or not 1<=harmonics<=1024:
        raise ValidationError("invalid waveform kind/harmonic count")
    if bandlimited and frequency_hz>=fs/2: raise ValidationError("bandlimited source requires fundamental below Nyquist")
    theta=2*np.pi*(fold(frequency_hz,fs)/fs if not bandlimited and frequency_hz>fs/2 else frequency_hz/fs)*np.arange(n)+phase_rad%(2*np.pi)
    if not bandlimited:
        a=sp.square(theta) if kind=="square" else sp.sawtooth(theta,width=.5 if kind=="triangle" else 1)
    else:
        a=np.zeros(n)
        for k in range(1,harmonics+1):
            if k*frequency_hz>=fs/2: break
            if kind=="square" and k%2: a+=4/np.pi*np.sin(k*theta)/k
            elif kind=="triangle" and k%2: a-=8/np.pi**2*np.cos(k*theta)/k**2
            elif kind=="saw": a-=2/np.pi*np.sin(k*theta)/k
    return Signal(amplitude*a,clock,(unit,),metadata={"generator":kind,"frequency_hz":float(frequency_hz),"mode":"bandlimited" if bandlimited else "sampled_analytic","harmonics":harmonics,"allow_alias":bool(allow_alias)})

def constant(clock,n,amplitude=1.,unit="1"):
    admit(1,n); return Signal(np.full(n,amplitude),clock,(unit,))

def impulse(clock,n,index=0,amplitude=1.,unit="1",step=False):
    admit(1,n)
    if type(index) is not int or not 0<=index<n: raise ValidationError("invalid sample index")
    a=np.zeros(n); a[index: n if step else index+1]=amplitude
    return Signal(a,clock,(unit,))

def chirp(clock,n,f0,f1,amplitude=1.,phase_rad=0.,unit="1",mode="real"):
    admit(1,n,arrays=4); fs=float(clock.rate)
    if max(abs(f0),abs(f1))>fs/2 or mode not in ("real","complex") or not np.all(np.isfinite([f0,f1,amplitude,phase_rad])):
        raise ValidationError("invalid chirp")
    t=np.arange(n)/fs; T=n/fs
    p=2*np.pi*(f0*t+(f1-f0)*t*t/(2*T))+phase_rad
    return Signal(amplitude*(np.exp(1j*p) if mode=="complex" else np.cos(p)),clock,(unit,))

def noise(clock,n,seed=0,node_id="noise",sigma=1.,mean=0.,distribution="normal",mode="real",unit="1"):
    admit(1,n,arrays=4)
    if sigma<0 or not np.all(np.isfinite([sigma,mean])) or mode not in ("real","complex") or distribution not in ("normal","uniform"):
        raise ValidationError("invalid noise parameters")
    rng=rng_for(seed,node_id)
    def component(scale):
        return rng.normal(0,scale,n) if distribution=="normal" else rng.uniform(-np.sqrt(3)*scale,np.sqrt(3)*scale,n)
    a=component(sigma) if mode=="real" else (component(sigma/np.sqrt(2))+1j*component(sigma/np.sqrt(2)))
    return Signal(a+mean,clock,(unit,),metadata={"generator":"noise","seed":seed,"node_id":node_id,"distribution":distribution,"mode":mode,"sigma":float(sigma),"mean":float(mean)})

def pulse(clock,n,index=0,width=1,amplitude=1.,unit="1"):
    admit(1,n)
    if type(index) is not int or type(width) is not int or index<0 or width<1 or index+width>n:
        raise ValidationError("pulse must fit within sample record")
    a=np.zeros(n); a[index:index+width]=amplitude
    return Signal(a,clock,(unit,),metadata={"generator":"pulse","index":index,"width":width})
