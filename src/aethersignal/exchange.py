"""Standalone typed sibling fixtures; no sibling package or network dependency."""
import numpy as np
from .core.types import ValidationError,unit_definition,freeze
from .export import import_control_response

def grid_sweep(parameters,metrics,seed,status,units,parameter_names=None,metric_names=None):
    p=np.asarray(parameters,dtype=float); m=np.asarray(metrics,dtype=float)
    if p.ndim!=2 or m.ndim!=2 or len(p)!=len(m) or not len(p): raise ValidationError("grid sweep requires aligned two-dimensional rows")
    if len(status)!=len(p) or any(x not in ("complete","failed","cancelled") for x in status): raise ValidationError("invalid point status")
    if len(units)!=m.shape[1]: raise ValidationError("metric unit count mismatch")
    for u in units: unit_definition(u)
    if not np.all(np.isfinite(p)) or not np.all(np.isfinite(m)): raise ValidationError("nonfinite grid data; use explicit validity mask")
    if type(seed) is not int or not 0<=seed<2**64: raise ValidationError("invalid seed")
    def names(values,width,prefix):
        values=list(values) if values is not None else [f"{prefix}_{i+1}" for i in range(width)]
        if len(values)!=width or any(not isinstance(v,str) or not v.strip() for v in values) or len(set(values))!=width: raise ValidationError("invalid column names")
        return values
    return freeze({"parameters":p,"metrics":m,"parameter_names":names(parameter_names,p.shape[1],"parameter"),"metric_names":names(metric_names,m.shape[1],"metric"),"status":list(status),"valid_rows":np.array([s=="complete" for s in status]),"units":list(units),"seed":seed,"convention":"row-major parameter and metric columns"})

def grid_slice(values,axis,clock,units=("1",),channels=()):
    for u in units: unit_definition(u)
    return import_control_response(axis,values,clock,units,channels)

def mathematical_reference(formula_id,clock,n,parameters):
    """Allowlisted executable formulas only; no evaluation of arbitrary text."""
    from .core.generators import tone,chirp,impulse
    allowed={"tone":tone,"linear_chirp":chirp,"impulse":impulse}
    if formula_id not in allowed or not isinstance(parameters,dict): raise ValidationError("unsupported formula ID")
    try: result=allowed[formula_id](clock,n,**parameters)
    except TypeError as e: raise ValidationError("invalid formula parameters") from e
    return result.replace(result.data,metadata={**result.metadata,"formula_id":formula_id,"reference_parameters":parameters})

def research_bundle(run,method,equations,references,uncertainty,reproduce):
    from .experiments import measurements
    if not isinstance(method,str) or not method.strip() or not isinstance(reproduce,str) or not reproduce.strip(): raise ValidationError("method and reproduction command required")
    if not isinstance(equations,list) or not all(isinstance(x,str) for x in equations) or not isinstance(references,list) or not all(isinstance(x,str) for x in references): raise ValidationError("explicit equation and source lists required")
    from .core.types import Signal
    from .core.spectrum import Spectrum
    from .core.timefreq import TimeFrequency
    from .export import arrays_for
    arrays={}; sources={}; axes={}
    for i,(name,value) in enumerate(run.outputs.items()):
        if isinstance(value,(Signal,Spectrum,TimeFrequency)):
            values,meta=arrays_for(value)
            axes[name]=meta
            for key,arr in values.items():
                id=f"output_{i}_{key}"; arrays[id]=arr; sources[id]=name
    return freeze({**arrays,"array_sources":sources,"axis_metadata":axes,"method":method,"equations":equations,"references":references,"uncertainty":uncertainty,"reproduce":reproduce,"source_run_id":run.run_id,"measurements":measurements(run),"provenance":dict(run.manifest),"record_convention":"research metadata; arrays remain in source run"})

def mathematical_filter(numerator,denominator,clock):
    """Import a real discrete transfer function; reject unstable realizations."""
    from scipy.signal import tf2sos
    from .core.filters import manual_fir,manual_sos
    from .core.types import Clock
    if not isinstance(clock,Clock): raise ValidationError("explicit sample clock required")
    if np.iscomplexobj(numerator) or np.iscomplexobj(denominator): raise ValidationError("real coefficients required")
    b=np.asarray(numerator,dtype=float); a=np.asarray(denominator,dtype=float)
    if b.ndim!=1 or a.ndim!=1 or not 1<=len(b)<=33 or not 1<=len(a)<=33 or not np.all(np.isfinite(b)) or not np.all(np.isfinite(a)) or a[0]==0:
        raise ValidationError("invalid bounded transfer function")
    if len(a)==1: return manual_fir(b/a[0],clock.rate)
    return manual_sos(tf2sos(b,a,pairing="nearest"),clock.rate)
