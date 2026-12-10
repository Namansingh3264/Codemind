"""Optional local cross-encoder over the first ten fused symbol definitions."""
import logging
import math
import threading
from functools import lru_cache

from . import embeddings
from .db import database

REPO = "cross-encoder/ms-marco-TinyBERT-L2-v2"
REV = "81d1926f67cb8eee2c2be17ca9f793c7c3bd20cc"
GRAPH = "onnx/model_quint8_avx2.onnx"
FILES = {
    GRAPH: (4518068, "a1ebdfe09dc81382cfabe64ddce946c1e75c9afaef0ec4e8d4f6d8274b23b48c"),
    "tokenizer.json": (711396, "688882a79f44442ddc1f60d70334a7ff5df0fb47"),
    "config.json": (787, "b4a8b8549bd075571ebedf155efcb571b7bf1463"),
    "tokenizer_config.json": (1330, "a2435fedfac32b9ad70f052d4f84007730cd3109"),
    "special_tokens_map.json": (132, "7520992f25914d962f0e2fd0e0566fc33d19ec59"),
}
LIMIT = 10
_lock = threading.Lock()


def documents(db, version, hits):
    passages = []
    for hit in hits[:LIMIT]:
        row = db.execute("""SELECT s.name,f.path,substr(f.source,s.start_byte+1,s.end_byte-s.start_byte)
                            FROM symbols s JOIN files f ON f.id=s.file_id
                            WHERE s.id=? AND f.version_id=?""",(hit["symbol_id"],version)).fetchone()
        passages.append(embeddings.document(*row))
    return passages


class CrossEncoder:
    def __init__(self,directory):
        import numpy as np
        import onnxruntime as ort
        from tokenizers import Tokenizer

        self.np = np
        ort.disable_telemetry_events()
        self.tokenizer = Tokenizer.from_file(str(directory / "tokenizer.json"))
        self.tokenizer.enable_truncation(max_length=512)
        self.tokenizer.enable_padding(pad_id=self.tokenizer.token_to_id("[PAD]"),pad_token="[PAD]")
        options = ort.SessionOptions()
        options.intra_op_num_threads = 2
        options.inter_op_num_threads = 1
        self.session = ort.InferenceSession(str(directory / GRAPH),options,providers=["CPUExecutionProvider"])
        self.inputs = {i.name for i in self.session.get_inputs()}

    def score(self, query, passages):
        encodings = self.tokenizer.encode_batch([(query,p) for p in passages])
        fields = {"input_ids":"ids","attention_mask":"attention_mask","token_type_ids":"type_ids"}
        inputs = {key:self.np.asarray([getattr(e,fields[key]) for e in encodings],dtype=self.np.int64)
                  for key in self.inputs}
        logits = self.session.run(None,inputs)[0]
        if logits.shape not in ((len(passages),1),(len(passages),)):
            raise ValueError("Expected one relevance logit per query/passage pair")
        return logits.reshape(-1).tolist()


@lru_cache(maxsize=1)
def _load(directory):
    if not all(embeddings.valid_file(directory / name,name,FILES) for name in FILES):
        raise embeddings.Unavailable("Pinned reranker files unavailable")
    return CrossEncoder(directory)


def apply(query, hits, passages):
    if not hits:
        return hits, "empty"
    try:
        with _lock:
            scores = _load(database().parent / "models" / REV).score(query,passages)
        if len(scores) != min(LIMIT,len(hits)) or not all(math.isfinite(x) for x in scores):
            raise ValueError("Invalid relevance scores")
    except embeddings.Unavailable:
        return hits, "unavailable"
    except Exception as exc:
        logging.warning("reranker_failure type=%s",type(exc).__name__)
        return hits, "failed"

    head = [dict(h,hybrid_rank=h["rank"],rerank_score=s) for h,s in zip(hits,scores)]
    head.sort(key=lambda h: (-h["rerank_score"],h["hybrid_rank"]))
    for rank, hit in enumerate(head,1):
        hit["rank"] = rank
    return head + [dict(h,hybrid_rank=h["rank"]) for h in hits[len(head):]], "applied"
