"""Refresh the Python wheel pins in the product catalog. Never run at install time."""

import json
import subprocess
import tempfile
import tomllib
from pathlib import Path

CATALOG = Path(__file__).with_name("sources.lock.json")


def resolve(target: str, version: str, root: Path) -> list[dict]:
    packages = [
        "python-docx",
        "python-pptx",
        "openpyxl",
        "xlsxwriter",
        "pypdf",
        "pypdfium2",
        "reportlab",
        "pillow",
        "pandas",
        "numpy",
    ]
    # No compatible binary wheels are published for these combinations.
    if target != "aarch64-unknown-linux-musl":
        packages += ["scipy", "matplotlib", "duckdb"]
        if target != "aarch64-pc-windows-msvc":
            packages.append("pyarrow")
    requirements = root / "office.in"
    requirements.write_text("\n".join(packages) + "\n", encoding="ascii")
    lock = root / f"pylock.{target}.toml"
    subprocess.run(
        [
            "uv",
            "--no-config",
            "pip",
            "compile",
            "--no-build",
            "--python-version",
            version,
            "--python-platform",
            target,
            "--format",
            "pylock.toml",
            "--output-file",
            str(lock),
            str(requirements),
        ],
        stdout=subprocess.DEVNULL,
        check=True,
    )
    wheels = []
    for package in tomllib.loads(lock.read_text(encoding="utf-8"))["packages"]:
        # uv has filtered the wheel list for the requested platform and ABI.
        wheel = package["wheels"][0]
        if not wheel["url"].startswith("https://files.pythonhosted.org/packages/"):
            raise ValueError(f"Expected a public PyPI wheel for {package['name']}")
        wheels.append(
            {
                "kind": "wheel",
                "url": wheel["url"],
                "size": wheel["size"],
                "sha256": wheel["hashes"]["sha256"],
            }
        )
    return wheels


if __name__ == "__main__":
    catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
    with tempfile.TemporaryDirectory() as tmp:
        for target, tools in catalog.items():
            release = tools["python"]
            (interpreter,) = [a for a in release["archives"] if a["kind"] == "python"]
            version = release["version"].rsplit(".", 1)[0]
            release["archives"] = [interpreter, *resolve(target, version, Path(tmp))]
    CATALOG.write_text(json.dumps(catalog, indent=2) + "\n", encoding="utf-8")
