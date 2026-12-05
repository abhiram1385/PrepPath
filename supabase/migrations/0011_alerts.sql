-- Phase 11: error alerts. Run once in the Supabase SQL editor, after 0010.
--
-- When the app logs an error it asks error_alert(kind) whether an email is due.
-- Students cannot read public.errors, so the counting happens here, in a function
-- that runs with the database's rights and returns only numbers. Deciding and
-- recording happen in one call, under one lock, so two sessions failing at the
-- same moment record one alert, not two. The limits are written here, not taken
-- from the caller: anyone signed in can call these functions with any arguments.
--
-- public.alerts holds one row per alert: the kind, how many errors, the window,
-- and whether the email went out. Only admins read it. Nobody gains read access
-- to public.errors.

create table if not exists public.alerts (
  id bigint generated always as identity primary key,
  created_at timestamptz not null default now(),
  kind text not null check (char_length(kind) between 1 and 50),
  error_count integer not null check (error_count >= 0),
  window_minutes integer not null check (window_minutes > 0),
  status text not null default 'due' check (status in ('due', 'sent', 'failed')),
  finished_at timestamptz
);
create index if not exists alerts_created_at on public.alerts (created_at desc);

alter table public.alerts enable row level security;
revoke all on public.alerts from anon, authenticated;
grant select on public.alerts to authenticated;
drop policy if exists "admins read all" on public.alerts;
create policy "admins read all" on public.alerts for select to authenticated
  using ((select public.is_admin()));

-- Is an alert due for this kind of error? If so, record it and return its id and
-- the count; otherwise return no row. Due when the kind has at least the
-- threshold of errors in the window, no alert of that kind within the cooldown,
-- and fewer than the daily cap of alerts today (India time).
create or replace function public.error_alert(kind text)
returns table (alert_id bigint, error_count integer, window_minutes integer)
language plpgsql
security definer
set search_path = ''
as $$
declare
  alert_window constant integer := 15;  -- config.ALERT_WINDOW_MINUTES
  threshold constant integer := 5;  -- config.ALERT_ERROR_THRESHOLD
  cooldown constant integer := 60;  -- config.ALERT_COOLDOWN_MINUTES
  max_per_day constant integer := 6;  -- config.ALERT_MAX_PER_DAY
  today date := (now() at time zone 'Asia/Kolkata')::date;  -- config.DAY_TIMEZONE
  recent integer;
  new_id bigint;
begin
  if auth.uid() is null then
    raise exception 'Not signed in.' using errcode = '42501';
  end if;
  if error_alert.kind is null or char_length(error_alert.kind) not between 1 and 50 then
    return;
  end if;
  -- One decision at a time, held until this call's transaction ends.
  perform pg_advisory_xact_lock(hashtext('preppath.error_alert'));
  select count(*)::integer into recent
    from public.errors e
    where e.kind = error_alert.kind
      and e.created_at > now() - make_interval(mins => alert_window);
  if recent < threshold then
    return;
  end if;
  if exists (select 1 from public.alerts a
             where a.kind = error_alert.kind
               and a.created_at > now() - make_interval(mins => cooldown)) then
    return;
  end if;
  if (select count(*) from public.alerts a
      where (a.created_at at time zone 'Asia/Kolkata')::date = today) >= max_per_day then
    return;
  end if;
  insert into public.alerts (kind, error_count, window_minutes)
    values (error_alert.kind, recent, alert_window)
    returning id into new_id;
  return query select new_id, recent, alert_window;
end;
$$;
revoke execute on function public.error_alert(text) from public, anon;
grant execute on function public.error_alert(text) to authenticated;

-- After trying to send: marks a fresh alert sent or failed. Only an alert that is
-- still due and at most 10 minutes old (config.ALERT_RESULT_MINUTES) changes.
create or replace function public.alert_result(alert_id bigint, sent boolean)
returns void
language plpgsql
security definer
set search_path = ''
as $$
begin
  if auth.uid() is null then
    raise exception 'Not signed in.' using errcode = '42501';
  end if;
  update public.alerts a
    set status = case when alert_result.sent then 'sent' else 'failed' end,
        finished_at = now()
    where a.id = alert_result.alert_id
      and a.status = 'due'
      and a.created_at > now() - make_interval(mins => 10);  -- config.ALERT_RESULT_MINUTES
end;
$$;
revoke execute on function public.alert_result(bigint, boolean) from public, anon;
grant execute on function public.alert_result(bigint, boolean) to authenticated;

-- The Admin page's "Send a test alert": records a test alert (no errors needed)
-- if today's cap allows. Admins only.
create or replace function public.admin_test_alert()
returns table (alert_id bigint, error_count integer, window_minutes integer)
language plpgsql
security definer
set search_path = ''
as $$
declare
  alert_window constant integer := 15;  -- config.ALERT_WINDOW_MINUTES
  max_per_day constant integer := 6;  -- config.ALERT_MAX_PER_DAY
  today date := (now() at time zone 'Asia/Kolkata')::date;  -- config.DAY_TIMEZONE
  new_id bigint;
begin
  if not public.is_admin() then
    raise exception 'Admins only.' using errcode = '42501';
  end if;
  perform pg_advisory_xact_lock(hashtext('preppath.error_alert'));
  if (select count(*) from public.alerts a
      where (a.created_at at time zone 'Asia/Kolkata')::date = today) >= max_per_day then
    return;
  end if;
  insert into public.alerts (kind, error_count, window_minutes)
    values ('test', 0, alert_window)  -- config.ALERT_TEST_KIND
    returning id into new_id;
  return query select new_id, 0, alert_window;
end;
$$;
revoke execute on function public.admin_test_alert() from public, anon;
grant execute on function public.admin_test_alert() to authenticated;
