"""Explicit one-time provisioning. Run without arguments to inspect the manifest."""
import argparse
from pathlib import Path
import sys
import tempfile
import urllib.request

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))
from app import embeddings, reranker
from app.db import database


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--download",action="store_true")
    parser.add_argument("--reranker",action="store_true",help="Select the Phase 3B reranker manifest")
    args = parser.parse_args()
    model = reranker if args.reranker else embeddings
    print(model.REPO, model.REV)
    for name,(size,_) in model.FILES.items():
        print(f"{size:>10,} B  {name}")
    if not args.download:
        return
    directory = database().parent / "models" / model.REV
    for name,(size,_) in model.FILES.items():
        dest = directory / name
        if embeddings.valid_file(dest,name,model.FILES):
            continue
        dest.parent.mkdir(parents=True,exist_ok=True)
        url = f"https://huggingface.co/{model.REPO}/resolve/{model.REV}/{name}"
        with tempfile.NamedTemporaryFile(dir=dest.parent,delete=False) as output:
            temporary = Path(output.name)
        try:
            with urllib.request.urlopen(url, timeout=60) as response, temporary.open("wb") as output:
                while chunk := response.read(1024*1024):
                    if output.tell() + len(chunk) > size:
                        raise ValueError(f"Unexpected size for {name}")
                    output.write(chunk)
            if not embeddings.valid_file(temporary,name,model.FILES):
                raise ValueError(f"Artifact verification failed for {name}")
            temporary.replace(dest)
        finally:
            temporary.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
