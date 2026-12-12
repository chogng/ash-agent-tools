Node.js 24.22.3 with LibreOffice WebAssembly and Noto Sans SC, plus Python
3.13.14 with office and data analysis libraries. Each runtime has its own
ZIP per supported target. Ash pins the tag, exact length and SHA-256 of
each ZIP using tool-releases.json.

Windows ARM64 uses DuckDB for Parquet. Linux musl has Python only, with a
smaller analysis library set on ARM64. See the repository README for the
target matrix and THIRD_PARTY.md for source and license information.
