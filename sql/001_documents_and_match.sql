-- 001 — Vector store schema for the RAG engine.
-- Run this once in the Supabase SQL editor. The agent has no Supabase access.
--
-- Shapes match what n8n's Supabase Vector Store node expects by default: a table
-- named `documents` with `content` / `metadata` / `embedding`, and a query function
-- named `match_documents`. Renaming either means re-pointing the n8n node.

-- pgvector. Supabase ships it; `if not exists` makes this safe to re-run.
create extension if not exists vector;

create table if not exists public.documents (
  id        bigserial primary key,
  content   text,
  metadata  jsonb,
  -- 1536 is the width of text-embedding-3-small. It is fixed at DDL time: switching
  -- embedding models later requires a migration, not a config change.
  embedding vector(1536)
);

-- Similarity search.
--
-- pgvector's `<=>` is cosine DISTANCE (0 = identical), so similarity is 1 - distance.
-- Ordering by the distance operator — not by the derived similarity — is what lets the
-- index serve the query; ordering by `1 - (...)` forces a sequential scan.
create or replace function public.match_documents (
  query_embedding vector(1536),
  match_count int default 10,
  filter jsonb default '{}'
) returns table (
  id bigint,
  content text,
  metadata jsonb,
  similarity float
)
language plpgsql
as $$
begin
  return query
  select
    d.id,
    d.content,
    d.metadata,
    1 - (d.embedding <=> query_embedding) as similarity
  from public.documents d
  where d.metadata @> filter
  order by d.embedding <=> query_embedding
  limit match_count;
end;
$$;

-- HNSW over cosine distance. Chosen over ivfflat because it needs no training pass
-- and stays accurate as rows are added — this table grows one ingestion at a time.
create index if not exists documents_embedding_hnsw
  on public.documents
  using hnsw (embedding vector_cosine_ops);

-- Supports the `metadata @> filter` predicate above.
create index if not exists documents_metadata_gin
  on public.documents
  using gin (metadata);
