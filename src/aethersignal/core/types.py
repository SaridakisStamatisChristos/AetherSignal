"""Exact sample clocks and immutable finite signal values."""
from dataclasses import dataclass, field
from fractions import Fraction
import hashlib, json
import numpy as np

MAX_SAMPLES = 2**22
MAX_BYTES = 512 * 2**20

class ValidationError(ValueError): pass
class ClockMismatch(ValidationError): pass
class UnitMismatch(ValidationError): pass
class ResourceLimit(ValidationError): pass
class NumericalError(ValueError): pass
class Cancelled(RuntimeError): pass
class CapabilityUnavailable(RuntimeError): pass

def rational(value):
    if isinstance(value, dict):
        if set(value) != {"num", "den"}: raise ValidationError("invalid rational fields")
        def integer(v):
            if type(v) is int: return v
            if isinstance(v,str) and v and (v.isdecimal() or v[0]=="-" and v[1:].isdecimal()): return int(v)
            raise ValidationError("rational components must be integers")
        try: value = Fraction(integer(value["num"]), integer(value["den"]))
        except ZeroDivisionError as exc: raise ValidationError("zero denominator") from exc
    elif isinstance(value, float):
        if not np.isfinite(value): raise ValidationError("nonfinite rational")
        value = Fraction(str(value))
    elif isinstance(value,bool): raise ValidationError("boolean is not a rational")
    else:
        try: value = Fraction(value)
        except (ValueError,TypeError,ZeroDivisionError,OverflowError) as exc: raise ValidationError("invalid rational") from exc
    if max(abs(value.numerator), value.denominator) >= 2**63:
        raise ValidationError("rational exceeds signed 64-bit bounds")
    return value

def fraction_json(x):
    return {"num": x.numerator, "den": x.denominator}

@dataclass(frozen=True)
class Clock:
    num: int
    den: int = 1
    t0: Fraction = Fraction(0)
    def __post_init__(self):
        if type(self.num) is not int or type(self.den) is not int or self.den <= 0:
            raise ValidationError("clock requires integer numerator and positive denominator")
        rate = rational(Fraction(self.num, self.den))
        if rate <= 0: raise ValidationError("sample rate must be positive")
        object.__setattr__(self, "num", rate.numerator)
        object.__setattr__(self, "den", rate.denominator)
        object.__setattr__(self, "t0", rational(self.t0))
    @property
    def rate(self): return Fraction(self.num, self.den)
    def converted(self, up, down):
        if type(up) is not int or type(down) is not int or min(up,down)<=0: raise ValidationError("positive integer clock conversion required")
        r = rational(self.rate * Fraction(up, down))
        return Clock(r.numerator, r.denominator, self.t0)
    def as_dict(self):
        return {"num": self.num, "den": self.den, "t0": fraction_json(self.t0)}

def admit(channels, n, itemsize=16, arrays=1):
    if type(n) is not int or not 1 <= n <= MAX_SAMPLES or not 1 <= channels <= 16:
        raise ResourceLimit("sample/channel limit")
    if channels*n*itemsize*arrays > MAX_BYTES: raise ResourceLimit("array memory budget")

def readonly(x):
    x = np.ascontiguousarray(x)
    return np.frombuffer(x.tobytes(), dtype=x.dtype).reshape(x.shape)

UNITS = {"1": ("dimensionless", 1.), "arb": ("arb", 1.), "V": ("voltage", 1.),
         "mV": ("voltage", .001), "uV": ("voltage", 1e-6), "Pa": ("pressure", 1.),
         "kPa": ("pressure", 1000.), "Hz": ("frequency", 1.), "s": ("time", 1.),
         "count": ("count", 1.)}

def unit_definition(unit):
    if not isinstance(unit,str) or not unit: raise UnitMismatch("invalid unit")
    dimensions={}; factor=1.
    for part in unit.split("*"):
        if part not in UNITS: raise UnitMismatch("unknown arithmetic unit: "+part)
        dimension,scale=UNITS[part]
        if dimension!="dimensionless": dimensions[dimension]=dimensions.get(dimension,0)+1
        factor*=scale
    return dimensions,factor

def conversion(src, dst):
    a,x=unit_definition(src); b,y=unit_definition(dst)
    if a!=b: raise UnitMismatch(f"{src} incompatible with {dst}")
    return x/y

@dataclass(frozen=True, eq=False)
class Signal:
    data: np.ndarray
    clock: Clock
    units: tuple[str, ...] = ("1",)
    channels: tuple[str, ...] = ()
    metadata: dict = field(default_factory=dict)
    def __post_init__(self):
        a = np.asarray(self.data)
        if a.ndim == 1: a = a[None,:]
        if a.ndim != 2 or a.dtype.kind not in "iufc":
            raise ValidationError("expected numeric (channels,samples)")
        if not isinstance(self.clock, Clock): raise ValidationError("explicit Clock required")
        admit(*a.shape, arrays=2)
        rational(self.clock.t0+(a.shape[1]-1)/self.clock.rate)
        rational(a.shape[1]/self.clock.rate)
        a = a.astype("<c16" if np.iscomplexobj(a) else "<f8", copy=False)
        if not np.all(np.isfinite(a)): raise NumericalError("nonfinite samples")
        units = tuple(self.units)
        if len(units) == 1: units *= a.shape[0]
        names = tuple(self.channels) or tuple(f"ch{i+1}" for i in range(a.shape[0]))
        if len(units) != a.shape[0] or len(names) != a.shape[0] or len(set(names)) != len(names):
            raise ValidationError("invalid channel metadata")
        if any(not isinstance(s,str) or not s for s in (*names,*units)):
            raise ValidationError("invalid channel label/unit")
        object.__setattr__(self,"data",readonly(a))
        object.__setattr__(self,"units",units)
        object.__setattr__(self,"channels",names)
        if not isinstance(self.metadata,dict): raise ValidationError("signal metadata must be a mapping")
        json.dumps(self.metadata,allow_nan=False)
        object.__setattr__(self,"metadata",freeze(self.metadata))
    @property
    def n(self): return self.data.shape[1]
    @property
    def duration(self): return self.n / self.clock.rate
    @property
    def last_time(self): return self.clock.t0 + (self.n-1)/self.clock.rate
    @property
    def time(self): return float(self.clock.t0)+np.arange(self.n)/float(self.clock.rate)
    def replace(self, data, clock=None, units=None, metadata=None):
        return Signal(data, clock or self.clock, units or self.units, self.channels, self.metadata if metadata is None else metadata)
    def calibrated(self,scale,offset=0.,units=("1",)):
        """Explicit affine calibration; never infer physical units from counts."""
        a=np.asarray(scale,dtype=float); b=np.asarray(offset,dtype=float)
        if a.ndim>1 or b.ndim>1 or a.size not in (1,len(self.units)) or b.size not in (1,len(self.units)) or not np.all(np.isfinite(a)) or not np.all(np.isfinite(b)) or np.any(a==0):
            raise ValidationError("invalid calibration parameters")
        target=tuple(units)
        if len(target)==1: target*=len(self.units)
        if len(target)!=len(self.units): raise UnitMismatch("calibration unit count")
        for u in target: unit_definition(u)
        y=self.data*a.reshape(-1,1)+b.reshape(-1,1)
        return self.replace(y,units=target,metadata={**self.metadata,"calibration":{"scale":a.tolist(),"offset":b.tolist(),"source_units":self.units,"target_units":target}})
    def digest(self):
        h = hashlib.sha256(self.data.tobytes())
        h.update(repr((self.data.shape,self.data.dtype.str,self.clock,self.units,self.channels)).encode())
        h.update(json.dumps(self.metadata,sort_keys=True,separators=(",",":"),allow_nan=False).encode())
        return h.hexdigest()

def aligned(x,y, same_length=True):
    if x.clock != y.clock: raise ClockMismatch("explicit resampling/alignment required")
    if x.channels != y.channels or (same_length and x.n != y.n):
        raise ValidationError("channel/length mismatch")

def add(x,y):
    aligned(x,y)
    factors = np.array([conversion(b,a) for a,b in zip(x.units,y.units)])[:,None]
    return x.replace(x.data+y.data*factors,metadata={"operation":"add","inputs":[x.digest(),y.digest()]})

def multiply(x,y):
    aligned(x,y)
    for u in (*x.units,*y.units): unit_definition(u)
    return x.replace(x.data*y.data, units=tuple(b if a=="1" else a if b=="1" else f"{a}*{b}" for a,b in zip(x.units,y.units)),metadata={"operation":"multiply","inputs":[x.digest(),y.digest()]})

class FrozenDict(dict):
    """JSON-compatible immutable metadata."""
    def _blocked(self,*a,**k): raise TypeError("immutable metadata")
    __setitem__=__delitem__=clear=pop=popitem=setdefault=update=__ior__=_blocked

def freeze(x):
    if isinstance(x,np.ma.MaskedArray):
        return np.ma.array(readonly(np.asarray(x)),mask=readonly(np.ma.getmaskarray(x)),copy=False)
    if isinstance(x,np.ndarray): return readonly(x)
    if isinstance(x,dict): return FrozenDict({k:freeze(v) for k,v in x.items()})
    if isinstance(x,(tuple,list)): return tuple(freeze(v) for v in x)
    return x
