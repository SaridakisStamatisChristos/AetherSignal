import json
import numpy as np
import pytest
from aethersignal import Clock,Signal,Engine,Project
from aethersignal.experiments import catalog
from aethersignal.export import export_exchange_record,import_exchange_record,inspect_run,restore_run,sha
from aethersignal.core.types import ValidationError

def test_missing_output_index(tmp_path):
    p=tmp_path/"run"; Engine().run(catalog()["fourier"]).export(p)
    m=json.loads((p/"run.json").read_text())
    m["outputs"].pop("x.out"); (p/"run.json").write_text(json.dumps(m))
    with pytest.raises(ValidationError,match="output index"): inspect_run(p)

def test_exchange_axis_mismatch_even_with_valid_hash(tmp_path):
    x=Signal([1,2],Clock(7)); p=tmp_path/"series"
    export_exchange_record(x,p,"uniform_series")
    f=p/"exchange.json"; m=json.loads(f.read_text())
    a=next(a for a in m["arrays"] if a["id"]=="time_s")
    dst=p/a["path"]; np.save(dst,np.array([0.,2.]))
    a["sha256"]=sha(dst); a["size"]=dst.stat().st_size
    f.write_text(json.dumps(m))
    with pytest.raises(ValidationError,match="axis"): import_exchange_record(p)

def test_project_layout_validation():
    d=catalog()["fourier"].document; d["views"]["positions"]={"x":[1]}
    with pytest.raises(ValidationError,match="positions"): Project.from_dict(d)
