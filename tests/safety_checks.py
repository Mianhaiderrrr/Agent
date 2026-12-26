"""Lightweight static checks; run with the agent Python."""
from pathlib import Path
p = Path(__file__).resolve().parents[1] / "app" / "main.py"
s = p.read_text(encoding="utf-8")
assert '127.0.0.1' in (p.parent.parent / "start.ps1").read_text(encoding="utf-8")
assert "subprocess.run(" in s
assert "shell=True" not in s
assert "os.system(" not in s
assert "safe_path" in s
assert "relative_to(PROJECT)" in s
assert "manual_review" in s
print("Static safety checks passed.")
