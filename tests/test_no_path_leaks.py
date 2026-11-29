"""Guard: tracked tests/docs must not contain machine-specific absolute paths."""

import re
import subprocess
from pathlib import Path

from common import replace_with_placeholders

ROOT = Path(__file__).resolve().parents[1]
LEAK_RE = re.compile(r"/home/(?!user/)[\w.-]+|/Users/|site-packages|pytest-of-")
SCANNED = ("tests", "docs")
SELF = Path(__file__).resolve()


def test_no_absolute_paths_committed():
    files = subprocess.run(
        ["git", "ls-files", *SCANNED],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.splitlines()
    leaks = []
    for name in files:
        path = ROOT / name
        if path.resolve() == SELF or not path.is_file():
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        for num, line in enumerate(text.splitlines(), 1):
            if LEAK_RE.search(line):
                leaks.append(f"{name}:{num}: {line.strip()}")
    assert not leaks, "absolute paths committed:\n" + "\n".join(leaks)


def test_normalizer_keeps_package_dir():
    out = replace_with_placeholders(
        'File "/home/bob/work/python-clak/clak/core/_dispatch.py", line 3, in f'
    )
    assert out == 'File "/app/python-clak/clak/core/_dispatch.py", line XXX, in f'


def test_normalizer_other_checkout_name():
    out = replace_with_placeholders("RAN: /Users/bob/src/clak-fork/tests/x.py")
    assert out == "RAN: /app/python-clak/tests/x.py"
