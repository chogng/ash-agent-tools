import hashlib
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import build


class BuildTests(unittest.TestCase):
    def test_catalog(self):
        catalog = json.loads(build.SOURCES.read_text(encoding="utf-8"))
        self.assertEqual(
            set(catalog),
            {
                f"{arch}-{system}"
                for arch in ("x86_64", "aarch64")
                for system in (
                    "pc-windows-msvc",
                    "apple-darwin",
                    "unknown-linux-gnu",
                    "unknown-linux-musl",
                )
            },
        )
        for target, tools in catalog.items():
            self.assertEqual(
                set(tools),
                {"python"} if target.endswith("-musl") else {"node", "python"},
            )
            if "node" in tools:
                self.assertCountEqual(
                    [a["kind"] for a in tools["node"]["archives"]],
                    ["node", "libreoffice", "font", "fontLicense", "zod"],
                )
            wheels = {
                a["url"].split("/")[-1].split("-")[0].lower()
                for a in tools["python"]["archives"]
                if a["kind"] == "wheel"
            }
            required = {
                "python_docx",
                "python_pptx",
                "openpyxl",
                "xlsxwriter",
                "pypdf",
                "pypdfium2",
                "reportlab",
                "pillow",
                "pandas",
                "numpy",
            }
            if target != "aarch64-unknown-linux-musl":
                required.update(["scipy", "matplotlib", "duckdb"])
                if target != "aarch64-pc-windows-msvc":
                    required.add("pyarrow")
            self.assertFalse(required - wheels)
            for tool in tools.values():
                for item in tool["archives"]:
                    self.assertTrue(item["url"].startswith(build.ORIGINS[item["kind"]]))
                    self.assertRegex(item["sha256"], r"^[0-9a-f]{64}$")
                    self.assertTrue(0 < item["size"] <= build.MAX_SIZE)

    def test_paths(self):
        def wheel(name):
            return build.destination({"kind": "wheel"}, name, True, "python.exe")

        for name in (
            "../other",
            "/x",
            "a//b",
            "d/./x",
            "C:/root",
            "d\\name",
            "lib.data/other/x",
        ):
            with self.assertRaises(ValueError):
                wheel(name)
        self.assertIsNone(wheel("name.data/scripts/alias"))
        self.assertEqual(
            wheel("name.data/platlib/mod.pyd"), "Lib/site-packages/mod.pyd"
        )
        self.assertEqual(wheel("name.data/data/a"), "a")
        self.assertIsNone(
            build.destination(
                {"kind": "python"}, "python/bin/pip", False, "bin/python3.13"
            )
        )

    def test_invalid_download_does_not_replace_cache(self):
        import io

        with tempfile.TemporaryDirectory() as temp:
            cache = Path(temp)
            item = {
                "kind": "node",
                "url": build.ORIGINS["node"] + "example",
                "sha256": hashlib.sha256(b"ok").hexdigest(),
                "size": 2,
            }
            dest = cache / item["sha256"]
            dest.write_bytes(b"xx")
            for payload in (b"!", b"no", b"long"):
                with (
                    patch.object(build, "urlopen", return_value=io.BytesIO(payload)),
                    self.assertRaises(ValueError),
                ):
                    build.stage(cache, item)
                self.assertEqual(dest.read_bytes(), b"xx")
            with patch.object(
                build, "urlopen", return_value=io.BytesIO(b"ok")
            ) as fetch:
                build.stage(cache, item)
                build.stage(cache, item)
                fetch.assert_called_once()
            self.assertEqual(dest.read_bytes(), b"ok")
