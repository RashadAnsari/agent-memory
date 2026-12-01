import asyncio

from fastembed.rerank.cross_encoder import TextCrossEncoder

# A cross-encoder reads the query and a memory together and scores how well the memory
# answers it. This model keeps a wide gap between relevant and unrelated memories and
# adds about 100 MB of RAM to the server.
_MODEL_ID = "Xenova/ms-marco-MiniLM-L-6-v2"

# Memories scoring below this are not relevant to the query. Unrelated memories score
# around -10 and clearly relevant ones above 0. Lowering the cutoff returns more loosely
# related memories; raising it drops relevant ones worded differently from the query.
RELEVANCE_CUTOFF = -2.5

_model: TextCrossEncoder | None = None


def _get_model() -> TextCrossEncoder:
    global _model
    if _model is None:
        _model = TextCrossEncoder(_MODEL_ID)
    return _model


def score_sync(query: str, documents: list[str]) -> list[float]:
    if not documents:
        return []
    return [float(s) for s in _get_model().rerank(query, documents)]


async def score(query: str, documents: list[str]) -> list[float]:
    """Relevance score of each document for the query, in the order given."""
    if not documents:
        return []
    return await asyncio.to_thread(score_sync, query, documents)
