"""Row -> response model conversion with field selection. Never invents missing metadata."""
from datetime import datetime

from app.core.errors import InvalidRequest
from app.schemas.resources import Chunk, ChunkMetadata, Entry, EntryMetadata, Provenance
from app.schemas.search import Scores, SearchHit

ENTRY_GROUPS = ("identifiers", "metadata", "content", "provenance")
HIT_GROUPS = ENTRY_GROUPS + ("scores",)


def parse_fields(fields, allowed=ENTRY_GROUPS, default=ENTRY_GROUPS) -> set[str]:
    if fields is None:
        return set(default)
    if isinstance(fields, str):
        fields = [x.strip() for x in fields.split(",") if x.strip()]
    bad = [f for f in fields if f not in allowed]
    if bad:
        raise InvalidRequest(f"Unknown field group(s): {', '.join(bad)}. Allowed: {', '.join(allowed)}")
    return set(fields) | {"identifiers"}


def rfc3339(value: str | None) -> str | None:
    """Normalise ISO-8601 text to RFC 3339; unparseable stored text is returned unchanged (not fabricated)."""
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return value
    return dt.isoformat().replace("+00:00", "Z") if dt.tzinfo else dt.isoformat()


def provenance(r, inherited: bool = False) -> Provenance:
    keys = set(r.keys())
    cite_url = r["url"] or r["canonical_url"]
    citation = {"title": r["title"], "url": cite_url, "domain": r["domain"], "accessed_or_ingested_at": rfc3339(r["created_at"])}
    if "part" in keys:
        citation.update({"part": r["part"], "parts": r["parts"], "chunk_id": r["chunk_id"]})
    return Provenance(
        level="inherited_from_entry" if inherited else "entry",
        url=r["url"] or None, canonical_url=r["canonical_url"], domain=r["domain"], filename=r["filename"],
        import_key=r["import_key"], ingested_at=rfc3339(r["created_at"]), updated_at=rfc3339(r["updated_at"]),
        content_fingerprint=r["content_fingerprint"] if "content_fingerprint" in keys else (r["source_fingerprint"] if "source_fingerprint" in keys else None),
        fingerprint_current=r["fingerprint_current"] if "fingerprint_current" in keys else None,
        citation=citation,
    )


def entry(r, groups: set[str]) -> Entry:
    return Entry(
        entry_id=r["id"], instance_id=r["instance_id"], title=r["title"], type=r["type"], kind=r["kind"], data_class=r["data_class"],
        metadata=EntryMetadata(category=r["category"] or None, tags=list(r["tags"] or []), priority=r["priority"], is_active=r["is_active"],
                               parts=r["parts"], content_chars=r["content_chars"]) if "metadata" in groups else None,
        content=r["content"] if "content" in groups and "content" in set(r.keys()) else None,
        provenance=provenance(r) if "provenance" in groups else None,
        fields_included=sorted(groups),
    )


def _parse_vec(text: str | None):
    return [float(x) for x in text.strip("[]").split(",")] if text else None


def chunk(r, groups: set[str], embedding: bool = False) -> Chunk:
    keys = set(r.keys())
    return Chunk(
        chunk_id=r["chunk_id"], entry_id=r["source_id"], instance_id=r["instance_id"], part=r["part"], parts=r["parts"], title=r["title"],
        type=r["type"], kind=r["kind"], data_class=r["data_class"],
        metadata=ChunkMetadata(content_chars=r["content_chars"], embed_model=r["embed_model"], has_embedding=r["has_embedding"],
                               source_fingerprint=r["source_fingerprint"], category=r["category"] or None, tags=list(r["tags"] or []),
                               priority=r["priority"], is_active=r["is_active"]) if "metadata" in groups else None,
        content=r["content"] if "content" in groups and "content" in keys else None,
        provenance=provenance(r, inherited=True) if "provenance" in groups else None,
        embedding=_parse_vec(r["embedding"]) if embedding and "embedding" in keys else None,
        fields_included=sorted(groups) + (["embedding"] if embedding else []),
    )


def hit(r: dict, rank: int, method: str, groups: set[str], level: str = "chunk") -> SearchHit:
    is_chunk = level == "chunk"
    scores = Scores(hybrid=r.get("hybrid"), rrf=r.get("rrf"), bm25=r.get("bm25_score"), bm25_rank=r.get("bm25_rank"),
                    similarity=r.get("similarity"), distance=r.get("distance"), vector_rank=r.get("vector_rank"))
    meta = "metadata" in groups
    prov = None
    if "provenance" in groups:
        prov = provenance(_RowView(r), inherited=is_chunk)
    return SearchHit(
        rank=rank, search_method=method, level=level,
        chunk_id=r.get("chunk_id") if is_chunk else None, entry_id=r["source_id"] if is_chunk else r["id"], instance_id=r["instance_id"],
        part=r.get("part") if is_chunk else None, parts=r.get("parts"), title=r["title"], type=r["type"], kind=r["kind"], data_class=r["data_class"],
        category=(r.get("category") or None) if meta else None, tags=list(r.get("tags") or []) if meta else None,
        priority=r.get("priority") if meta else None, is_active=r.get("is_active") if meta else None,
        content=r.get("content") if "content" in groups else None, snippet=r.get("snippet"),
        scores=scores if "scores" in groups else None, provenance=prov,
        embedding_model=r.get("embed_model") if is_chunk else None,
    )


class _RowView(dict):
    """Adapter so plain dicts expose .keys() / [] like asyncpg Records for provenance()."""

    def __init__(self, d: dict):
        super().__init__(d)
        self.setdefault("content_fingerprint", d.get("source_fingerprint"))
