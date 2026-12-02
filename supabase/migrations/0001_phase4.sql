-- PrepPath Phase 4: login data, each student's rows readable only by that
-- student (row-level security), a daily question cap enforced by the
-- database, and sign-up limited to @iitk.ac.in addresses.
--
-- Run once in the Supabase SQL editor; see docs/deploy.md. Running it again is
-- safe: it creates what is missing and replaces the functions and policies.
--
-- The app connects with the publishable key, so it acts as the signed-in
-- student ("authenticated") and every policy below applies to it.

-- ------------------------------------------------------------------ tables

-- One row per account, written by the app after the first login.
create table if not exists public.students (
  user_id uuid primary key default auth.uid() references auth.users (id) on delete cascade,
  username text not null check (username ~ '^[a-z0-9][a-z0-9._-]{0,63}$'),
  created_at timestamptz not null default now()
);

-- Questions asked per day. Students can read their own counts but only the
-- use_message() function below can change them.
create table if not exists public.usage (
  user_id uuid not null references auth.users (id) on delete cascade,
  day date not null,
  messages integer not null default 0 check (messages >= 0),
  primary key (user_id, day)
);

-- "Report a problem" on a reply. Holds what the student chose to report.
create table if not exists public.reports (
  id bigint generated always as identity primary key,
  user_id uuid not null default auth.uid() references auth.users (id) on delete cascade,
  created_at timestamptz not null default now(),
  course_code text not null check (char_length(course_code) between 1 and 20),
  question text not null check (char_length(question) <= 1000),  -- config.MAX_QUESTION_CHARS
  reply text not null check (char_length(reply) <= 8000),
  sources text not null default '' check (char_length(sources) <= 2000),
  note text not null default '' check (char_length(note) <= 1000)  -- config.REPORT_NOTE_MAX_CHARS
);
create index if not exists reports_user_id on public.reports (user_id);

-- Errors the app met while serving a student. Never holds the question text.
create table if not exists public.errors (
  id bigint generated always as identity primary key,
  user_id uuid not null default auth.uid() references auth.users (id) on delete cascade,
  created_at timestamptz not null default now(),
  kind text not null check (char_length(kind) between 1 and 50),
  detail text not null default '' check (char_length(detail) <= 300)  -- config.ERROR_DETAIL_MAX_CHARS
);
create index if not exists errors_user_id on public.errors (user_id);

-- ------------------------------------------------------------------ access

alter table public.students enable row level security;
alter table public.usage enable row level security;
alter table public.reports enable row level security;
alter table public.errors enable row level security;

-- Nothing for visitors who are not signed in; only what the app needs for
-- students. Policies then limit every statement to the student's own rows.
revoke all on public.students, public.usage, public.reports, public.errors from anon, authenticated;
grant select, insert, update on public.students to authenticated;
grant select on public.usage to authenticated;
grant select, insert on public.reports to authenticated;
grant insert on public.errors to authenticated;

drop policy if exists "read own" on public.students;
drop policy if exists "add own" on public.students;
drop policy if exists "change own" on public.students;
drop policy if exists "read own" on public.usage;
drop policy if exists "read own" on public.reports;
drop policy if exists "add own" on public.reports;
drop policy if exists "add own" on public.errors;

-- The username must be the student's own: the part of their login email
-- before @iitk.ac.in.
create policy "read own" on public.students for select to authenticated
  using ((select auth.uid()) = user_id);
create policy "add own" on public.students for insert to authenticated
  with check ((select auth.uid()) = user_id
              and username || '@iitk.ac.in' = (select auth.jwt() ->> 'email'));
create policy "change own" on public.students for update to authenticated
  using ((select auth.uid()) = user_id)
  with check ((select auth.uid()) = user_id
              and username || '@iitk.ac.in' = (select auth.jwt() ->> 'email'));

create policy "read own" on public.usage for select to authenticated
  using ((select auth.uid()) = user_id);

create policy "read own" on public.reports for select to authenticated
  using ((select auth.uid()) = user_id);
create policy "add own" on public.reports for insert to authenticated
  with check ((select auth.uid()) = user_id);

create policy "add own" on public.errors for insert to authenticated
  with check ((select auth.uid()) = user_id);

-- ------------------------------------------------------------------ daily cap

-- Counts one question for the signed-in student and says whether it is
-- allowed. Runs with the owner's rights so it can write usage, but only ever
-- touches the caller's own row (auth.uid()). The day follows India time.
create or replace function public.use_message()
returns table (allowed boolean, used integer, cap integer)
language plpgsql
security definer
set search_path = ''
as $$
declare
  daily_cap constant integer := 30;  -- config.DAILY_MESSAGE_CAP
  student uuid := auth.uid();
  today date := (now() at time zone 'Asia/Kolkata')::date;  -- config.DAY_TIMEZONE
  counted integer;
begin
  if student is null then
    raise exception 'Not signed in.' using errcode = '42501';
  end if;
  insert into public.usage as u (user_id, day, messages)
  values (student, today, 1)
  on conflict (user_id, day) do update
    set messages = u.messages + 1
    where u.messages < daily_cap
  returning u.messages into counted;
  if counted is null then  -- the cap was already reached: nothing changed
    return query select false, daily_cap, daily_cap;
  else
    return query select true, counted, daily_cap;
  end if;
end;
$$;

revoke execute on function public.use_message() from public, anon;
grant execute on function public.use_message() to authenticated;

-- ------------------------------------------------------------------ sign-up hook

-- Supabase calls this before creating any account (Authentication > Hooks >
-- Before User Created). Only <username>@iitk.ac.in may sign up; the app checks
-- the same, but this check cannot be bypassed by calling Supabase directly.
create or replace function public.hook_iitk_only(event jsonb)
returns jsonb
language plpgsql
as $$
declare
  email text := lower(coalesce(event -> 'user' ->> 'email', ''));
begin
  if email ~ '^[a-z0-9][a-z0-9._-]{0,63}@iitk\.ac\.in$' then
    return '{}'::jsonb;
  end if;
  return jsonb_build_object('error', jsonb_build_object(
    'http_code', 403,
    'message', 'Only @iitk.ac.in accounts can sign up.'));
end;
$$;

grant execute on function public.hook_iitk_only(jsonb) to supabase_auth_admin;
revoke execute on function public.hook_iitk_only(jsonb) from authenticated, anon, public;
grant usage on schema public to supabase_auth_admin;
