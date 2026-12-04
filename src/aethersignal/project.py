"""Declarative project JSON and bounded archive transport."""
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
import hashlib, json, os, re, stat, tempfile, zipfile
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
    obj=json.loads(data,object_pairs_hook=pairs,parse_constant=invalid)
    canonical(obj)
    return obj

def validate_document(d):
    required={"schema","project_id","title","root_seed","nodes","edges","outputs"}
    if not isinstance(d,dict) or not required<=d.keys() or d.keys()-required-{"assets","views","extensions"}:
        raise ValidationError("invalid project fields")
    if d["schema"]!="aethersignal.project/1.0": raise ValidationError("unsupported project schema")
    if not isinstance(d["project_id"],str) or not ID.fullmatch(d["project_id"]) or not isinstance(d["title"],str): raise ValidationError("invalid project ID/title")
    if type(d["root_seed"]) is not int or not 0<=d["root_seed"]<2**64: raise ValidationError("invalid seed")
    if not isinstance(d["nodes"],list) or not 1<=len(d["nodes"])<=256: raise ResourceLimit("graph node count")
    if not isinstance(d["edges"],list) or len(d["edges"])>1024 or not isinstance(d["outputs"],list) or not d["outputs"]:
        raise ValidationError("invalid graph collections")
    ids=set()
    for n in d["nodes"]:
        if not isinstance(n,dict) or set(n)!={"id","kind","params"} or not isinstance(n["id"],str) or not ID.fullmatch(n["id"]) or n["id"] in ids or not isinstance(n["kind"],str) or not isinstance(n["params"],dict):
            raise ValidationError("invalid/duplicate node")
        ids.add(n["id"])
    for e in d["edges"]:
        if not isinstance(e,dict) or set(e)!={"source","target"} or any(not isinstance(v,str) or len(v)>130 for v in e.values()): raise ValidationError("invalid edge")
    if any(not isinstance(o,str) for o in d["outputs"]) or len(set(d["outputs"]))!=len(d["outputs"]): raise ValidationError("invalid outputs")
    if d.get("assets",[]): raise ValidationError("external project assets not supported by this candidate")
    canonical(d)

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

@dataclass(frozen=True)
class Project:
    _canonical: bytes
    @classmethod
    def from_dict(cls,d):
        validate_document(d)
        return cls(canonical(d))
    @property
    def document(self): return strict_json(self._canonical)
    @property
    def hash(self): return hashlib.sha256(self._canonical).hexdigest()
    @classmethod
    def load(cls,path):
        path=Path(path)
        if path.is_dir(): path=path/"project.json"
        if path.suffix==".asig":
            with zipfile.ZipFile(path) as z:
                seen=set(); total=0
                for m in z.infolist():
                    p=PurePosixPath(m.filename)
                    if p.is_absolute() or ".." in p.parts or "\\" in m.filename or ":" in m.filename or m.filename.casefold() in seen or stat.S_ISLNK(m.external_attr>>16):
                        raise ValidationError("unsafe archive member")
                    seen.add(m.filename.casefold()); total+=m.file_size
                    if m.file_size>256*2**20 or total>512*2**20 or m.file_size>max(1,m.compress_size)*1000: raise ResourceLimit("archive expansion limit")
                if seen!={"project.json"}: raise ValidationError("unsupported archive members")
                info=z.getinfo("project.json")
                if info.file_size>MAX_JSON: raise ResourceLimit("project size")
                with z.open(info) as f: data=f.read(MAX_JSON+1)
        else:
            with path.open("rb") as f: data=f.read(MAX_JSON+1)
        return cls.from_dict(strict_json(data))
    def save(self,path,overwrite=False):
        import io
        path=Path(path)
        if path.suffix==".asig":
            buf=io.BytesIO()
            with zipfile.ZipFile(buf,"w",compression=zipfile.ZIP_DEFLATED) as z: z.writestr("project.json",self._canonical)
            data=buf.getvalue()
        else: data=self._canonical
        atomic_write(path,data,overwrite)
