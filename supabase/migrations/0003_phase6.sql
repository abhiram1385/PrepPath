-- PrepPath Phase 6: approved lessons, readable by every signed-in student and
-- written only from the owner's laptop (scripts.lessons publish, with the secret
-- key in .env).
--
-- Run once in the Supabase SQL editor after 0002_phase5.sql; see docs/deploy.md.
-- Running it again is safe.
--
-- Students reach this table with the publishable key ("authenticated"): they may
-- only read. The laptop's secret key bypasses row-level security to write.

-- ------------------------------------------------------------------ table

-- One row per approved lesson version of a topic. content is the checked lesson
-- JSON (points with passage numbers); passages lists those numbers' file, page
-- and Drive ID, never the course text itself.
create table if not exists public.lessons (
  course_code text not null check (char_length(course_code) between 1 and 20),
  lesson_id text not null check (char_length(lesson_id) between 1 and 120),  -- topic_id.version
  topic_id text not null check (topic_id ~ '^[a-z0-9]+(-[a-z0-9]+)*$'),
  version text not null check (version in ('detailed', 'short', 'simple')),
  content jsonb not null check (octet_length(content::text) <= 200000),
  passages jsonb not null check (octet_length(passages::text) <= 50000),
  model text not null default '' check (char_length(model) <= 100),
  generated date not null,
  updated_at timestamptz not null default now(),
  primary key (course_code, lesson_id)
);

-- ------------------------------------------------------------------ access

alter table public.lessons enable row level security;

revoke all on public.lessons from anon, authenticated;
grant select on public.lessons to authenticated;
grant select, insert, update, delete on public.lessons to service_role;

drop policy if exists "signed in can read" on public.lessons;
create policy "signed in can read" on public.lessons for select to authenticated
  using (true);
