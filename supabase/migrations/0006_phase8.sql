-- PrepPath Phase 8: mock papers and each student's mock attempts.
--
-- Run once in the Supabase SQL editor after 0005_hours_today.sql; see
-- docs/deploy.md. Running it again is safe.
--
-- mock_papers: written from the laptop with the secret key (scripts.mock
-- publish), read-only for signed-in students. Each row is one whole paper: its
-- sections, time, marks, the past papers it rests on, the few-papers warning and
-- its questions (with answers and cited pages) as JSON.
--
-- mock_attempts: each student reads and writes only their own rows, and only
-- signed-in students have access (not the secret key's scripts). The start time
-- is set by the database when the attempt is created and cannot be changed by
-- the student (no column grant), so the timer cannot be reset by a refresh.

create table if not exists public.mock_papers (
  course_code text not null check (char_length(course_code) between 1 and 20),
  paper_id text not null check (char_length(paper_id) between 1 and 100),
  exam_type text not null check (exam_type in ('midsem', 'endsem', 'quiz')),
  title text not null check (char_length(title) between 1 and 200),
  marks real not null check (marks > 0),
  minutes integer not null check (minutes between 1 and 600),
  sections jsonb not null check (octet_length(sections::text) <= 20000),
  based_on jsonb not null default '[]' check (octet_length(based_on::text) <= 5000),
  warning text not null default '' check (char_length(warning) <= 2000),
  questions jsonb not null check (octet_length(questions::text) <= 1000000),
  updated_at timestamptz not null default now(),
  primary key (course_code, paper_id)
);

create table if not exists public.mock_attempts (
  id bigint generated always as identity primary key,
  user_id uuid not null default auth.uid() references auth.users (id) on delete cascade,
  course_code text not null check (char_length(course_code) between 1 and 20),
  paper_id text not null check (char_length(paper_id) between 1 and 100),
  started_at timestamptz not null default now(),
  ended_early jsonb not null default '[]' check (octet_length(ended_early::text) <= 2000),  -- sections finished early
  answers jsonb not null default '{}' check (octet_length(answers::text) <= 100000),       -- options, numbers, self-marks
  marks jsonb not null default '{}' check (octet_length(marks::text) <= 50000),            -- marks per question
  score real,
  max_score real,
  submitted_at timestamptz
);
create index if not exists mock_attempts_user_course on public.mock_attempts (user_id, course_code);

alter table public.mock_papers enable row level security;
alter table public.mock_attempts enable row level security;

revoke all on public.mock_papers, public.mock_attempts from anon, authenticated;
grant select on public.mock_papers to authenticated;
grant select, insert, update, delete on public.mock_papers to service_role;  -- the laptop's publish
grant select on public.mock_attempts to authenticated;
-- the student chooses only the paper; user_id and started_at come from the database
grant insert (course_code, paper_id) on public.mock_attempts to authenticated;
grant update (ended_early, answers, marks, score, max_score, submitted_at) on public.mock_attempts to authenticated;

drop policy if exists "signed in can read" on public.mock_papers;
drop policy if exists "read own" on public.mock_attempts;
drop policy if exists "add own" on public.mock_attempts;
drop policy if exists "change own" on public.mock_attempts;

create policy "signed in can read" on public.mock_papers for select to authenticated using (true);
create policy "read own" on public.mock_attempts for select to authenticated
  using ((select auth.uid()) = user_id);
create policy "add own" on public.mock_attempts for insert to authenticated
  with check ((select auth.uid()) = user_id);
create policy "change own" on public.mock_attempts for update to authenticated
  using ((select auth.uid()) = user_id) with check ((select auth.uid()) = user_id);
