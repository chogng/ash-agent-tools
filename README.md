# Ash agent tools

This repository builds the [release assets](https://github.com/chogng/ash-agent-tools/releases)
used by Ash desktop packaging and explicit online repair. Git stores build
recipes, pinned sources and tests. Only Releases host binary archives.
Neither client needs a package manager or a GitHub token.

| Target | Node.js and Office PDF conversion | Python and analytics |
| --- | --- | --- |
| macOS arm64 and x64 | Yes | Full |
| Windows x64 | Yes | Full |
| Windows ARM64 | Yes | DuckDB for Parquet, no PyArrow |
| Linux glibc arm64 and x64 | Yes | Full |
| Linux musl x64 | No | Full |
| Linux musl arm64 | No | No SciPy, Matplotlib, DuckDB or PyArrow |

Python includes python-docx, python-pptx, openpyxl, XlsxWriter, pypdf,
pypdfium2, ReportLab, Pillow, pandas and NumPy. The full set adds SciPy,
Matplotlib, DuckDB and PyArrow. Node includes the LibreOffice WebAssembly
converter, Zod and Noto Sans SC. The converter takes an Office input file up
to 64 MiB and a new PDF output path. The worker limits output to 256 MiB.
If the first worker times out after 30 seconds, one fresh worker gets 100
seconds to finish. Only a successful conversion creates the destination. See [third-party sources](THIRD_PARTY.md).

## Build and test

Use Python 3.11 or newer with the standard library. Run these commands from
the repository root with an unused output version.

```sh
python3 -m unittest -v
node --test test_office.mjs
python3 build.py v0.1.0
(cd dist/v0.1.0 && shasum -a 256 -c SHA256SUMS)
python3 smoke.py dist/v0.1.0
```

The builder verifies the byte length and SHA-256 of every input, including
cached files. It writes fixed-timestamp ZIPs under dist. Existing release
directories are never overwritten. The smoke test runs the local pair on
macOS, Windows or glibc Linux. It creates Chinese Word, Excel and PowerPoint
files, checks text after PDF conversion, plots a chart and tests Parquet.

## Publish and consume

1. Review [sources.lock.json](sources.lock.json), [office.mjs](office.mjs),
   [third-party notices](THIRD_PARTY.md) and [release notes](RELEASE.md).
   Run `python3 update_wheels.py` with uv to refresh only Python wheels.
   Review each platform's package changes and licenses before tagging.
2. Push a new vMAJOR.MINOR.PATCH tag on the reviewed main commit. The workflow
   builds the bundles and creates a draft. Parallel jobs download the matching
   pairs from that draft and test them on Linux, macOS and Windows. Review
   the checks and digests, then publish the draft. Never overwrite public assets.
3. From Ash, run `scripts/.venv/bin/python -m build.lib.agent_tools TAG`
   with the new tag. The command verifies the manifest and each asset against
   GitHub's metadata before replacing `crates/package-store/src/tool-releases.json`. The asset name is
   `ash-<runtime>-<target>.zip`. Ash resolves this name under the pinned tag.
   Always import the published manifest because compression libraries can vary.
4. Test desktop assembly and repair before releasing Ash. Keep old tags available
   for older clients. Roll back by restoring a reviewed manifest in Ash.
