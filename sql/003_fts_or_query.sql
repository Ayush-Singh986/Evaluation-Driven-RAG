-- 003 — Fix the full-text side of hybrid search: OR semantics instead of AND.
-- Run this in the Supabase SQL editor after 002. The agent has no Supabase access.
--
-- WHY THIS EXISTS
--
-- 002 used websearch_to_tsquery, which joins bare terms with AND. Against a real
-- question — "What are the four CSF Tiers, and what characterizes Tier 1 (Partial)
-- for cybersecurity risk governance?" — that becomes
--   four & csf & tier & 1 & partial & characterizes & cybersecurity & risk & governance
-- and exactly ONE chunk out of 92 contained every one of those lexemes. The full-text
-- retriever returned a single row, so RRF had nothing to fuse: it scored that lone row
-- 1/(60+1) — higher than anything the vector list could reach — and promoted a glossary
-- page to rank 1. Hybrid search was strictly worse than the naive baseline.
--
-- The fix is OR, not AND. Recall comes from matching ANY term; precision comes back
-- from ts_rank, which already scores a chunk by how many query lexemes it contains and
-- how densely. That is the correct division of labour between the query and the rank.

-- Turns free text into an OR-joined tsquery.
--
-- to_tsvector does the stemming and drops stop words, so "What are the ... for" costs
-- nothing. quote_literal wraps each lexeme so a token containing tsquery punctuation
-- (&, |, !, parens) cannot escape into the query grammar — this function takes user
-- input, and building a tsquery by string concatenation is an injection sink otherwise.
create or replace function public.rag_or_tsquery(q text)
returns tsquery
language sql
immutable
as $$
  select coalesce(
    (
      select string_agg(quote_literal(t.lexeme), ' | ')::tsquery
      from unnest(to_tsvector('english', q)) as t(lexeme, positions, weights)
    ),
    -- A query of nothing but stop words yields an empty tsvector. Return an empty
    -- tsquery rather than NULL: '' matches nothing, NULL would make @@ NULL and
    -- silently swallow the WHERE clause.
    ''::tsquery
  );
$$;

-- Same fusion as 002; only the tsquery construction changes.
create or replace function public.match_documents_hybrid (
  query_text      text,
  query_embedding vector(1536),
  match_count     int default 5,
  rrf_k           int default 60,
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
  with q as (
    select public.rag_or_tsquery(query_text) as tsq
  ),
  vector_hits as (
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
      ts_rank(d.fts, q.tsq) as text_rank,
      row_number() over (order by ts_rank(d.fts, q.tsq) desc, d.id) as pos
    from public.documents d, q
    where d.fts @@ q.tsq
    order by text_rank desc, d.id
    limit candidate_count
  )
  select
    d.id,
    d.content,
    d.metadata,
    coalesce(v.similarity, 0)::float as similarity,
    coalesce(t.text_rank, 0)::float  as text_rank,
    v.pos::int                       as vector_pos,
    t.pos::int                       as text_pos,
    (coalesce(1.0 / (rrf_k + v.pos), 0.0)
       + coalesce(1.0 / (rrf_k + t.pos), 0.0))::float as rrf_score
  from vector_hits v
  full outer join text_hits t on t.id = v.id
  join public.documents d on d.id = coalesce(v.id, t.id)
  order by rrf_score desc, d.id
  limit match_count;
$$;
