"""Finite-record analog and ideal symbol modulation experiments."""
import numpy as np
from scipy import signal as sp
from .types import Signal, ValidationError, admit
from .generators import rng_for

def analytic(s):
    if np.iscomplexobj(s.data): raise ValidationError("Hilbert requires real input")
    return s.replace(sp.hilbert(s.data,axis=-1))

def envelope(s):
    return s.replace(abs(s.data if np.iscomplexobj(s.data) else analytic(s).data))

def _message(s,fc):
    if np.iscomplexobj(s.data) or any(u!="1" for u in s.units) or np.max(abs(s.data))>1+1e-12:
        raise ValidationError("normalized dimensionless real message required")
    fs=float(s.clock.rate)
    if not np.isfinite(fc) or not 0<fc<fs/2: raise ValidationError("carrier outside (0, Nyquist)")
    return fs

def am(s,fc,mu=.5,carrier=1.,phase=0.,suppressed=False,allow_overmodulation=False):
    fs=_message(s,fc)
    if not np.all(np.isfinite([mu,carrier,phase])) or mu<0 or (mu>1 and not allow_overmodulation):
        raise ValidationError("invalid modulation index")
    m=s.data if suppressed else 1+mu*s.data
    return s.replace(carrier*m*np.cos(2*np.pi*fc/fs*np.arange(s.n)+phase))

def coherent_demod(s,fc,lowpass,phase=0.):
    from .filters import apply
    if np.iscomplexobj(s.data) or not 0<fc<float(s.clock.rate)/2: raise ValidationError("invalid carrier")
    return apply(s.replace(2*s.data*np.cos(2*np.pi*fc/float(s.clock.rate)*np.arange(s.n)+phase)),lowpass)

def fm(s,fc,deviation,phase=0.,mode="complex"):
    fs=_message(s,fc)
    if mode not in ("real","complex") or not np.all(np.isfinite([deviation,phase])) or deviation<0:
        raise ValidationError("invalid FM parameters")
    f=fc+deviation*s.data
    if np.max(abs(f))>=fs/2: raise ValidationError("FM phase step reaches Nyquist")
    p=np.concatenate([np.full((len(f),1),phase),phase+np.cumsum(2*np.pi*f[:,:-1]/fs,axis=-1)],axis=-1)
    return s.replace(np.exp(1j*p) if mode=="complex" else np.cos(p))

def instantaneous_frequency(s):
    if not np.iscomplexobj(s.data) or s.n<2: raise ValidationError("complex signal with at least two samples required")
    a=s.data
    if np.any(abs(a)==0): raise ValidationError("phase undefined at zero magnitude")
    p=np.angle((a[:,1:]/abs(a[:,1:]))*np.conj(a[:,:-1]/abs(a[:,:-1])))
    if np.any(np.abs(p)>=np.pi-1e-12): raise ValidationError("ambiguous Nyquist phase step")
    return s.replace(p*float(s.clock.rate)/(2*np.pi),units=("Hz",)*len(s.units))

def symbols(bits,scheme="qpsk"):
    b=np.asarray(bits)
    if b.ndim!=1 or b.size==0 or not np.all((b==0)|(b==1)): raise ValidationError("invalid bits")
    b=b.astype(float)
    if scheme=="bpsk": return (1-2*b).astype(complex)
    if scheme=="qpsk" and b.size%2==0: return ((1-2*b[::2])+1j*(1-2*b[1::2]))/np.sqrt(2)
    raise ValidationError("invalid modulation or incomplete QPSK pair")

def decide(z,scheme="qpsk"):
    z=np.asarray(z)
    if not np.all(np.isfinite(z)): raise ValidationError("nonfinite symbols")
    if scheme=="bpsk": return (z.real<0).astype(np.uint8)
    if scheme=="qpsk": return np.column_stack((z.real<0,z.imag<0)).astype(np.uint8).ravel()
    raise ValidationError("unknown modulation")

def symbol_experiment(bits,scheme="qpsk",samples_per_symbol=4,ebn0_db=None,seed=0,node_id="symbols"):
    z=symbols(bits,scheme); m=samples_per_symbol
    if type(m) is not int or m<1: raise ValidationError("invalid samples/symbol")
    admit(1,len(z)*m,arrays=5)
    y=np.repeat(z,m)
    if ebn0_db is not None:
        if not np.isfinite(ebn0_db) or not -100<=ebn0_db<=100: raise ValidationError("invalid Eb/N0")
        n0=1/((2 if scheme=="qpsk" else 1)*10**(ebn0_db/10))
        rng=rng_for(seed,node_id); sd=np.sqrt(m*n0/2)
        y=y+sd*(rng.normal(size=y.size)+1j*rng.normal(size=y.size))
    received=y.reshape(-1,m).mean(axis=-1); decoded=decide(received,scheme)
    errors=int(np.count_nonzero(decoded!=bits))
    return {"samples":y,"reference":z,"received":received,"decoded":decoded,"bits":len(bits),"errors":errors,"ber":errors/len(bits),"ser":float(np.mean(np.any((decoded!=bits).reshape(-1,2 if scheme=="qpsk" else 1),axis=1))),"evm":float(np.sqrt(np.mean(abs(received-z)**2)/np.mean(abs(z)**2)))}
