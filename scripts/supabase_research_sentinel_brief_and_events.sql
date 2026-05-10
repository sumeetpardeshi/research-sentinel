-- Run after research_sentinel_findings exists.
-- Brief run (one row per orchestrator tick with OpenAI headline summary + confidence).
-- Findings link to a brief for timeline UI.

create table if not exists public.research_sentinel_brief_runs (
  id bigint generated always as identity primary key,
  inserted_at timestamptz not null default now(),
  run_count integer not null,
  research_topic text,
  key_takeaway text not null,
  confidence_0_100 integer not null,
  openai_model text,
  constraint research_sentinel_brief_runs_confidence_chk
    check (confidence_0_100 >= 0 and confidence_0_100 <= 100)
);

create index if not exists research_sentinel_brief_runs_inserted_at_idx
  on public.research_sentinel_brief_runs (inserted_at desc);

create index if not exists research_sentinel_brief_runs_run_count_idx
  on public.research_sentinel_brief_runs (run_count desc);

alter table public.research_sentinel_brief_runs enable row level security;

alter table public.research_sentinel_findings
  add column if not exists brief_run_id bigint references public.research_sentinel_brief_runs (id) on delete set null;

alter table public.research_sentinel_findings
  add column if not exists event_category text;

alter table public.research_sentinel_findings
  add column if not exists sentiment text;

alter table public.research_sentinel_findings
  add column if not exists event_at timestamptz;

create index if not exists research_sentinel_findings_brief_run_id_idx
  on public.research_sentinel_findings (brief_run_id);

create index if not exists research_sentinel_findings_event_category_idx
  on public.research_sentinel_findings (event_category);
