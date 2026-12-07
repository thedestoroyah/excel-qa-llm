"""Đóng gói bài nộp dist/AI26C0057.zip (Dockerfile ở gốc zip); không bao giờ chứa .env, cache, log hay dữ liệu.

Chạy: python tools/make_zip.py
"""
import sys
import zipfile
from pathlib import Path

FILES = [
    "main.py", "config.py", "excel_loader.py", "renderer.py", "llm.py", "sandbox.py", "solvers.py",
    "formatter.py", "voter.py", "pipeline.py", "eval.py", "requirements.txt", "requirements-dev.txt",
    ".env.example", "README.md", "pytest.ini", "Dockerfile", ".dockerignore",
]
TEAM = "AI26C0057"  # BTC yêu cầu tên zip = tên đội
DIRS = ["prompts", "tests", "tools"]
MAX_BYTES = 100 * 1024 * 1024


def build_zip(root: Path, out: Path) -> list[str]:
    """Nén các file trong danh sách cho phép (FILES, DIRS) của `root` vào `out`.

    Returns:
        Danh sách đường dẫn trong zip.

    Raises:
        RuntimeError: zip từ 100 MB trở lên.
    """
    paths = [root / f for f in FILES]
    paths += [p for d in DIRS for p in sorted((root / d).rglob("*")) if p.is_file() and "__pycache__" not in p.parts]
    names = [p.relative_to(root).as_posix() for p in paths]
    out.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as zf:
        for path, name in zip(paths, names):
            zf.write(path, name)
    if out.stat().st_size >= MAX_BYTES:
        raise RuntimeError(f"{out} is {out.stat().st_size} bytes, over the 100 MB limit")
    return names


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[1]
    target = root / "dist" / f"{TEAM}.zip"
    print("\n".join(build_zip(root, target)))
    print(f"-> {target}", file=sys.stderr)
