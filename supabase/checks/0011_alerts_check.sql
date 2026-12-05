-- Check for 0011_alerts.sql. Paste into the Supabase SQL editor after running 0011.
--
-- It acts as the first admin account, adds four errors of an invented kind and
-- asks error_alert() (expect: not due), adds a fifth and asks again (expect: an
-- alert with 5 errors), then asks once more (expect: not due, the cooldown).
-- It always ends with an ERROR whose message is the result: raising it undoes
-- everything the check did, so no errors or alerts are kept. Nothing is emailed:
-- only the app sends emails.

do $$
declare
  first_try integer;
  second_try integer;
  third_try integer;
begin
  perform set_config('request.jwt.claims',
                     json_build_object('sub', (select user_id from public.admins limit 1),
                                       'role', 'authenticated')::text, true);
  if auth.uid() is null then
    raise exception 'Alert check: no admin account found (public.admins is empty).';
  end if;
  insert into public.errors (kind, detail)
    select 'alert_check', 'SQL check, undone' from generate_series(1, 4);
  select count(*) into first_try from public.error_alert('alert_check');
  insert into public.errors (kind, detail) values ('alert_check', 'SQL check, undone');
  select max(error_count) into second_try from public.error_alert('alert_check');
  select count(*) into third_try from public.error_alert('alert_check');
  raise exception 'Alert check (undone, nothing kept): after 4 errors % (expect no alert); after 5 errors % (expect an alert with 5 errors); right after %.',
    case when first_try = 0 then 'no alert, OK' else 'an alert, WRONG' end,
    case when second_try = 5 then 'an alert with 5 errors, OK'
         when second_try is null then 'no alert, WRONG (or today''s 6 alerts are used up)'
         else 'an alert with ' || second_try || ' errors, WRONG' end,
    case when third_try = 0 then 'no alert (cooldown), OK' else 'another alert, WRONG' end;
end;
$$;
