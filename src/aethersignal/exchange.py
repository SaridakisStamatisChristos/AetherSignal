"""Standalone typed sibling fixtures; no sibling package or network dependency."""
import numpy as np
from .core.types import ValidationError,unit_definition,freeze
from .export import import_control_response

def grid_sweep(parameters,metrics,seed,status,units):
    p=np.asarray(parameters,dtype=float); m=np.asarray(metrics,dtype=float)
    if p.ndim!=2 or m.ndim!=2 or len(p)!=len(m) or not len(p): raise ValidationError("grid sweep requires aligned two-dimensional rows")
    if len(status)!=len(p) or any(x not in ("complete","failed","cancelled") for x in status): raise ValidationError("invalid point status")
    if len(units)!=m.shape[1]: raise ValidationError("metric unit count mismatch")
    for u in units: unit_definition(u)
    if not np.all(np.isfinite(p)) or not np.all(np.isfinite(m)): raise ValidationError("nonfinite grid data; use explicit validity mask")
    if type(seed) is not int or not 0<=seed<2**64: raise ValidationError("invalid seed")
    return freeze({"parameters":p,"metrics":m,"status":list(status),"valid_rows":np.array([s=="complete" for s in status]),"units":list(units),"seed":seed,"convention":"row-major parameter and metric columns"})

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
    arrays={}
    for i,(name,value) in enumerate(run.outputs.items()):
        if isinstance(value,Signal): arrays[f"series_{i}"]=value.data
        elif isinstance(value,Spectrum): arrays[f"spectrum_{i}"]=value.values
    return freeze({**arrays,"array_sources":[name for name in run.outputs],"method":method,"equations":equations,"references":references,"uncertainty":uncertainty,"reproduce":reproduce,"source_run_id":run.run_id,"measurements":measurements(run),"provenance":dict(run.manifest),"record_convention":"research metadata; arrays remain in source run"})
