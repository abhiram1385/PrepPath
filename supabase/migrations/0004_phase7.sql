-- PrepPath Phase 7: practice questions (generated and past-paper, with the hint
-- ladder) and each student's study data: settings, mastery, practice attempts
-- and lessons read.
--
-- Run once in the Supabase SQL editor after 0003_phase6.sql; see docs/deploy.md.
-- Running it again is safe.
--
-- Questions stay read-only for students (written from the laptop with the
-- secret key). Each student reads and writes only their own study rows. A
-- student could write wrong scores into their own rows, but that changes only
-- their own plan, never anyone else's.

-- ------------------------------------------------------------------ questions

-- Generated questions have no exam: they use exam_type 'none'.
alter table public.questions drop constraint if exists questions_exam_type_check;
alter table public.questions add constraint questions_exam_type_check
  check (exam_type in ('midsem', 'endsem', 'quiz', 'none'));

alter table public.questions
  add column if not exists quick boolean not null default false,       -- used by the diagnostic
  add column if not exists options text[] not null default '{}',        -- multiple choice
  add column if not exists correct integer,                             -- index of the right option
  add column if not exists answer double precision,                     -- numerical answer
  add column if not exists unit text not null default '' check (char_length(unit) <= 50),
  add column if not exists hint text not null default '' check (char_length(hint) <= 2000),
  add column if not exists next_step text not null default '' check (char_length(next_step) <= 4000),
  add column if not exists sources jsonb not null default '[]'
    check (octet_length(sources::text) <= 20000);  -- cited pages: file, page, Drive ID

-- ------------------------------------------------------------------ study data

-- A student's settings for one course.
create table if not exists public.study_settings (
  user_id uuid not null default auth.uid() references auth.users (id) on delete cascade,
  course_code text not null check (char_length(course_code) between 1 and 20),
  exam_date date not null,
  daily_hours real not null check (daily_hours > 0 and daily_hours <= 16),
  diagnostic_done boolean not null default false,
  focus_topic text not null default '' check (char_length(focus_topic) <= 100),  -- from the trace
  updated_at timestamptz not null default now(),
  primary key (user_id, course_code)
);

create table if not exists public.mastery (
  user_id uuid not null default auth.uid() references auth.users (id) on delete cascade,
  course_code text not null check (char_length(course_code) between 1 and 20),
  topic_id text not null check (topic_id ~ '^[a-z0-9]+(-[a-z0-9]+)*$'),
  mastery real not null check (mastery between 0 and 1),
  updated_at timestamptz not null default now(),
  primary key (user_id, course_code, topic_id)
);

-- One row per answer (diagnostic, practice, or a prerequisite-trace check).
create table if not exists public.attempts (
  id bigint generated always as identity primary key,
  user_id uuid not null default auth.uid() references auth.users (id) on delete cascade,
  created_at timestamptz not null default now(),
  course_code text not null check (char_length(course_code) between 1 and 20),
  topic_id text not null check (char_length(topic_id) between 1 and 100),
  question_id text not null check (char_length(question_id) between 1 and 100),
  kind text not null check (kind in ('diagnostic', 'practice', 'trace')),
  score real not null check (score between 0 and 1),
  self_marked boolean not null default false,
  hints_used smallint not null default 0 check (hints_used between 0 and 3)
);
create index if not exists attempts_user_course on public.attempts (user_id, course_code);

create table if not exists public.lesson_reads (
  user_id uuid not null default auth.uid() references auth.users (id) on delete cascade,
  course_code text not null check (char_length(course_code) between 1 and 20),
  topic_id text not null check (topic_id ~ '^[a-z0-9]+(-[a-z0-9]+)*$'),
  read_at timestamptz not null default now(),
  primary key (user_id, course_code, topic_id)
);

-- ------------------------------------------------------------------ access

alter table public.study_settings enable row level security;
alter table public.mastery enable row level security;
alter table public.attempts enable row level security;
alter table public.lesson_reads enable row level security;

revoke all on public.study_settings, public.mastery, public.attempts, public.lesson_reads
  from anon, authenticated;
grant select, insert, update on public.study_settings, public.mastery to authenticated;
grant select, insert on public.attempts, public.lesson_reads to authenticated;

drop policy if exists "read own" on public.study_settings;
drop policy if exists "add own" on public.study_settings;
drop policy if exists "change own" on public.study_settings;
drop policy if exists "read own" on public.mastery;
drop policy if exists "add own" on public.mastery;
drop policy if exists "change own" on public.mastery;
drop policy if exists "read own" on public.attempts;
drop policy if exists "add own" on public.attempts;
drop policy if exists "read own" on public.lesson_reads;
drop policy if exists "add own" on public.lesson_reads;

create policy "read own" on public.study_settings for select to authenticated
  using ((select auth.uid()) = user_id);
create policy "add own" on public.study_settings for insert to authenticated
  with check ((select auth.uid()) = user_id);
create policy "change own" on public.study_settings for update to authenticated
  using ((select auth.uid()) = user_id) with check ((select auth.uid()) = user_id);
create policy "read own" on public.mastery for select to authenticated
  using ((select auth.uid()) = user_id);
create policy "add own" on public.mastery for insert to authenticated
  with check ((select auth.uid()) = user_id);
create policy "change own" on public.mastery for update to authenticated
  using ((select auth.uid()) = user_id) with check ((select auth.uid()) = user_id);
create policy "read own" on public.attempts for select to authenticated
  using ((select auth.uid()) = user_id);
create policy "add own" on public.attempts for insert to authenticated
  with check ((select auth.uid()) = user_id);
create policy "read own" on public.lesson_reads for select to authenticated
  using ((select auth.uid()) = user_id);
create policy "add own" on public.lesson_reads for insert to authenticated
  with check ((select auth.uid()) = user_id);
