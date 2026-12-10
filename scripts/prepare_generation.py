"""Explicit provisioning only. Running without --download prints the complete manifest."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import zipfile

ROOT = Path(__file__).resolve().parents[1] / ".local"
VERSION = "v0.40.21"
ZIP = "ollama-windows-amd64.zip"
RUNTIME = "fa72024c5efea1161a595d09838e045f2a100feb8ab0c01f4d5b3c9d92c64130"
REGISTRY = "https://registry.ollama.ai/v2/library/qwen2.5-coder"
MANIFEST = "4ff64a7f502a08b7616edb8ca0a79eb1853fc363d842b7df4b46915d11a3fb09"


def fetch(path, url, expected, size):
    def matches(p):
        if not p.is_file() or p.stat().st_size != size:
            return False
        with p.open("rb") as file:
            return hashlib.file_digest(file, "sha256").hexdigest() == expected
    if matches(path):
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    partial = path.with_suffix(".partial")
    if partial.exists() and partial.stat().st_size >= size and not matches(partial):
        partial.unlink()
    if not matches(partial):
        subprocess.run(["curl.exe","--fail","--location","--retry","3","--continue-at","-",
                        "--output",str(partial),url],check=True)
    if not matches(partial):
        raise SystemExit("Size or SHA-256 mismatch for " + path.name)
    partial.replace(path)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--download", action="store_true")
    args = parser.parse_args()
    print("Ollama", VERSION, ZIP, "1,742,541,101 bytes")
    print("qwen2.5-coder:0.5b", MANIFEST, "397,821,516 bytes + 857-byte manifest")
    print("Total 2,140,363,474 bytes before HTTP overhead.")
    if not args.download:
        return
    archive = ROOT / "downloads" / ZIP
    fetch(archive, f"https://github.com/ollama/ollama/releases/download/{VERSION}/{ZIP}",RUNTIME,1742541101)
    with zipfile.ZipFile(archive) as package:
        package.extractall(ROOT / "ollama")
    models = ROOT / "ollama-models"
    manifest = ROOT / "downloads" / "qwen-manifest.json"
    fetch(manifest, REGISTRY+"/manifests/0.5b",MANIFEST,857)
    doc = json.loads(manifest.read_bytes())
    for layer in [doc["config"], *doc["layers"]]:
        digest = layer["digest"].removeprefix("sha256:")
        fetch(models/"blobs"/("sha256-"+digest), REGISTRY+"/blobs/"+layer["digest"], digest, layer["size"])
    dest = models/"manifests"/"registry.ollama.ai"/"library"/"qwen2.5-coder"/"0.5b"
    dest.parent.mkdir(parents=True,exist_ok=True)
    tmp = dest.with_suffix(".partial")
    tmp.write_bytes(manifest.read_bytes())
    tmp.replace(dest)


if __name__ == "__main__":
    main()

