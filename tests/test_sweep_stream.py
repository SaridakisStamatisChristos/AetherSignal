import pytest
from aethersignal.experiments import catalog,iter_sweep
from aethersignal.core.types import Cancelled

def test_stream_sweep_cancel_preserves_points():
    flag=[False]
    it=iter_sweep(catalog()["am"],"y.mu",[.2,.5,.8],lambda:flag[0])
    first=next(it); assert first[1] is not None
    flag[0]=True
    with pytest.raises(Cancelled): next(it)
    assert first[1].outputs["s.out"].values[0,900]==pytest.approx(.1,abs=1e-8)
