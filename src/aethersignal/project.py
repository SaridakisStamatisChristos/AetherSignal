"""Declarative project JSON and bounded archive transport."""
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
import hashlib, json, os, re, stat, tempfile, zipfile, io, math
import numpy as np
from .core.types import Signal, Clock, rational, admit, MAX_BYTES
from .core.types import ValidationError, ResourceLimit

MAX_JSON=64*2**20
ID=re.compile(r"[a-zA-Z0-9_-]{1,64}\Z")
def canonical(x): return json.dumps(x,sort_keys=True,separators=(",",":"),ensure_ascii=False,allow_nan=False).encode("utf-8")
def digest(x): return hashlib.sha256(canonical(x)).hexdigest()
def strict_json(data):
    if len(data)>MAX_JSON: raise ResourceLimit("JSON size")
    def pairs(items):
        d={}
        for k,v in items:
            if k in d: raise ValidationError("duplicate JSON key: "+k)
            d[k]=v
        return d
    def invalid(x): raise ValidationError("nonfinite JSON: "+x)
    try:
        obj=json.loads(data,object_pairs_hook=pairs,parse_constant=invalid)
        canonical(obj)
    except (ValueError,TypeError,UnicodeError,RecursionError) as exc: raise ValidationError("invalid JSON: "+str(exc)) from exc
    return obj

def validate_document(d):
    required={"schema","project_id","title","root_seed","nodes","edges","outputs"}
    if not isinstance(d,dict) or not required<=d.keys() or d.keys()-required-{"assets","views","extensions"}:
        raise ValidationError("invalid project fields")
    if d["schema"]!="aethersignal.project/1.0": raise ValidationError("unsupported project schema")
    if not isinstance(d["project_id"],str) or not ID.fullmatch(d["project_id"]) or not isinstance(d["title"],str): raise ValidationError("invalid project ID/title")
    if type(d["root_seed"]) is not int or not 0<=d["root_seed"]<2**64: raise ValidationError("invalid seed")
    if not isinstance(d["nodes"],list) or not 0<=len(d["nodes"])<=256: raise ResourceLimit("graph node count")
    if not isinstance(d["edges"],list) or len(d["edges"])>1024 or not isinstance(d["outputs"],list):
        raise ValidationError("invalid graph collections")
    ids=set()
    for n in d["nodes"]:
        if not isinstance(n,dict) or set(n)!={"id","kind","params"} or not isinstance(n["id"],str) or not ID.fullmatch(n["id"]) or n["id"] in ids or not isinstance(n["kind"],str) or not isinstance(n["params"],dict):
            raise ValidationError("invalid/duplicate node")
        ids.add(n["id"])
    for e in d["edges"]:
        if not isinstance(e,dict) or set(e)!={"source","target"} or any(not isinstance(v,str) or len(v)>130 for v in e.values()): raise ValidationError("invalid edge")
    if any(not isinstance(o,str) for o in d["outputs"]) or len(set(d["outputs"]))!=len(d["outputs"]): raise ValidationError("invalid outputs")
    assets=d.get("assets",[])
    if not isinstance(assets,list) or len(assets)>256: raise ValidationError("invalid asset list")
    seen=set()
    for a in assets:
        if not isinstance(a,dict) or not {"id","path","sha256","shape","dtype","clock","channels","units"}<=set(a) or set(a)-{"id","path","sha256","shape","dtype","clock","channels","units","metadata"}: raise ValidationError("invalid asset manifest")
        if not isinstance(a["id"],str) or not ID.fullmatch(a["id"]) or a["id"].casefold() in seen or a["path"]!="arrays/"+a["id"]+".npy": raise ValidationError("unsafe/duplicate asset")
        seen.add(a["id"].casefold())
        if not isinstance(a["sha256"],str) or not re.fullmatch("[0-9a-f]{64}",a["sha256"]): raise ValidationError("invalid checksum")
        if not isinstance(a["shape"],list) or len(a["shape"])!=2 or any(type(v) is not int for v in a["shape"]): raise ValidationError("invalid asset shape")
        admit(*a["shape"],arrays=2)
        if a["dtype"] not in ("<f8","<c16"): raise ValidationError("unsupported canonical dtype")
    for name in ("views","extensions"):
        if name in d and not isinstance(d[name],dict): raise ValidationError("invalid "+name)
    positions=d.get("views",{}).get("positions",{})
    if not isinstance(positions,dict) or any(not isinstance(k,str) or not isinstance(v,(tuple,list)) or len(v)!=2 or any(type(x) not in (int,float) or not math.isfinite(x) or abs(x)>1e8 for x in v) for k,v in positions.items()): raise ValidationError("invalid graph positions")
    canonical(d)

CURRENT_SCHEMA="aethersignal.project/1.0"
def _migrate_09(d):
    """Explicit legacy draft dialect: same graph grammar, optional seed."""
    d=dict(d); d["schema"]=CURRENT_SCHEMA
    d.setdefault("root_seed",0)
    return d

MIGRATIONS={"aethersignal.project/0.9":_migrate_09}
def migrate_document(d):
    if not isinstance(d,dict): raise ValidationError("project must be an object")
    version=d.get("schema")
    if version==CURRENT_SCHEMA: return d
    if version not in MIGRATIONS: raise ValidationError("unsupported project schema: "+str(version))
    old=digest(d); migrated=MIGRATIONS[version](d)
    extensions=dict(migrated.get("extensions",{}))
    extensions["aethersignal.migration"]={"source_schema":version,"source_sha256":old}
    migrated["extensions"]=extensions
    return migrated

def normalize_document(d):
    """Canonical defaults and stable ordering, preserving explicit output order."""
    from .engine import REGISTRY, clock
    import inspect
    # Round-trip to detach caller state and normalize tuples to JSON arrays.
    d=migrate_document(strict_json(canonical(d)))
    validate_document(d)
    for name,default in (("assets",[]),("views",{}),("extensions",{})): d.setdefault(name,default)
    for node in d["nodes"]:
        kind=node["kind"]
        if kind not in REGISTRY: raise ValidationError("unknown node kind: "+kind)
        _,_,_,signature,excluded=REGISTRY[kind]
        params=inspect.signature(signature).parameters
        p=node["params"]
        allowed=set(params)-excluded
        needed={k for k in allowed if params[k].default is inspect.Parameter.empty}
        if "clock" in excluded: allowed.add("fs"); needed.add("fs")
        if set(p)-allowed or needed-set(p): raise ValidationError("invalid parameter fields: "+node["id"])
        for k,v in params.items():
            if k not in excluded and v.default is not inspect.Parameter.empty: p.setdefault(k,v.default)
        if "clock" in excluded: p["fs"]=clock(p["fs"]).as_dict()
    d["nodes"].sort(key=lambda n:n["id"])
    d["edges"].sort(key=lambda e:(e["target"],e["source"]))
    d["assets"].sort(key=lambda a:a["id"])
    return strict_json(canonical(d))

def atomic_write(path, data, overwrite=False):
    path=Path(path); path.parent.mkdir(parents=True,exist_ok=True)
    if path.exists() and not overwrite: raise FileExistsError(path)
    fd,tmp=tempfile.mkstemp(dir=path.parent,prefix=".aethersignal-")
    try:
        with os.fdopen(fd,"wb") as f: f.write(data); f.flush(); os.fsync(f.fileno())
        if overwrite: os.replace(tmp,path)
        else:
            os.link(tmp,path); os.unlink(tmp)
    finally:
        if os.path.exists(tmp): os.unlink(tmp)


def bounded_npy(data,max_bytes=MAX_BYTES):
    """Validate header and exact byte length before NumPy allocation."""
    from numpy.lib import format as fmt
    if len(data)>max_bytes: raise ResourceLimit("NPY exceeds budget")
    f=io.BytesIO(data); v=fmt.read_magic(f)
    if v==(1,0): shape,fortran,dtype=fmt.read_array_header_1_0(f)
    elif v==(2,0): shape,fortran,dtype=fmt.read_array_header_2_0(f)
    else: raise ValidationError("unsupported NPY header")
    if len(shape)>4 or dtype.kind not in "biufc" or dtype.itemsize>16 or any(n<0 for n in shape):
        raise ValidationError("unsupported array dtype or rank")
    n=math.prod(shape)*dtype.itemsize
    if n>max_bytes or n!=len(data)-f.tell(): raise ValidationError("NPY data length mismatch or budget exceeded")
    f.seek(0)
    return np.load(f,allow_pickle=False)

def _asset_value(a,raw):
    if hashlib.sha256(raw).hexdigest()!=a["sha256"]: raise ValidationError("asset checksum mismatch: "+a["id"])
    x=bounded_npy(raw)
    if list(x.shape)!=a["shape"] or x.dtype.str!=a["dtype"]: raise ValidationError("asset shape/dtype mismatch")
    c=a["clock"]
    return Signal(x,Clock(c["num"],c["den"],rational(c["t0"])),tuple(a["units"]),tuple(a["channels"]),a.get("metadata",{}))

@dataclass(frozen=True)
class Project:
    _canonical: bytes
    _assets: tuple = ()
    @classmethod
    def from_dict(cls,d,assets=None):
        d=normalize_document(d)
        assets={} if assets is None else dict(assets)
        declared={a["id"]:a for a in d.get("assets",[])}
        if set(assets)!=set(declared): raise ValidationError("asset manifest/content mismatch")
        if sum(len(v) for v in assets.values())>MAX_BYTES: raise ResourceLimit("project asset budget")
        for id,raw in assets.items(): _asset_value(declared[id],raw)
        return cls(canonical(d),tuple(sorted((k,bytes(v)) for k,v in assets.items())))
    @classmethod
    def from_signal(cls,s,title="Imported signal"):
        buf=io.BytesIO(); np.save(buf,s.data,allow_pickle=False); raw=buf.getvalue()
        a={"id":"input","path":"arrays/input.npy","sha256":hashlib.sha256(raw).hexdigest(),"shape":list(s.data.shape),"dtype":s.data.dtype.str,"clock":s.clock.as_dict(),"channels":list(s.channels),"units":list(s.units),"metadata":s.metadata}
        d={"schema":"aethersignal.project/1.0","project_id":"imported","title":title,"root_seed":0,"nodes":[{"id":"source","kind":"samples","params":{"asset":"input"}}],"edges":[],"outputs":["source.out"],"assets":[a],"views":{},"extensions":{}}
        return cls.from_dict(d,{"input":raw})
    def edited(self,d): return self.from_dict(d,dict(self._assets))
    def asset(self,id):
        a=next((x for x in self.document.get("assets",[]) if x["id"]==id),None)
        if a is None: raise ValidationError("unknown asset: "+str(id))
        return _asset_value(a,dict(self._assets)[id])
    @property
    def document(self): return strict_json(self._canonical)
    @property
    def hash(self): return hashlib.sha256(self._canonical).hexdigest()
    @classmethod
    def load(cls,path):
        try: return cls._load(path)
        except (zipfile.BadZipFile,EOFError) as exc: raise ValidationError("malformed project archive") from exc
    @classmethod
    def _load(cls,path):
        path=Path(path); assets={}
        if path.suffix==".asig":
            with zipfile.ZipFile(path) as z:
                seen=set(); total=0
                if len(z.infolist())>257: raise ResourceLimit("archive member count")
                for m in z.infolist():
                    p=PurePosixPath(m.filename)
                    if m.is_dir() or p.is_absolute() or ".." in p.parts or "\\" in m.filename or ":" in m.filename or m.filename.casefold() in seen or stat.S_ISLNK(m.external_attr>>16):
                        raise ValidationError("unsafe archive member")
                    seen.add(m.filename.casefold()); total+=m.file_size
                    if m.file_size>256*2**20 or total>MAX_BYTES or m.file_size>max(1,m.compress_size)*1000: raise ResourceLimit("archive expansion limit")
                if "project.json" not in {m.filename for m in z.infolist()}: raise ValidationError("missing project manifest")
                info=z.getinfo("project.json")
                if info.file_size>MAX_JSON: raise ResourceLimit("project size")
                with z.open(info) as f: d=strict_json(f.read(MAX_JSON+1))
                d=migrate_document(d); validate_document(d)
                declared={"project.json"}|{a["path"] for a in d.get("assets",[])}
                if {m.filename for m in z.infolist()}!=declared: raise ValidationError("unexpected archive members")
                for a in d.get("assets",[]):
                    with z.open(a["path"]) as f: assets[a["id"]]=f.read(256*2**20+1)
        else:
            root=path if path.is_dir() else path.parent
            manifest=path/"project.json" if path.is_dir() else path
            with manifest.open("rb") as f: d=strict_json(f.read(MAX_JSON+1))
            d=migrate_document(d); validate_document(d)
            total=0
            for a in d.get("assets",[]):
                f=root/a["path"]
                if f.is_symlink() or f.parent.is_symlink() or not f.resolve().is_relative_to(root.resolve()) or f.stat().st_size>256*2**20: raise ValidationError("unsafe asset path")
                total+=f.stat().st_size
                if total>MAX_BYTES: raise ResourceLimit("project asset budget")
                assets[a["id"]]=f.read_bytes()
        return cls.from_dict(d,assets)
    @classmethod
    def migrate_file(cls,source,destination):
        if Path(source).resolve()==Path(destination).resolve(): raise ValidationError("migration requires a separate destination; original retained")
        p=cls.load(source); p.save(destination); return p
    def save(self,path,overwrite=False):
        path=Path(path)
        if path.suffix==".asig":
            buf=io.BytesIO()
            # Stored arrays avoid hostile or self-incompatible compression ratios.
            with zipfile.ZipFile(buf,"w",compression=zipfile.ZIP_STORED) as z:
                z.writestr("project.json",self._canonical)
                for id,raw in self._assets: z.writestr("arrays/"+id+".npy",raw)
            data=buf.getvalue()
        else:
            if self._assets: raise ValidationError("asset-bearing projects must be saved as .asig")
            data=self._canonical
        atomic_write(path,data,overwrite)
