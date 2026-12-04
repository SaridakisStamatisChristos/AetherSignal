"""Machine-readable registry and non-executing graph diagnostics."""
import inspect
from .core.types import ValidationError

INTEGER={"n","nfft","length","hop","segment","taps","order","up","down","index","width","harmonics","count","samples_per_symbol","samples","padlen","channel"}
BOOLEAN={"allow_alias","bandlimited","step","shift","suppressed","allow_overmodulation","interior_only"}
NUMBER={"frequency_hz","amplitude","phase_rad","f0","f1","sigma","mean","fc","mu","carrier","phase","deviation","q","rp","rs","ebn0_db","bandwidth_hz"}
def node_schema(kind):
    from .engine import REGISTRY
    ports,result,_,signature,excluded=REGISTRY[kind]
    props={}; required=[]
    for key,p in inspect.signature(signature).parameters.items():
        if key in excluded: continue
        if key in INTEGER: schema={"type":"integer"}
        elif key in BOOLEAN: schema={"type":"boolean"}
        elif key in NUMBER and not (kind=="response" and key=="frequency_hz"): schema={"type":"number"}
        elif key in ("coefficients","bits","state","frequency_hz","units"): schema={"type":"array"}
        elif key in ("cutoff_hz","scale","offset"): schema={"type":["number","array"]}
        elif key in ("window",): schema={"type":["string","array"]}
        elif key=="fs": schema={"type":["number","string","object"]}
        else: schema={"type":"string"}
        if p.default is inspect.Parameter.empty: required.append(key)
        else:
            schema["default"]=p.default
            if p.default is None:
                t=schema["type"]; schema["type"]=(t if isinstance(t,list) else [t])+["null"]
        props[key]=schema
    if "clock" in excluded:
        props["fs"]={"type":"object","required":["num"],"properties":{"num":{"type":"integer","minimum":1},"den":{"type":"integer","minimum":1},"t0":{}},"additionalProperties":False}
        required.append("fs")
    # These are type schemas; operation-specific physical domains remain kernel checks.
    if kind=="apply": props["initial"]["enum"]=["zero","steady","explicit"]
    if kind=="symbols": props["scheme"]["enum"]=["bpsk","qpsk"]
    return {"type":"object","properties":props,"required":required,"additionalProperties":False,"x-inputs":ports,"x-output":result}

def graph_diagnostics(project):
    from .engine import REGISTRY,compile_project
    from graphlib import TopologicalSorter,CycleError
    from jsonschema import Draft202012Validator
    d=project.document; nodes={n["id"]:n for n in d["nodes"]}; errors=[]; linked=set(); deps={k:set() for k in nodes}
    def add(code,where,message): errors.append({"code":code,"location":where,"message":str(message)})
    for k,n in nodes.items():
        for e in Draft202012Validator(node_schema(n["kind"])).iter_errors(n["params"]): add("PARAMETER",k+"."+".".join(map(str,e.path)),e.message)
    for e in d["edges"]:
        a,_,ap=e["source"].partition("."); b,_,bp=e["target"].partition(".")
        if a not in nodes or b not in nodes or ap!="out": add("REFERENCE",e["target"],"unknown port"); continue
        ports=REGISTRY[nodes[b]["kind"]][0]
        if bp not in ports or ports[bp]!=REGISTRY[nodes[a]["kind"]][1] or e["target"] in linked:
            add("PORT",e["target"],"incompatible or duplicate port"); continue
        linked.add(e["target"]); deps[b].add(a)
    for k,n in nodes.items():
        for port in REGISTRY[n["kind"]][0]:
            if k+"."+port not in linked: add("MISSING_INPUT",k+"."+port,"connect required input")
    for out in d["outputs"]:
        if not out.endswith(".out") or out[:-4] not in nodes: add("OUTPUT",out,"unknown output")
    if not d["outputs"]: add("OUTPUT","graph","select an output")
    try: list(TopologicalSorter(deps).static_order())
    except CycleError: add("CYCLE","graph","cycle detected")
    if not errors:
        try: compile_project(project)
        except (ValueError,TypeError,KeyError,OverflowError) as e: add("PREFLIGHT","graph",e)
    return errors
