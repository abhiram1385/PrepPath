-- PrepPath Phase 5: reviewed topics (with PYQ weight and coverage) and reviewed
-- past-paper questions, readable by every signed-in student and written only
-- from the owner's laptop (scripts.topics publish, with the secret key in .env).
--
-- Run once in the Supabase SQL editor after 0001_phase4.sql; see docs/deploy.md.
-- Running it again is safe.
--
-- Students reach these tables with the publishable key ("authenticated"): they
-- may only read. There is no insert, update or delete grant for them; the
-- laptop's secret key bypasses row-level security to write.

-- ------------------------------------------------------------------ tables

-- One row per reviewed topic. prerequisite_ids are topic IDs of the same course
-- (the laptop checks that they exist and form no loop before writing).
create table if not exists public.topics (
  course_code text not null check (char_length(course_code) between 1 and 20),
  topic_id text not null check (topic_id ~ '^[a-z0-9]+(-[a-z0-9]+)*$'),
  name text not null check (char_length(name) between 1 and 200),
  unit text not null check (char_length(unit) between 1 and 200),
  description text not null default '' check (char_length(description) <= 1000),
  prerequisite_ids text[] not null default '{}',
  study_order integer not null check (study_order >= 1),  -- 1 = study first
  pyq_weight real not null check (pyq_weight between 0 and 1),  -- blended share
  pyq_raw_share real not null check (pyq_raw_share between 0 and 1),
  pyq_marks real not null check (pyq_marks >= 0),
  pyq_questions integer not null check (pyq_questions >= 0),
  pyq_papers integer not null check (pyq_papers >= 0),
  pyq_papers_total integer not null check (pyq_papers_total >= 0),  -- papers behind all weights
  coverage text not null check (coverage in ('covered', 'partial', 'missing')),
  coverage_detail text not null default '' check (char_length(coverage_detail) <= 300),
  updated_at timestamptz not null default now(),
  primary key (course_code, topic_id)
);

-- One row per reviewed past-paper question. source is 'pyq' now; generated
-- practice questions (later phases) will use 'generated'.
create table if not exists public.questions (
  course_code text not null check (char_length(course_code) between 1 and 20),
  question_id text not null check (char_length(question_id) between 1 and 100),
  source text not null default 'pyq' check (source in ('pyq', 'generated')),
  exam_type text not null check (exam_type in ('midsem', 'endsem', 'quiz')),
  year text not null default '' check (char_length(year) <= 10),
  number text not null check (char_length(number) between 1 and 20),
  marks real check (marks > 0 and marks <= 100),
  type text not null check (type in ('numerical', 'derivation', 'theory', 'objective')),
  topic_ids text[] not null check (cardinality(topic_ids) >= 1),
  text text not null check (char_length(text) between 1 and 20000),
  solution text not null default '' check (char_length(solution) <= 40000),
  file_name text not null default '' check (char_length(file_name) <= 300),
  page integer not null check (page >= 1),
  drive_id text not null default '' check (char_length(drive_id) <= 100),
  reviewed boolean not null default false,
  updated_at timestamptz not null default now(),
  primary key (course_code, question_id)
);
create index if not exists questions_topic_ids on public.questions using gin (topic_ids);

-- ------------------------------------------------------------------ access

alter table public.topics enable row level security;
alter table public.questions enable row level security;

revoke all on public.topics, public.questions from anon, authenticated;
grant select on public.topics, public.questions to authenticated;
grant select, insert, update, delete on public.topics, public.questions to service_role;

drop policy if exists "signed in can read" on public.topics;
drop policy if exists "signed in can read" on public.questions;

create policy "signed in can read" on public.topics for select to authenticated
  using (true);
create policy "signed in can read" on public.questions for select to authenticated
  using (true);
