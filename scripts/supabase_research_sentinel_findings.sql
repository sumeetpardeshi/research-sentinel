-- Run in Supabase SQL editor (or migrate) before enabling RESEARCH_SENTINEL_ENABLE_SUPABASE_SYNC.
-- PostgREST table: public.research_sentinel_findings

create table if not exists public.research_sentinel_findings (
  id bigint generated always as identity primary key,
  inserted_at timestamptz not null default now(),
  run_count integer not null,
  last_checked_iso text,
  research_topic text,
  source text not null,
  title text not null,
  url text,
  summary text,
  fetched_at text,
  raw jsonb
);

create index if not exists research_sentinel_findings_run_count_idx
  on public.research_sentinel_findings (run_count desc);

create index if not exists research_sentinel_findings_inserted_at_idx
  on public.research_sentinel_findings (inserted_at desc);

create index if not exists research_sentinel_findings_source_idx
  on public.research_sentinel_findings (source);

alter table public.research_sentinel_findings enable row level security;

-- Service role bypasses RLS for server-side Sentinel writes.
-- Optional: allow authenticated dashboard reads (adjust to your app):
-- create policy "read findings for authenticated"
--   on public.research_sentinel_findings for select to authenticated using (true);
