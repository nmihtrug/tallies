from datetime import datetime

import pandas as pd

from tallies.profile import build_profile, render_profile


def sales():
    return pd.DataFrame({
        "Mã đơn": ["DH01", "DH01", "DH02", "DH03", "DH04", "DH05"],
        "Ngày": pd.to_datetime(["2026-03-01", "2026-03-01", "2026-03-05", "2026-04-02", "2026-04-10", "2026-04-20"]),
        "Món": ["Cà phê", "Trà", "Bánh", "Cà phê", "Sữa", "Trà"],
        "Thành tiền": [35000.0, 30000.0, 20000.0, 35000.0, 25000.0, 30000.0],
    })


def test_roles_and_values():
    p = build_profile({"sales": sales()})
    t = p.tables[0]
    roles = {c.name: c.role for c in t.columns}
    assert roles == {"Mã đơn": "id", "Ngày": "time", "Món": "category", "Thành tiền": "measure"}
    mon = p.column("sales", "Món")
    assert mon.dtype == "text" and sorted(mon.values) == ["Bánh", "Cà phê", "Sữa", "Trà"]
    assert p.column("sales", "Thành tiền").values is None
    assert p.max_date() == datetime(2026, 4, 20)


def test_join_keys_detected():
    orders = pd.DataFrame({"Mã đơn": ["DH01", "DH02", "DH03"], "Khách": ["Lan", "Minh", "An"]})
    p = build_profile({"sales": sales(), "orders": orders})
    assert ("sales", "Mã đơn", "orders", "Mã đơn") in p.join_keys or ("orders", "Mã đơn", "sales", "Mã đơn") in p.join_keys


def test_render_profile_is_bounded():
    wide = pd.DataFrame({f"col_{i}": [f"v{i}_{j}" for j in range(5)] for i in range(300)})
    text = render_profile(build_profile({"wide": wide}), max_chars=6000)
    assert len(text) <= 6000
    assert "col_0" in text


def test_render_profile_mentions_columns_and_ranges():
    text = render_profile(build_profile({"sales": sales()}))
    assert "Thành tiền" in text and "2026-03-01" in text and "Cà phê" in text
