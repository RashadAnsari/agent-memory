import asyncio

from fastembed.rerank.cross_encoder import TextCrossEncoder

# A cross-encoder reads the query and a memory together and scores how well the memory
# answers it. This model keeps a wide gap between relevant and unrelated memories and
# adds about 100 MB of RAM to the server.
_MODEL_ID = "Xenova/ms-marco-MiniLM-L-6-v2"

# Unrelated memories score around -10 and clearly relevant ones above 0, but a relevant
# memory worded differently from the query often scores between -5 and -8 while still
# ranking first. So the best match is returned when it reaches TOP_CUTOFF, and further
# matches only when they reach EXTRA_CUTOFF. Lowering TOP_CUTOFF below about -5 lets
# queries with no answer return something; lowering EXTRA_CUTOFF adds loosely related
# memories behind the best one. Measured with evals/retrieval/run.py, with and without --noise.
TOP_CUTOFF = -5.0
EXTRA_CUTOFF = -1.0

# When nothing reaches TOP_CUTOFF, the best match is still returned, marked as a weak
# match, if it reaches WEAK_CUTOFF and is also the memory nearest to the query by
# embedding. Short keyword queries ("unit test command") score a relevant memory around
# -8, and unrelated queries score around -11. On the retrieval dataset and a held-out set
# of 46 real conventions, with and without 3000 noise sentences, the two models agreeing
# on a memory above -10 picked the right memory 9 times and a wrong one never; the
# reranker's best match alone was wrong 7 times out of 8 in the noisy held-out store.
WEAK_CUTOFF = -10.0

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
