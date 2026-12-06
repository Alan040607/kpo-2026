import io
import zipfile

import pytest

from analysis.analyzer import analyze


def archive(files):
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as zipped:
        for name, value in files.items():
            zipped.writestr(name, value)
    return output.getvalue()


@pytest.mark.parametrize("name,data,success", [
    ("main.py", b"print('hello')", True),
    ("main.py", b"def x(\n", False),
    ("main.py", b"return 1", False),
    ("main.py", b"break", False),
    ("main.py", b"await foo()", False),
    ("main.py", b"def f(x, x): pass", False),
    ("main.py", b"", False),
    ("main.py", b"  \n", False),
    ("main.py", b"\x00", False),
    ("main.py", b"# coding: latin-1\nx='\xe9'", True),
    ("main.txt", b"hello", False),
    ("a.zip", b"not zip", False),
    ("a.zip", archive({"project/main.py": "x=1"}), True),
    ("a.zip", archive({"README.md": "hello"}), False),
    ("a.zip", archive({"main.py": ""}), False),
    ("a.zip", archive({"main.py": "x="}), False),
    ("a.zip", archive({"../main.py": "x=1"}), False),
    ("a.zip", archive({"/main.py": "x=1"}), False),
    ("a.zip", archive({"C:/main.py": "x=1"}), False),
    ("a.zip", archive({f"{i}.py": "x=1" for i in range(101)}), False),
])
def test_analysis(name, data, success):
    assert analyze(name, data)["success"] is success


def test_unpacked_limit():
    data = archive({"main.py": "#" * (20 * 1024 * 1024 + 1)})
    assert not analyze("a.zip", data)["success"]


def test_symlink():
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w") as zipped:
        entry = zipfile.ZipInfo("main.py")
        entry.external_attr = 0o120777 << 16
        zipped.writestr(entry, "elsewhere")
    assert not analyze("a.zip", output.getvalue())["success"]
