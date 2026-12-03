-- PrepPath Phase 7 addition: "today I have X hours". A student can change the
-- hours of the current day only (0 for a day off); other days keep daily_hours.
--
-- Run once in the Supabase SQL editor after 0004_phase7.sql; see docs/deploy.md.
-- Running it again is safe. The existing row-level security on study_settings
-- (each student reads and changes only their own row) covers the new columns.

alter table public.study_settings
  add column if not exists today_date date,
  add column if not exists today_hours real;

alter table public.study_settings drop constraint if exists study_settings_today_hours_check;
alter table public.study_settings add constraint study_settings_today_hours_check
  check (today_hours is null or (today_hours >= 0 and today_hours <= 16));
