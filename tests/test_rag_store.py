"""pgvector store (L1): hand-made vectors, nearest neighbour with exact and HNSW search."""

from __future__ import annotations

from app.rag import store
from app.rag.corpus import Chunk

DIM = 768


def unit(*pairs: tuple[int, float]) -> list[float]:
    v = [0.0] * DIM
    for i, x in pairs:
        v[i] = x
    n = sum(x * x for x in v) ** 0.5
    return [x / n for x in v]


def chunk(cid: str) -> Chunk:
    return Chunk(
        id=cid,
        component="test",
        kind="fault",
        title=f"title {cid}",
        source_url="https://example.org",
        body="body " * 90,
    )


def test_nearest_neighbour_exact_and_hnsw(db_session):
    vecs = {"a": unit((0, 1.0)), "b": unit((1, 1.0)), "c": unit((2, 1.0))}
    store.upsert_chunks(db_session, [chunk(k) for k in vecs], list(vecs.values()), "hand")
    q = unit((1, 1.0), (0, 0.2))  # closest to b, then a
    exact = store.search(db_session, q, k=3, use_index=False)
    assert [i for i, _ in exact] == ["b", "a", "c"]
    assert exact[0][1] < exact[1][1] < exact[2][1]  # cosine distance grows
    hnsw = store.search(db_session, q, k=3, use_index=True)
    assert [i for i, _ in hnsw][0] == "b"


def test_upsert_replaces_and_delete_missing(db_session):
    store.upsert_chunks(db_session, [chunk("a")], [unit((0, 1.0))], "hand")
    store.upsert_chunks(db_session, [chunk("a")], [unit((3, 1.0))], "hand")
    assert store.search(db_session, unit((3, 1.0)), k=1)[0][0] == "a"
    store.upsert_chunks(db_session, [chunk("z")], [unit((4, 1.0))], "hand")
    assert store.delete_missing(db_session, {"a"}) == 1
    assert set(store.stored_hashes(db_session)) == {"a"}


def test_search_endpoint_auth_and_hits(api):
    _, key = api.make_key()
    with api.sessions() as db:
        store.upsert_chunks(db, [chunk("a"), chunk("b")], [unit((0, 1.0)), unit((1, 1.0))], "hand")
        db.commit()
    api.app.state.query_embedder = lambda q: unit((1, 1.0))
    r = api.client.get("/v1/runbooks/search", params={"q": "anything", "k": 2})
    assert r.status_code == 401
    r = api.client.get(
        "/v1/runbooks/search", params={"q": "anything", "k": 2}, headers={"X-API-Key": key}
    )
    assert r.status_code == 200
    hits = r.json()["hits"]
    assert [h["id"] for h in hits] == ["b", "a"] and hits[0]["similarity"] > 0.99
    assert set(hits[0]) == {"id", "title", "component", "source_url", "distance", "similarity"}


def test_search_endpoint_embedding_down(api):
    from app.rag.embed import EmbeddingError

    _, key = api.make_key()

    def down(q):
        raise EmbeddingError("down")

    api.app.state.query_embedder = down
    r = api.client.get("/v1/runbooks/search", params={"q": "x"}, headers={"X-API-Key": key})
    assert r.status_code == 503 and r.json()["error"]["code"] == "embeddings_unavailable"
