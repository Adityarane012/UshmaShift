"""GET /evidence serves the same payload as data/scenarios/evidence.json (the offline copy)."""
import json

from fastapi.testclient import TestClient

from api.main import app
from ushma import scenarios


def test_live_evidence_equals_the_committed_file():
    live = TestClient(app).get("/evidence")
    assert live.status_code == 200
    committed = json.loads((scenarios.data_dir() / "evidence.json").read_text(encoding="utf-8"))
    assert live.json() == committed
    assert committed["available"] is True
