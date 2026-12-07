import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))

from make_zip import build_zip  # noqa: E402


def test_zip_contains_sources_and_excludes_secrets(tmp_path):
    out = tmp_path / "submission.zip"
    names = build_zip(ROOT, out)
    with zipfile.ZipFile(out) as zf:
        listed = set(zf.namelist())
    assert set(names) == listed
    for required in ["Dockerfile", "main.py", "README.md", "requirements.txt", ".env.example", "prompts/code_system.txt"]:
        assert required in listed
    assert ".env" not in listed
    assert not any(n.startswith(("cache/", "logs/", "Public data")) or "__pycache__" in n for n in listed)
    assert out.stat().st_size < 100 * 1024 * 1024
