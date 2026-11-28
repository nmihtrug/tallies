import json
from datetime import datetime

from tallies.types import Answer, Evidence, Step


def test_answer_to_dict_is_json_serialisable():
    ans = Answer(
        question="q", value=datetime(2026, 4, 9), answer_type="date", abstained=False,
        reason=None, confidence=0.9,
        evidence=Evidence(sql="SELECT 1", columns=["d"], rows=[(datetime(2026, 4, 9),)] * 30),
        steps=[Step("plan", {"ok": True})],
    )
    d = ans.to_dict()
    json.dumps(d)
    assert d["value"] == "2026-04-09T00:00:00"
    assert len(d["evidence"]["rows"]) == 20
