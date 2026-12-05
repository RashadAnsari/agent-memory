"""Search tests: these use the real fastembed models (BAAI/bge-small-en-v1.5 and
Xenova/ms-marco-MiniLM-L-6-v2), downloaded on first run (~210 MB) and cached locally thereafter."""

import subprocess

from agent_memory.embedding import EMBEDDING_DIM, embed
from agent_memory.memory_service import ProjectMemoryService, UserMemoryService


async def test_embed_returns_correct_dim():
    vecs = await embed(["hello world"])
    assert len(vecs) == 1
    assert len(vecs[0]) == EMBEDDING_DIM


async def test_embed_same_text_is_deterministic():
    a = await embed(["hello world"])
    b = await embed(["hello world"])
    assert a[0] == b[0]


def test_embedding_dim_is_384():
    assert EMBEDDING_DIM == 384


async def test_embed_returns_empty_for_empty_input():
    vecs = await embed([])
    assert vecs == []


async def test_embed_handles_batch():
    vecs = await embed(["first sentence about databases", "second sentence about styling"])
    assert len(vecs) == 2
    assert len(vecs[0]) == EMBEDDING_DIM
    assert len(vecs[1]) == EMBEDDING_DIM


async def test_vector_search_stores_embedding(service: ProjectMemoryService, tmp_dir):
    await service.remember(
        project_root=str(tmp_dir),
        content="Project memory uses SQLite as its storage backend for durable and portable local persistence across sessions.",
    )
    results = await service.search(project_root=str(tmp_dir), query="SQLite storage database persistence")
    assert len(results) == 1


async def test_vector_search_returns_matching_memory(service: ProjectMemoryService, tmp_dir):
    db_mem = await service.remember(
        project_root=str(tmp_dir),
        content="The project uses a PostgreSQL relational database with connection pooling and prepared statement caching.",
    )
    await service.remember(
        project_root=str(tmp_dir),
        content="All CSS class names follow BEM notation: block__element--modifier for consistent styling across components.",
    )
    results = await service.search(project_root=str(tmp_dir), query="database connection pool", k=5)
    assert len(results) > 0
    assert results[0].id == db_mem.id, "Database memory should rank above CSS memory for a database query"


async def test_vector_search_returns_content_match(service: ProjectMemoryService, tmp_dir):
    await service.remember(
        project_root=str(tmp_dir),
        content="When deploying to production, always run database migration scripts before restarting application servers.",
    )
    results = await service.search(project_root=str(tmp_dir), query="migration deployment ordering")
    assert len(results) == 1
    assert "migration" in results[0].content


async def test_archived_memories_excluded_from_vector_search(service: ProjectMemoryService, tmp_dir):
    memory = await service.remember(
        project_root=str(tmp_dir),
        content="Old convention: always use tabs for indentation in TypeScript files before the project standardized on spaces.",
    )
    service.forget(str(tmp_dir), memory.id)

    results = await service.search(project_root=str(tmp_dir), query="indentation TypeScript tabs")
    assert len(results) == 0

    with_archived = await service.search(project_root=str(tmp_dir), query="tabs for indentation", include_archived=True)
    assert len(with_archived) > 0


async def test_vector_search_ranks_semantic_match_first(service: ProjectMemoryService, tmp_dir):
    mem1 = await service.remember(
        project_root=str(tmp_dir),
        content="Alpha architecture memory about relational databases and SQL query optimization techniques.",
    )
    await service.remember(
        project_root=str(tmp_dir),
        content="Beta convention memory about CSS styling patterns and BEM methodology naming conventions.",
    )
    results = await service.search(project_root=str(tmp_dir), query="relational database SQL query optimization", k=5)
    assert len(results) > 0
    assert results[0].id == mem1.id


async def test_search_matches_different_wording(service: ProjectMemoryService, tmp_dir):
    auth_mem = await service.remember(
        project_root=str(tmp_dir),
        content="Authentication fails with JWT tokens expiring too early because the server clock and client clock are not synchronized across timezone boundaries.",
    )
    await service.remember(
        project_root=str(tmp_dir),
        content="All React components use functional style with hooks exclusively, class components are prohibited.",
    )
    results = await service.search(project_root=str(tmp_dir), query="why do JWT logins fail early", k=5)
    assert [r.id for r in results] == [auth_mem.id]


async def test_vector_search_returns_empty_for_unknown_project(service: ProjectMemoryService, tmp_dir):
    results = await service.search(project_root=str(tmp_dir), query="anything at all")
    assert results == []


async def test_vector_search_respects_k_limit(service: ProjectMemoryService, tmp_dir):
    contents = [
        "Postgres uses PgBouncer in transaction mode so prepared statements must be disabled in the ORM configuration.",
        "Postgres backups run nightly with pg_dump and are restored weekly into a staging database to verify them.",
        "Postgres schema migrations are written with golang-migrate and must be reversible with a down migration.",
        "Postgres slow queries above 200 ms are logged and reviewed in the weekly performance meeting.",
        "Postgres read replicas serve reporting queries; writes always go to the primary database.",
    ]
    for content in contents:
        await service.remember(project_root=str(tmp_dir), content=content)
    results = await service.search(project_root=str(tmp_dir), query="Postgres database", k=2)
    assert len(results) == 2


def _init_project_dir(tmp_dir, name: str):
    project_dir = tmp_dir / name
    project_dir.mkdir()
    subprocess.run(["git", "init"], cwd=str(project_dir), capture_output=True, check=False)
    return project_dir


async def test_all_projects_search_spans_projects(service: ProjectMemoryService, tmp_dir):
    project_a = _init_project_dir(tmp_dir, "project-a")
    project_b = _init_project_dir(tmp_dir, "project-b")
    mem_a = await service.remember(
        project_root=str(project_a),
        content="Deployment pipeline uses blue-green releases with health checks gating the traffic switch between environments.",
    )
    mem_b = await service.remember(
        project_root=str(project_b),
        content="Release process performs canary deployments routing five percent of traffic before full rollout completes.",
    )

    scoped = await service.search(project_root=str(project_a), query="deployment release rollout traffic", k=5)
    assert {r.id for r in scoped} == {mem_a.id}

    spanning = await service.search(
        project_root=str(project_a), query="deployment release rollout traffic", k=5, all_projects=True
    )
    assert {r.id for r in spanning} == {mem_a.id, mem_b.id}


async def test_all_projects_search_includes_provenance(service: ProjectMemoryService, tmp_dir):
    project_a = _init_project_dir(tmp_dir, "project-a")
    await service.remember(
        project_root=str(project_a),
        content="GraphQL resolvers batch database lookups through dataloader instances scoped per request to avoid N+1 queries.",
    )

    results = await service.search(
        project_root=str(project_a), query="GraphQL dataloader N+1 batching", k=5, all_projects=True
    )
    assert len(results) == 1
    assert results[0].project_name == "project-a"
    assert results[0].project_root == str(project_a)

    scoped = await service.search(project_root=str(project_a), query="GraphQL dataloader N+1 batching", k=5)
    assert scoped[0].project_name is None
    assert scoped[0].project_root is None


async def test_all_projects_search_works_for_unregistered_project(service: ProjectMemoryService, tmp_dir):
    project_a = _init_project_dir(tmp_dir, "project-a")
    unregistered = _init_project_dir(tmp_dir, "never-stored-anything")
    mem_a = await service.remember(
        project_root=str(project_a),
        content="Feature flags are evaluated server-side through LaunchDarkly with a local fallback file for offline development.",
    )

    scoped = await service.search(project_root=str(unregistered), query="feature flags LaunchDarkly fallback")
    assert scoped == []

    spanning = await service.search(
        project_root=str(unregistered), query="feature flags LaunchDarkly fallback", all_projects=True
    )
    assert {r.id for r in spanning} == {mem_a.id}


async def test_all_projects_search_excludes_archived(service: ProjectMemoryService, tmp_dir):
    project_a = _init_project_dir(tmp_dir, "project-a")
    memory = await service.remember(
        project_root=str(project_a),
        content="Legacy build system used Grunt task runners before the project migrated to Vite for asset bundling.",
    )
    service.forget(str(project_a), memory.id)

    results = await service.search(project_root=str(project_a), query="Grunt build Vite bundling", all_projects=True)
    assert results == []

    with_archived = await service.search(
        project_root=str(project_a), query="Grunt build Vite bundling", all_projects=True, include_archived=True
    )
    assert {r.id for r in with_archived} == {memory.id}


async def test_user_vector_search_stores_embedding(user_service: UserMemoryService):
    await user_service.remember(
        content="User strongly prefers concise function names that accurately describe what the function does without abbreviation.",
    )
    results = await user_service.search(query="naming functions concise clarity")
    assert len(results) == 1


async def test_user_vector_search_returns_relevant_memory(user_service: UserMemoryService):
    await user_service.remember(
        content="User prefers test-driven development and writes failing tests before implementing any production code.",
    )
    await user_service.remember(
        content="User applies kebab-case naming for all file names in frontend projects without exception.",
    )
    results = await user_service.search(query="tests driven development TDD failing first")
    assert len(results) > 0
    assert "test" in results[0].content.lower()


async def test_user_archived_excluded_from_vector_search(user_service: UserMemoryService):
    memory = await user_service.remember(
        content="User previously used Yarn for package management but has since migrated all projects to pnpm for better performance.",
    )
    user_service.forget(memory.id)

    results = await user_service.search(query="Yarn package management migration")
    assert len(results) == 0


GARBAGE_MEMORIES = [
    "The best pasta shapes for thick cream sauces are rigatoni and pappardelle because they hold the sauce well.",
    "Mount Everest stands at 8,849 metres above sea level and is located in the Himalayas on the Nepal-Tibet border.",
    "Wool cardigans should be hand-washed in cold water and laid flat to dry to prevent shrinkage and maintain shape.",
    "The offside rule in football is triggered when an attacker receives the ball while nearer to the goal line than both the ball and the second-to-last defender.",
    "Tomatoes thrive in full sun and need at least six hours of direct sunlight per day along with consistent watering.",
    "The boiling point of water drops by roughly 1 degree Celsius for every 300 metres of elevation gain above sea level.",
]


async def _store_garbage(service: ProjectMemoryService, tmp_dir) -> None:
    for content in GARBAGE_MEMORIES:
        await service.remember(project_root=str(tmp_dir), content=content)


async def test_search_returns_relevant_not_garbage(service: ProjectMemoryService, tmp_dir):
    """Top result for a technical query must be the on-topic memory, not one of
    the unrelated noise memories stored alongside it."""
    await _store_garbage(service, tmp_dir)
    relevant = await service.remember(
        project_root=str(tmp_dir),
        content="The API gateway uses Redis as a distributed rate-limiting backend, keyed by client IP and route prefix with a sliding-window TTL.",
    )
    results = await service.search(project_root=str(tmp_dir), query="Redis rate limiting API gateway TTL", k=1)
    assert len(results) == 1
    assert results[0].id == relevant.id, (
        f"Expected relevant memory (id={relevant.id}) to rank first, got id={results[0].id}: {results[0].content[:80]}"
    )


async def test_search_cross_domain_discrimination(service: ProjectMemoryService, tmp_dir):
    """Search must discriminate across two completely different technical domains."""
    security_mem = await service.remember(
        project_root=str(tmp_dir),
        content="All outbound HTTP requests must include an HMAC-SHA256 signature header derived from the request body and a rotating secret key to prevent replay attacks.",
    )
    styling_mem = await service.remember(
        project_root=str(tmp_dir),
        content="Design tokens for colour, spacing, and typography are defined in tokens.css and must never be duplicated inline; components import them via CSS custom properties.",
    )

    security_results = await service.search(
        project_root=str(tmp_dir), query="HMAC signature authentication replay attack prevention", k=1
    )
    assert len(security_results) == 1
    assert security_results[0].id == security_mem.id, (
        f"Security query returned styling result first: {security_results[0].content[:80]}"
    )

    styling_results = await service.search(
        project_root=str(tmp_dir), query="CSS design tokens colour spacing typography custom properties", k=1
    )
    assert len(styling_results) == 1
    assert styling_results[0].id == styling_mem.id, (
        f"Styling query returned security result first: {styling_results[0].content[:80]}"
    )


async def test_search_top_k_stays_on_topic_amid_noise(service: ProjectMemoryService, tmp_dir):
    """With unrelated memories in the store, a domain query returns only the memories
    that answer it: not the noise, and not a same-domain memory about something else."""
    await _store_garbage(service, tmp_dir)
    replica = await service.remember(
        project_root=str(tmp_dir),
        content="Postgres read replicas are promoted automatically by Patroni when the primary fails a health check three times in a row.",
    )
    pool = await service.remember(
        project_root=str(tmp_dir),
        content="Connection pool size is capped at 20 per dyno to stay within Postgres's max_connections limit of 100 across five dynos.",
    )
    await service.remember(
        project_root=str(tmp_dir),
        content="Slow query logging is enabled at the 200 ms threshold; logs are shipped to Datadog and trigger a PagerDuty alert at 1 second.",
    )

    results = await service.search(project_root=str(tmp_dir), query="PostgreSQL connection pool replica failover", k=3)
    assert {r.id for r in results} == {replica.id, pool.id}, (
        f"Expected the replica and pool memories, got: {[r.content[:60] for r in results]}"
    )


async def test_user_search_returns_relevant_not_garbage(user_service: UserMemoryService):
    """User memory search must return the on-topic result ahead of unrelated noise."""
    noise_contents = [
        "User enjoys hiking and prefers trails with at least 500 metres of elevation gain on weekends.",
        "User collects vintage mechanical keyboards and follows several specialist forums for new arrivals.",
        "User drinks espresso in the morning and switches to herbal tea after 2 pm to avoid afternoon caffeine crashes.",
    ]
    for content in noise_contents:
        await user_service.remember(content=content)

    relevant = await user_service.remember(
        content="User always insists on structured logging with JSON output and correlation IDs on every log line so traces can be joined across services.",
    )

    results = await user_service.search(query="structured logging JSON correlation ID tracing", k=1)
    assert len(results) == 1
    assert results[0].id == relevant.id, (
        f"Expected relevant memory (id={relevant.id}), got id={results[0].id}: {results[0].content[:80]}"
    )


async def test_search_returns_nothing_for_unrelated_query(service: ProjectMemoryService, tmp_dir):
    await _store_garbage(service, tmp_dir)
    results = await service.search(project_root=str(tmp_dir), query="kubernetes ingress annotations for websockets")
    assert results == []


async def test_user_search_returns_nothing_for_unrelated_query(user_service: UserMemoryService):
    await user_service.remember(
        content="User prefers short commit messages in imperative mood with no trailing period."
    )
    results = await user_service.search(query="graphql schema stitching")
    assert results == []


async def test_search_finds_exact_identifier(service: ProjectMemoryService, tmp_dir):
    await service.remember(
        project_root=str(tmp_dir),
        content="Gateway errors are retried twice with jitter before the request fails with a 502 to the client.",
    )
    await service.remember(
        project_root=str(tmp_dir),
        content="Connection resets between services are logged at warn level with the peer address and request id.",
    )
    target = await service.remember(
        project_root=str(tmp_dir),
        content="ERR_CONN_RESET from the gateway means the upstream pod was OOM-killed; raise its memory limit instead of retrying.",
    )
    results = await service.search(project_root=str(tmp_dir), query="ERR_CONN_RESET")
    assert results[0].id == target.id


async def test_search_orders_by_relevance_and_paginates(service: ProjectMemoryService, tmp_dir):
    exact = await service.remember(
        project_root=str(tmp_dir),
        content="Stripe webhook retries use exponential backoff capped at five attempts with idempotency keys.",
    )
    related = await service.remember(
        project_root=str(tmp_dir),
        content="Stripe payment intents are created server-side and confirmed by the client with the publishable key.",
    )
    await _store_garbage(service, tmp_dir)

    query = "Stripe webhook retry backoff"
    results = await service.search(project_root=str(tmp_dir), query=query)
    assert [r.id for r in results][:1] == [exact.id]
    assert {r.id for r in results} <= {exact.id, related.id}

    second_page = await service.search(project_root=str(tmp_dir), query=query, k=1, offset=1)
    assert [r.id for r in second_page] == [r.id for r in results[1:2]]


def _records(*contents):
    """User memory records in candidate order: the first is the one nearest the query by embedding."""
    from agent_memory.types import UserMemoryRecord

    return [UserMemoryRecord(i, c, None, None, "", "", None) for i, c in enumerate(contents)]


async def test_relevance_keeps_best_match_scored_between_cutoffs(monkeypatch):
    """A memory worded differently from the query can rank first with a modest score: it is
    returned on its own, while a second memory with the same modest score is not."""
    from agent_memory import memory_service, rerank

    async def fake_score(query, documents):
        return [-4.0, -4.5, -12.0][: len(documents)]

    monkeypatch.setattr(rerank, "score", fake_score)
    results = await memory_service._relevant("q", _records("best", "second", "noise"), limit=8, offset=0)
    assert [r.content for r in results] == ["best"]


async def test_relevance_returns_weak_match_when_both_models_agree(monkeypatch):
    """Below the cutoff, the best match comes back marked weak when it is also the nearest by embedding."""
    from agent_memory import memory_service, rerank

    async def fake_score(query, documents):
        return [rerank.TOP_CUTOFF - 3, -11.0]

    monkeypatch.setattr(rerank, "score", fake_score)
    results = await memory_service._relevant("q", _records("weak", "noise"), limit=8, offset=0)
    assert [(r.content, r.weak_match) for r in results] == [("weak", True)]


async def test_relevance_returns_nothing_when_best_match_is_too_weak(monkeypatch):
    from agent_memory import memory_service, rerank

    async def fake_score(query, documents):
        return [rerank.WEAK_CUTOFF - 0.5, -11.0]

    monkeypatch.setattr(rerank, "score", fake_score)
    assert await memory_service._relevant("q", _records("weak", "noise"), limit=8, offset=0) == []


async def test_relevance_returns_nothing_when_models_disagree(monkeypatch):
    """The reranker's best match is not the memory nearest by embedding: nothing is returned."""
    from agent_memory import memory_service, rerank

    async def fake_score(query, documents):
        return [-9.0, -6.0]

    monkeypatch.setattr(rerank, "score", fake_score)
    assert await memory_service._relevant("q", _records("nearest", "reranked"), limit=8, offset=0) == []


async def test_relevance_returns_no_weak_match_past_the_first_page(monkeypatch):
    from agent_memory import memory_service, rerank

    async def fake_score(query, documents):
        return [-6.0]

    monkeypatch.setattr(rerank, "score", fake_score)
    assert await memory_service._relevant("q", _records("weak"), limit=8, offset=1) == []


async def test_relevance_returns_every_strong_match(monkeypatch):
    from agent_memory import memory_service, rerank

    async def fake_score(query, documents):
        return [3.0, rerank.EXTRA_CUTOFF + 0.5, rerank.EXTRA_CUTOFF - 0.5]

    monkeypatch.setattr(rerank, "score", fake_score)
    results = await memory_service._relevant("q", _records("a", "b", "c"), limit=8, offset=0)
    assert [r.content for r in results] == ["a", "b"]


async def test_keyword_query_finds_its_memory_as_a_weak_match(service: ProjectMemoryService, tmp_dir):
    """A short keyword query scores the right memory below the cutoff (about -8.6 here); the
    memory still comes back, marked weak, because it is also the nearest by embedding."""
    memory = await service.remember(
        project_root=str(tmp_dir), content="Run the web-app test suite with npm test from the repository root."
    )
    results = await service.search(project_root=str(tmp_dir), query="unit test command")
    assert [(r.id, r.weak_match) for r in results] == [(memory.id, True)]
    assert await service.search(project_root=str(tmp_dir), query="What is the capital of France?") == []
