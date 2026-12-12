"""Assemble the public Ash tool bundles from reviewed, content-addressed inputs."""

import argparse
import hashlib
import json
import os
import re
import stat
import tarfile
import tempfile
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPException
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parent
SOURCES = ROOT / "sources.lock.json"
DIST = ROOT / "dist"
MAX_SIZE = 256 * 1024**2
MAX_EXPANDED = 2 * 1024**3
ORIGINS = {
    "node": "https://nodejs.org/dist/",
    "python": "https://github.com/astral-sh/python-build-standalone/releases/download/",
    "wheel": "https://files.pythonhosted.org/packages/",
    "libreoffice": "https://registry.npmjs.org/@matbee/libreoffice-converter/",
    "zod": "https://registry.npmjs.org/zod/",
    "font": "https://raw.githubusercontent.com/notofonts/noto-cjk/",
    "fontLicense": "https://raw.githubusercontent.com/notofonts/noto-cjk/",
}


def sha256(path):
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def stage(cache, item):
    digest, size, url = item["sha256"], item["size"], item["url"]
    if (
        not re.fullmatch("[0-9a-f]{64}", digest)
        or not 0 < size <= MAX_SIZE
        or not url.startswith(ORIGINS[item["kind"]])
    ):
        raise ValueError(f"Invalid locked input {url}")
    dest = cache / digest
    if dest.is_file() and dest.stat().st_size == size and sha256(dest) == digest:
        return
    for attempt in range(3):
        with tempfile.TemporaryDirectory(dir=cache) as tmp:
            path = Path(tmp) / "download"
            try:
                with urlopen(url, timeout=300) as response, path.open("wb") as output:
                    while block := response.read(1024 * 1024):
                        if output.tell() + len(block) > size:
                            raise ValueError(f"Oversized input {url}")
                        output.write(block)
                if path.stat().st_size != size or sha256(path) != digest:
                    raise ValueError(f"Verification failed for {url}")
                path.replace(dest)
                return
            except (OSError, HTTPException):
                if attempt == 2:
                    raise
                time.sleep(2**attempt)


def validate_path(name):
    if any(part in ("", ".", "..") for part in name.split("/")) or any(
        c in name for c in ("\\", ":", "\0")
    ):
        raise ValueError(f"Unsafe archive member {name!r}")


def destination(item, name, windows, entry):
    validate_path(name)
    parts = name.split("/")
    kind = item["kind"]
    if kind == "wheel":
        site = "Lib/site-packages" if windows else "lib/python3.13/site-packages"
        if parts[0].endswith(".data"):
            _, group, name = name.split("/", 2)
            if group in ("scripts", "headers"):
                return None
            if group == "data":
                return name
            if group not in ("purelib", "platlib"):
                raise ValueError(f"Unknown wheel scheme {group}")
        return f"{site}/{name}"

    prefix, name = name.split("/", 1)
    if kind == "node":
        filename = item["url"].rsplit("/", 1)[1]
        if prefix != filename.removesuffix(".tar.gz").removesuffix(".zip"):
            raise ValueError("Unexpected Node archive prefix")
        if name == ("node.exe" if windows else "bin/node"):
            return entry
        return name if name == "LICENSE" else None
    if kind == "python" and prefix == "python":
        if parts[1] in ("bin", "Scripts") and name != entry:
            return None
        if "site-packages" in parts or "ensurepip" in parts:
            return None
        return name
    if prefix != "package":
        raise ValueError("Unexpected npm archive prefix")
    module = {"libreoffice": "@matbee/libreoffice-converter", "zod": "zod"}[kind]
    return f"node_modules/{module}/{name}"


def members(path, item):
    kind = item["kind"]
    if kind == "wheel" or item["url"].endswith(".zip"):
        with zipfile.ZipFile(path) as archive:
            for entry in archive.infolist():
                if entry.is_dir():
                    continue
                if stat.S_ISLNK(entry.external_attr >> 16):
                    raise ValueError("Unexpected symlink")
                with archive.open(entry) as source:
                    yield entry.filename, entry.file_size, source
    else:
        with tarfile.open(path, mode="r|gz") as archive:
            for entry in archive:
                if entry.isfile():
                    with archive.extractfile(entry) as source:
                        yield entry.name, entry.size, source


def assemble(cache, target, runtime, release, out):
    windows = "-windows-" in target
    entry = {
        "node": "bin/node.exe" if windows else "bin/node",
        "python": "python.exe" if windows else "bin/python3.13",
    }[runtime]
    output = out / f"ash-{runtime}-{target}.zip"
    expanded = 0
    names = set()
    with zipfile.ZipFile(output, "w") as archive:

        def add(name, data):
            nonlocal expanded
            validate_path(name)
            key = name.casefold() if windows else name
            if key in names:
                raise ValueError(f"Duplicate member {name}")
            names.add(key)
            expanded += len(data)
            if expanded > MAX_EXPANDED:
                raise ValueError("Bundle too large")
            info = zipfile.ZipInfo(name, (1980, 1, 1, 0, 0, 0))
            info.create_system = 3
            info.external_attr = (0o100755 if name == entry else 0o100644) << 16
            archive.writestr(
                info, data, compress_type=zipfile.ZIP_DEFLATED, compresslevel=6
            )

        add("sources.json", (json.dumps(release, indent=2) + "\n").encode())
        add("THIRD_PARTY.md", (ROOT / "THIRD_PARTY.md").read_bytes())
        if runtime == "node":
            for name in ("office.mjs", "office-worker.mjs", "licenses/MPL-2.0.txt"):
                add(name, (ROOT / name).read_bytes())
        for item in release["archives"]:
            path = cache / item["sha256"]
            font = {
                "font": "NotoSansSC-Regular.otf",
                "fontLicense": "NotoSansSC-LICENSE.txt",
            }.get(item["kind"])
            if font:
                add(font, path.read_bytes())
                continue
            for name, size, source in members(path, item):
                dest = destination(item, name, windows, entry)
                if dest is None:
                    continue
                if not 0 <= size <= MAX_EXPANDED - expanded:
                    raise ValueError(f"Invalid size for {name}")
                data = source.read(size + 1)
                if len(data) != size:
                    raise ValueError(f"Truncated member {name}")
                add(dest, data)
    if entry not in names or output.stat().st_size > MAX_SIZE:
        raise ValueError(f"Invalid output {output}")
    print(f"Built {output.name}", flush=True)
    return {
        "version": release["version"],
        "size": output.stat().st_size,
        "sha256": sha256(output),
    }


def build(tag, cache, jobs):
    if not re.fullmatch(r"v[0-9]+\.[0-9]+\.[0-9]+", tag):
        raise ValueError("Expected vMAJOR.MINOR.PATCH")
    catalog = json.loads(SOURCES.read_text(encoding="utf-8"))
    inputs = {
        a["sha256"]: a
        for tools in catalog.values()
        for r in tools.values()
        for a in r["archives"]
    }
    cache.mkdir(parents=True, exist_ok=True)
    DIST.mkdir(exist_ok=True)
    with (
        tempfile.TemporaryDirectory(dir=DIST) as temp,
        ThreadPoolExecutor(jobs) as pool,
    ):
        out = Path(temp)
        list(pool.map(lambda item: stage(cache, item), inputs.values()))
        tasks = {
            (target, name): pool.submit(assemble, cache, target, name, release, out)
            for target, tools in catalog.items()
            for name, release in tools.items()
        }
        targets = {
            target: {name: tasks[target, name].result() for name in tools}
            for target, tools in catalog.items()
        }
        manifest = out / "tool-releases.json"
        manifest.write_text(
            json.dumps({"tag": tag, "targets": targets}, indent=2) + "\n",
            encoding="utf-8",
            newline="\n",
        )
        files = {
            f"ash-{name}-{target}.zip": r["sha256"]
            for target, tools in targets.items()
            for name, r in tools.items()
        }
        files[manifest.name] = sha256(manifest)
        (out / "SHA256SUMS").write_text(
            "".join(f"{digest}  {name}\n" for name, digest in sorted(files.items())),
            encoding="ascii",
            newline="\n",
        )
        os.rename(out, DIST / tag)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("tag")
    parser.add_argument("--cache", type=Path, default=ROOT / ".build/inputs")
    parser.add_argument("--jobs", type=int, default=4)
    args = parser.parse_args()
    build(args.tag, args.cache, args.jobs)
