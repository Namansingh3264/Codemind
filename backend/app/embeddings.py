"""Optional offline encoder. Importing the API never imports inference libraries."""
import hashlib
import threading
from functools import lru_cache

from .db import database

REPO = "sentence-transformers/all-MiniLM-L6-v2"
REV = "1110a243fdf4706b3f48f1d95db1a4f5529b4d41"
GRAPH = "onnx/model_quint8_avx2.onnx"
MODEL = f"{REPO}@{REV}/{GRAPH}:mean:l2:256:v1"
FILES = {
    GRAPH: (23046789,"b941bf19f1f1283680f449fa6a7336bb5600bdcd5f84d10ddc5cd72218a0fd21"),
    "tokenizer.json": (466247,"cb202bfe2e3c98645018a6d12f182a434c9d3e02"),
    "tokenizer_config.json": (350,"c79f2b6a0cea6f4b564fed1938984bace9d30ff0"),
    "config.json": (612,"72b987fd805cfa2b58c4c8c952b274a11bfd5a00"),
    "1_Pooling/config.json": (190,"d1514c3162bbe87b343f565fadc62e6c06f04f03"),
    "sentence_bert_config.json": (53,"59d594003bf59880a884c574bf88ef7555bb0202"),
    "special_tokens_map.json": (112,"e7b0375001f109a6b8873d756ad4f7bbb15fbaa5"),
}
BATCH = 8
_load_lock = threading.Lock()


class Unavailable(RuntimeError):
    pass


def document(name, path, source):
    return f"{name}\n{path}\n{source.decode('utf-8')}"


def valid_file(path, name, manifest=FILES):
    size, expected = manifest[name]
    if not path.is_file() or path.stat().st_size != size:
        return False
    # Hugging Face publishes an LFS SHA-256 for the graph and Git blob IDs for JSON.
    digest = hashlib.sha256() if len(expected)==64 else hashlib.sha1(f"blob {size}\0".encode())
    with path.open("rb") as file:
        while chunk := file.read(1024*1024):
            digest.update(chunk)
    return digest.hexdigest() == expected


def index_inputs(db, version):
    rows = db.execute("""SELECT s.id,s.name,f.path,substr(f.source,s.start_byte+1,s.end_byte-s.start_byte)
                         FROM symbols s JOIN files f ON f.id=s.file_id
                         WHERE f.version_id=? AND s.embedding_hash IS NULL""",(version,))
    for sid,name,path,source in rows:
        digest = hashlib.sha256(document(name,path,source).encode()).hexdigest()
        db.execute("UPDATE symbols SET embedding_hash=? WHERE id=?",(digest,sid))


class Encoder:
    def __init__(self, directory):
        import numpy as np
        import onnxruntime as ort
        from tokenizers import Tokenizer

        ort.disable_telemetry_events()
        self.np = np
        self.tokenizer = Tokenizer.from_file(str(directory / "tokenizer.json"))
        self.tokenizer.enable_truncation(max_length=256)
        self.tokenizer.enable_padding(pad_id=self.tokenizer.token_to_id("[PAD]"),pad_token="[PAD]")
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        options.inter_op_num_threads = 1
        self.session = ort.InferenceSession(str(directory / GRAPH),options,providers=["CPUExecutionProvider"])
        self.inputs = {entry.name for entry in self.session.get_inputs()}

    def encode(self, texts):
        np = self.np
        encodings = self.tokenizer.encode_batch(texts)
        mask = np.asarray([e.attention_mask for e in encodings],dtype=np.int64)
        inputs = {"input_ids":np.asarray([e.ids for e in encodings],dtype=np.int64),
                  "attention_mask":mask}
        if "token_type_ids" in self.inputs:
            inputs["token_type_ids"] = np.asarray([e.type_ids for e in encodings],dtype=np.int64)
        hidden = self.session.run(None,inputs)[0]
        mask = mask.astype(np.float32)[:,:,None]
        pooled = (hidden * mask).sum(axis=1) / mask.sum(axis=1).clip(min=1)
        unit = pooled / np.linalg.norm(pooled,axis=1,keepdims=True).clip(min=1e-12)
        return [v.astype("<f4").tobytes() for v in unit]


@lru_cache(maxsize=1)
def _load(directory):
    if not all(valid_file(directory / name,name) for name in FILES):
        raise Unavailable("Pinned embedding files are missing or failed verification.")
    try:
        return Encoder(directory)
    except Exception as exc:
        raise Unavailable("Local embedding runtime or pinned model could not be loaded.") from exc


def local_encoder():
    directory = database().parent / "models" / REV
    if not all((directory / path).is_file() for path in (GRAPH,"tokenizer.json")):
        raise Unavailable("Local embedding model is unavailable. Exact-name and keyword search are available.")
    with _load_lock:
        return _load(directory)
