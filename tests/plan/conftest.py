import pandas as pd
import pytest

from tallies.profile import build_profile
from tallies.store import Store


def _sales():
    return pd.DataFrame({
        "Mã đơn": ["DH01", "DH01", "DH02", "DH03", "DH04", "DH05"],
        "Ngày": pd.to_datetime(["2026-03-01", "2026-03-01", "2026-03-05", "2026-04-02", "2026-04-10", "2026-04-20"]),
        "Món": ["Cà phê", "Trà", "Bánh", "Cà phê", "Sữa", "Trà"],
        "Thành tiền": [35000.0, 30000.0, 20000.0, 35000.0, 25000.0, 30000.0],
    })


def _orders():
    return pd.DataFrame({"Mã đơn": ["DH01", "DH02", "DH03", "DH04", "DH05"],
                         "Khách": ["Lan", "Minh", "Lan", "An", "Minh"]})


@pytest.fixture
def frames():
    return {"sales": _sales(), "orders": _orders()}


@pytest.fixture
def profile(frames):
    return build_profile(frames)


@pytest.fixture
def store(frames):
    return Store.from_frames(frames)


@pytest.fixture
def run(profile, store):
    from tallies.plan.compile import compile_plan, extract_value
    from tallies.plan.schema import QueryPlan

    def go(plan: dict):
        qp = QueryPlan.model_validate(plan)
        cq = compile_plan(qp, profile)
        return extract_value(store.run(cq.sql, cq.params), qp)
    return go
