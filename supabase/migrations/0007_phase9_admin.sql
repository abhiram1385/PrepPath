-- PrepPath Phase 9: admin accounts, and what only admins may see or change.
--
-- Run once in the Supabase SQL editor after 0006_phase8.sql; see
-- docs/deploy.md. Running it again is safe.
--
-- admins: the accounts allowed on the Admin page. Nobody can add themselves:
-- there is no grant to students; the owner adds an account in the SQL editor
-- (docs/deploy.md, section 12). is_admin() tells the app whether the signed-in
-- account is an admin, and the policies below use it, so the rule is checked by
-- the database, not only by hiding the page.
--
-- Admins can read every report and handle it (handled_at, handled_note), read
-- the error log, and see daily totals of questions asked (never which student
-- asked what). Students keep exactly their Phase 4 access.

create table if not exists public.admins (
  user_id uuid primary key references auth.users (id) on delete cascade,
  added_at timestamptz not null default now()
);
alter table public.admins enable row level security;
revoke all on public.admins from anon, authenticated;

create or replace function public.is_admin()
returns boolean
language sql
stable
security definer
set search_path = ''
as $$
  select exists (select 1 from public.admins where user_id = (select auth.uid()));
$$;
revoke execute on function public.is_admin() from public, anon;
grant execute on function public.is_admin() to authenticated;

-- ------------------------------------------------------------------ reports

alter table public.reports add column if not exists handled_at timestamptz;
alter table public.reports add column if not exists handled_note text not null default ''
  check (char_length(handled_note) <= 1000);  -- config.REPORT_NOTE_MAX_CHARS

grant update (handled_at, handled_note) on public.reports to authenticated;

drop policy if exists "admins read all" on public.reports;
drop policy if exists "admins handle" on public.reports;
create policy "admins read all" on public.reports for select to authenticated
  using ((select public.is_admin()));
create policy "admins handle" on public.reports for update to authenticated
  using ((select public.is_admin())) with check ((select public.is_admin()));

-- ------------------------------------------------------------------ errors

grant select on public.errors to authenticated;
drop policy if exists "admins read all" on public.errors;
create policy "admins read all" on public.errors for select to authenticated
  using ((select public.is_admin()));

-- ------------------------------------------------------------------ totals

-- Questions asked per day (India time) and how many students asked, for the
-- last `days` days: totals only. Refused for anyone who is not an admin.
create or replace function public.admin_usage(days integer default 14)
returns table (day date, students integer, messages integer)
language plpgsql
stable
security definer
set search_path = ''
as $$
begin
  if not public.is_admin() then
    raise exception 'Admins only.' using errcode = '42501';
  end if;
  return query
    select u.day, count(*)::integer, sum(u.messages)::integer
    from public.usage u
    where u.day > (now() at time zone 'Asia/Kolkata')::date - least(greatest(days, 1), 366)
    group by u.day
    order by u.day desc;
end;
$$;
revoke execute on function public.admin_usage(integer) from public, anon;
grant execute on function public.admin_usage(integer) to authenticated;

-- How many accounts have opened the app (one students row each). Admins only.
create or replace function public.admin_students()
returns integer
language plpgsql
stable
security definer
set search_path = ''
as $$
begin
  if not public.is_admin() then
    raise exception 'Admins only.' using errcode = '42501';
  end if;
  return (select count(*)::integer from public.students);
end;
$$;
revoke execute on function public.admin_students() from public, anon;
grant execute on function public.admin_students() to authenticated;
