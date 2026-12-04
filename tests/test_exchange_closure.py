import json
import numpy as np
import pytest
from aethersignal import Clock,Engine
from aethersignal.exchange import grid_sweep,grid_slice,mathematical_reference,research_bundle
from aethersignal.export import export_exchange_record,import_exchange_record
from aethersignal.experiments import catalog
from aethersignal.core.types import ValidationError

def test_independent_grid_consumer(tmp_path):
    a=grid_sweep([[1],[2]],[[.25],[.5]],42,["complete","failed"],["1"])
    p=tmp_path/"grid"; export_exchange_record(a,p,"sweep")
    m=json.loads((p/"exchange.json").read_text(encoding="utf-8"))
    assert m["record_type"]=="sweep"
    record=next(x for x in m["arrays"] if x["id"]=="metrics")
    np.testing.assert_array_equal(np.load(p/record["path"],allow_pickle=False),[[.25],[.5]])
    b=import_exchange_record(p); assert b["status"]==("complete","failed")
    assert b["valid_rows"].tolist()==[True,False]
    with pytest.raises(ValidationError): grid_slice([1,2],[0,.3],Clock(4))

def test_math_and_research_fixture(tmp_path):
    a=mathematical_reference("tone",Clock(8),8,{"frequency_hz":2})
    np.testing.assert_allclose(a.data[0],np.cos(np.pi*np.arange(8)/2),atol=1e-12)
    with pytest.raises(ValidationError): mathematical_reference("eval",Clock(8),8,{})
    r=Engine().run(catalog()["fourier"])
    bundle=research_bundle(r,"Coherent DFT",["X[k]=sum x[n] exp(-j2pi kn/N)"],[],{"kind":"deterministic fixture"},"aethersignal run example.asig --out run")
    p=tmp_path/"research"; export_exchange_record(bundle,p,"experiment",r.run_id)
    b=import_exchange_record(p); assert b["source_run_id"]==r.run_id and b["references"]==()
    assert b["measurements"]["s.out"]["channels"][0]["peak_hz"]==440
