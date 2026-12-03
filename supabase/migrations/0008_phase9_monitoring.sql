-- Phase 9: monitoring. Run once in the Supabase SQL editor, after 0007.
--
-- Each answer on Ask adds to the student's row for the day (public.usage): one
-- answer, the model calls it made, and the milliseconds spent searching and
-- writing. Only totals per student per day, never the question. Students still
-- cannot write usage directly: record_answer() only ever adds to the caller's
-- own row for today, with each number capped. admin_usage() now also returns
-- the answers, model calls and average times per day (admins only).

alter table public.usage
  add column if not exists answers integer not null default 0 check (answers >= 0),
  add column if not exists model_calls integer not null default 0 check (model_calls >= 0),
  add column if not exists search_ms bigint not null default 0 check (search_ms >= 0),
  add column if not exists answer_ms bigint not null default 0 check (answer_ms >= 0);

-- One answer for the signed-in student. Numbers outside the limits are capped:
-- milliseconds at config.MONITOR_MAX_MS, model calls at config.MONITOR_MAX_CALLS.
create or replace function public.record_answer(search_ms integer, answer_ms integer, model_calls integer)
returns void
language plpgsql
security definer
set search_path = ''
as $$
declare
  max_ms constant integer := 600000;  -- config.MONITOR_MAX_MS
  max_calls constant integer := 10;  -- config.MONITOR_MAX_CALLS
  student uuid := auth.uid();
  today date := (now() at time zone 'Asia/Kolkata')::date;  -- config.DAY_TIMEZONE
begin
  if student is null then
    raise exception 'Not signed in.' using errcode = '42501';
  end if;
  insert into public.usage as u (user_id, day, answers, model_calls, search_ms, answer_ms)
  values (student, today, 1,
          least(greatest(coalesce(record_answer.model_calls, 0), 0), max_calls),
          least(greatest(coalesce(record_answer.search_ms, 0), 0), max_ms),
          least(greatest(coalesce(record_answer.answer_ms, 0), 0), max_ms))
  on conflict (user_id, day) do update
    set answers = u.answers + 1,
        model_calls = u.model_calls + excluded.model_calls,
        search_ms = u.search_ms + excluded.search_ms,
        answer_ms = u.answer_ms + excluded.answer_ms;
end;
$$;
revoke execute on function public.record_answer(integer, integer, integer) from public, anon;
grant execute on function public.record_answer(integer, integer, integer) to authenticated;

-- Totals per day for the Admin page (admins only). The return columns change,
-- so the 0007 version is dropped first.
drop function if exists public.admin_usage(integer);
create function public.admin_usage(days integer default 14)
returns table (day date, students integer, messages integer, answers integer, model_calls integer,
               avg_search_ms integer, avg_answer_ms integer)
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
    select u.day, count(*)::integer, sum(u.messages)::integer, sum(u.answers)::integer,
           sum(u.model_calls)::integer,
           (sum(u.search_ms) / nullif(sum(u.answers), 0))::integer,
           (sum(u.answer_ms) / nullif(sum(u.answers), 0))::integer
    from public.usage u
    where u.day > (now() at time zone 'Asia/Kolkata')::date - least(greatest(days, 1), 366)
    group by u.day
    order by u.day desc;
end;
$$;
revoke execute on function public.admin_usage(integer) from public, anon;
grant execute on function public.admin_usage(integer) to authenticated;
