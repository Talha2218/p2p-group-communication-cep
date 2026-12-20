"""Create dist/P2P_Group_Communication_CEP.zip for LMS submission.

Includes source code, docs (with the Word/PDF report if built), tests, scripts,
measured CSVs and graphs. Excludes virtual environments, caches, runtime folders
(generated test files, chunks, downloads, logs), git data and IDE settings.
Sample files can be recreated with scripts/generate_test_files.py.

    python scripts/package_submission.py
"""

import os
import zipfile

PROJECT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(PROJECT, "dist")
ZIP_NAME = "P2P_Group_Communication_CEP.zip"
EXCLUDE_DIRS = {".git", ".venv", "venv", "__pycache__", ".pytest_cache", "runtime", "dist", ".vscode", ".idea"}
EXCLUDE_SUFFIX = (".pyc", ".log", ".tmp")


def main() -> None:
    os.makedirs(OUT_DIR, exist_ok=True)
    path = os.path.join(OUT_DIR, ZIP_NAME)
    count = 0
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        for root, dirs, files in os.walk(PROJECT):
            dirs[:] = [d for d in dirs if d not in EXCLUDE_DIRS]
            for name in files:
                if name.endswith(EXCLUDE_SUFFIX):
                    continue
                full = os.path.join(root, name)
                rel = os.path.relpath(full, PROJECT)
                zf.write(full, os.path.join("p2p-group-communication", rel))
                count += 1
    print(f"wrote {path}: {count} files, {os.path.getsize(path) / 1024:.0f} KiB")


if __name__ == "__main__":
    main()
