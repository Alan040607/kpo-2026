"""Generate intentionally invalid input outside the project's Python modules."""
from pathlib import Path
from zipfile import ZipFile

root = Path(__file__).resolve().parents[1] / "examples"
root.mkdir(exist_ok=True)
(root / "invalid.py.txt").write_text("def broken(\n", encoding="utf-8")
with ZipFile(root / "valid_project.zip", "w") as archive:
    archive.write(root / "valid.py", "project/main.py")
    archive.writestr("project/README.md", "Example project")
with ZipFile(root / "readme_only.zip", "w") as archive:
    archive.writestr("README.md", "No source files here")
with ZipFile(root / "invalid_project.zip", "w") as archive:
    archive.writestr("main.py", "def broken(\n")
(root / "broken.zip").write_bytes(b"not a zip")
