-- PrepPath: saved Ask chats (2026-12-05, owner's request: "session history to be
-- stored on relogins and maintained on the database", listed in the side panel).
--
-- Run once in the Supabase SQL editor after 0008_phase9_monitoring.sql, before the
-- code that uses it is pushed (without this table the app still works, but chats
-- are not saved). Running it again is safe.
--
-- One row per chat: its course, a title (the first question) and its messages as a
-- JSON list (questions, replies, the pages they cite). Each student reads, changes
-- and deletes only their own chats. Admins and the laptop's secret key get no access:
-- the chat text stays the student's.

create table if not exists public.conversations (
  id bigint generated always as identity primary key,
  user_id uuid not null default auth.uid() references auth.users (id) on delete cascade,
  course_code text not null check (char_length(course_code) between 1 and 20),
  title text not null check (char_length(title) between 1 and 200),
  messages jsonb not null default '[]'
    check (jsonb_typeof(messages) = 'array' and octet_length(messages::text) <= 1000000),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now()
);
create index if not exists conversations_user_updated
  on public.conversations (user_id, updated_at desc);

-- The database sets the time of every change, so the newest chat comes first.
create or replace function public.conversation_changed()
returns trigger
language plpgsql
set search_path = ''
as $$
begin
  new.updated_at := now();
  return new;
end;
$$;

-- At most 500 chats per student (PrepPath's CHAT_MAX_SAVED); delete one to start more.
create or replace function public.conversation_limit()
returns trigger
language plpgsql
set search_path = ''
as $$
begin
  if (select count(*) from public.conversations where user_id = new.user_id) >= 500 then
    raise exception 'too many saved chats';
  end if;
  return new;
end;
$$;

drop trigger if exists conversation_changed on public.conversations;
create trigger conversation_changed before update on public.conversations
  for each row execute function public.conversation_changed();
drop trigger if exists conversation_limit on public.conversations;
create trigger conversation_limit before insert on public.conversations
  for each row execute function public.conversation_limit();

-- ------------------------------------------------------------------ access

alter table public.conversations enable row level security;

revoke all on public.conversations from anon, authenticated, service_role;
grant select, delete on public.conversations to authenticated;
grant insert (course_code, title, messages) on public.conversations to authenticated;
grant update (title, messages) on public.conversations to authenticated;

drop policy if exists "read own" on public.conversations;
drop policy if exists "add own" on public.conversations;
drop policy if exists "change own" on public.conversations;
drop policy if exists "remove own" on public.conversations;

create policy "read own" on public.conversations for select to authenticated
  using ((select auth.uid()) = user_id);
create policy "add own" on public.conversations for insert to authenticated
  with check ((select auth.uid()) = user_id);
create policy "change own" on public.conversations for update to authenticated
  using ((select auth.uid()) = user_id) with check ((select auth.uid()) = user_id);
create policy "remove own" on public.conversations for delete to authenticated
  using ((select auth.uid()) = user_id);
