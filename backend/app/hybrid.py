"""Reciprocal rank fusion of two version-scoped lists of indexed symbols."""
RRF_K = 60


def fuse(lexical, semantic):
    merged = {}
    for branch, candidates in (("lexical_rank", lexical), ("semantic_rank", semantic)):
        for hit in candidates:
            sid = hit["symbol_id"]
            if sid not in merged:
                # Prefer the actual lexical match excerpt when both branches found the symbol.
                merged[sid] = {**hit, "lexical_rank":None, "semantic_rank":None, "rrf":0.0}
            result = merged[sid]
            if result[branch] is None:
                result[branch] = hit["rank"]
                result["rrf"] += 1 / (RRF_K + hit["rank"])

    ordered = sorted(merged.values(), key=lambda h: (
        -h["rrf"], h["path"], h.get("symbol_start_line", h["start_line"]), h["symbol_id"]))
    for rank, hit in enumerate(ordered, 1):
        hit["rank"] = rank
    return ordered
