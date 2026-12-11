"""Download the open datasets as zip archives from GitHub (no git needed), into datasets/raw/<name>/.
    python scripts/fetch_datasets.py [--no-rewe]
"""
import io
import shutil
import sys
import urllib.request
import zipfile
from pathlib import Path

RAW = Path(__file__).resolve().parents[1] / "datasets" / "raw"
REPOS = {"german-supermarket-prices": "loukesio/german-supermarket-prices", "rewe-price-data": "L480/rewe-price-data"}


def fetch(name: str, repo: str) -> None:
    dest = RAW / name
    if dest.is_dir():
        print(f"{name}: already there"); return
    with urllib.request.urlopen(f"https://github.com/{repo}/archive/HEAD.zip", timeout=120) as r:   # redirects to codeload.github.com
        data = r.read()
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        top = z.namelist()[0].split("/")[0]
        z.extractall(RAW)
    shutil.move(str(RAW / top), str(dest))
    print(f"{name}: downloaded ({len(data) // 1024} KB)")


if __name__ == "__main__":
    RAW.mkdir(parents=True, exist_ok=True)
    for n, repo in REPOS.items():
        if n == "rewe-price-data" and "--no-rewe" in sys.argv:
            continue
        fetch(n, repo)
