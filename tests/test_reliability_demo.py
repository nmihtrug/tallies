import subprocess
import sys
from pathlib import Path

DEMO = Path(__file__).resolve().parent.parent / "examples" / "reliability_demo.py"


def test_demo_runs_without_spreadsheet_modules():
    code = (f"import runpy, sys; runpy.run_path({str(DEMO)!r}, run_name='__main__'); "
            "bad=[m for m in sys.modules if m.startswith('tallies.') and not m.startswith('tallies.reliability')]; "
            "assert not bad, bad")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True)
    assert out.returncode == 0, out.stderr
    assert "billing" in out.stdout and "abstain" in out.stdout
