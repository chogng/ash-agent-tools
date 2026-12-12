"""Exercise the matching release pair in a temporary directory on the host."""

import json
import os
import platform
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

from build import sha256

CREATE = """
import sys, platform, sqlite3, ssl, docx, pptx, openpyxl, xlsxwriter, pypdfium2
import numpy, pandas, reportlab, PIL, scipy.stats, matplotlib.pyplot as plot, duckdb
assert platform.python_version() == sys.argv[1]
d = docx.Document()
d.add_paragraph('Ash 42 中文测试')
d.save('report.docx')
w = openpyxl.Workbook()
w.active['A1'] = 'Ash 42 中文测试'
w.active.column_dimensions['A'].width = 36
w.save('report.xlsx')
p = pptx.Presentation()
p.slides.add_slide(p.slide_layouts[0]).shapes.title.text = 'Ash 42 中文测试'
p.save('report.pptx')
assert pandas.Series([20,22]).sum() == 42
plot.plot([1,2])
plot.savefig("chart.png")
duckdb.sql("select 42 as n").write_parquet("test.parquet")
assert duckdb.read_parquet("test.parquet").fetchall()[0][0] == 42
if sys.argv[2] != 'aarch64-pc-windows-msvc':
    import pyarrow
    assert pandas.read_parquet("test.parquet").n.sum() == 42
"""

READ = """
from pypdf import PdfReader
for ext in ('docx','xlsx','pptx'):
    text = PdfReader(ext+'.pdf').pages[0].extract_text()
    assert '42' in text and '中文测试' in text, text
"""


def smoke(directory):
    arch = {"arm64": "aarch64", "amd64": "x86_64"}.get(
        platform.machine().lower(), platform.machine().lower()
    )
    target = (
        arch
        + {
            "win32": "-pc-windows-msvc",
            "darwin": "-apple-darwin",
            "linux": "-unknown-linux-gnu",
        }[sys.platform]
    )
    tools = json.loads((directory / "tool-releases.json").read_text(encoding="utf-8"))[
        "targets"
    ][target]
    print(f"Checking {target}", flush=True)
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        for name, release in tools.items():
            archive = directory / f"ash-{name}-{target}.zip"
            if (
                archive.stat().st_size != release["size"]
                or sha256(archive) != release["sha256"]
            ):
                raise ValueError(archive)
            with zipfile.ZipFile(archive) as file:
                file.extractall(root / name)
        node = root / "node/bin" / ("node.exe" if os.name == "nt" else "node")
        python = (
            root / "python" / ("python.exe" if os.name == "nt" else "bin/python3.13")
        )
        python.chmod(0o755)
        node.chmod(0o755)
        env = {
            k: v
            for k, v in os.environ.items()
            if k
            in (
                "SYSTEMROOT",
                "WINDIR",
                "TEMP",
                "TMP",
                "LANG",
                "HOME",
                "USERPROFILE",
                "PATH",
            )
        }
        env.update(MPLCONFIGDIR=temp, MPLBACKEND="Agg")

        def run(label, *args):
            print(f"Starting {label}", flush=True)
            started = time.monotonic()
            subprocess.run(args, cwd=root, env=env, check=True, timeout=180)
            print(f"{label} passed in {time.monotonic() - started:.1f}s", flush=True)

        run(
            "Node version",
            node,
            "-e",
            "require('node:assert').strictEqual(process.versions.node, process.argv[1])",
            tools["node"]["version"],
        )
        run(
            "Python, office files, chart and Parquet",
            python,
            "-I",
            "-B",
            "-X",
            "utf8",
            "-c",
            CREATE,
            tools["python"]["version"],
            target,
        )
        for ext in ("docx", "xlsx", "pptx"):
            run(
                f"{ext} to PDF",
                node,
                root / "node/office.mjs",
                f"report.{ext}",
                f"{ext}.pdf",
            )
        run("PDF text", python, "-I", "-B", "-X", "utf8", "-c", READ)
        print(f"{target} office and analytics smoke test passed")


if __name__ == "__main__":
    smoke(Path(sys.argv[1]))
