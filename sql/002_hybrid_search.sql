-- 002 — Hybrid search: full-text alongside the vector, fused by Reciprocal Rank Fusion.
-- Run this once in the Supabase SQL editor, after 001. The agent has no Supabase access.
--
-- Why: the naive baseline (docs/RESULTS.md) ranked a table-of-contents line second,
-- because cosine similarity rewards wording overlap and cannot tell a heading from a
-- definition. Lexical scoring gets that case right; the vector gets paraphrase right.
-- Fusing both beats either alone.

-- A stored, generated tsvector: computed by Postgres on write, so it can never drift
-- out of sync with `content` the way a trigger-maintained column can.
alter table public.documents
  add column if not exists fts tsvector
  generated always as (to_tsvector('english', content)) stored;

create index if not exists documents_fts_gin
  on public.documents
  using gin (fts);

-- Reciprocal Rank Fusion.
--
-- RRF scores a row by 1/(k + rank) in each list and sums. It uses only the RANKS, never
-- the raw scores — which is the point: cosine similarity (~0.6-0.8 here) and ts_rank
-- (unbounded, corpus-dependent) are not on a comparable scale, so any weighted sum of
-- the raw numbers would be arbitrary. k=60 is the value from the original RRF paper; it
-- damps the top of each list enough that one list cannot dominate on its own.
create or replace function public.match_documents_hybrid (
  query_text      text,
  query_embedding vector(1536),
  match_count     int default 5,
  rrf_k           int default 60,
  -- How deep to look in each list before fusing. Wider than match_count on purpose: a
  -- row ranked 15th by vector and 3rd by text should still be able to surface.
  candidate_count int default 30
) returns table (
  id            bigint,
  content       text,
  metadata      jsonb,
  similarity    float,
  text_rank     float,
  vector_pos    int,
  text_pos      int,
  rrf_score     float
)
language sql
as $$
  with vector_hits as (
    select
      d.id,
      1 - (d.embedding <=> query_embedding) as similarity,
      row_number() over (order by d.embedding <=> query_embedding) as pos
    from public.documents d
    order by d.embedding <=> query_embedding
    limit candidate_count
  ),
  text_hits as (
    select
      d.id,
      ts_rank(d.fts, websearch_to_tsquery('english', query_text)) as text_rank,
      row_number() over (
        order by ts_rank(d.fts, websearch_to_tsquery('english', query_text)) desc
      ) as pos
    from public.documents d
    -- websearch_to_tsquery, not plainto_tsquery: it tolerates natural question text
    -- (quotes, OR, -term) instead of erroring on it.
    where d.fts @@ websearch_to_tsquery('english', query_text)
    order by text_rank desc
    limit candidate_count
  )
  select
    d.id,
    d.content,
    d.metadata,
    coalesce(v.similarity, 0)::float  as similarity,
    coalesce(t.text_rank, 0)::float   as text_rank,
    v.pos::int                        as vector_pos,
    t.pos::int                        as text_pos,
    (coalesce(1.0 / (rrf_k + v.pos), 0.0)
       + coalesce(1.0 / (rrf_k + t.pos), 0.0))::float as rrf_score
  -- full outer join: a row that only one retriever found still competes. An inner join
  -- would silently turn hybrid search into an intersection, which is strictly worse
  -- than either retriever alone.
  from vector_hits v
  full outer join text_hits t on t.id = v.id
  join public.documents d on d.id = coalesce(v.id, t.id)
  order by rrf_score desc
  limit match_count;
$$;
