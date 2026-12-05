-- PrepPath: each guest's saved Ask chats kept apart (2026-12-06, owner's request).
--
-- Visitors log in as one shared account, guest@iitk.ac.in, which the owner creates in the
-- Supabase dashboard (docs/deploy.md). Each browser that logs in as the guest gets a random
-- key, kept in a cookie; its chats carry that key, and PrepPath lists, opens, changes and
-- deletes only the guest chats with this browser's key. Students' chats have no key and
-- are unchanged.
--
-- The database still lets each account reach only its own rows (0009). All guests are one
-- account to the database, so keeping one guest's chats from another is done by PrepPath's
-- code; visitors never reach the database directly.
--
-- Run once in the Supabase SQL editor after 0009_chat_history.sql, before the code that
-- uses it is pushed (without it, guests' chats are not saved; students are not affected).
-- Running it again is safe.

alter table public.conversations
  add column if not exists guest_key text
    check (guest_key is null or guest_key ~ '^[A-Za-z0-9_-]{22,64}$');

create index if not exists conversations_user_guest_updated
  on public.conversations (user_id, guest_key, updated_at desc);

-- At most 500 chats per student, and per guest browser on the guest account
-- (PrepPath's CHAT_MAX_SAVED); delete one to start more.
create or replace function public.conversation_limit()
returns trigger
language plpgsql
set search_path = ''
as $$
begin
  if (select count(*) from public.conversations
      where user_id = new.user_id and guest_key is not distinct from new.guest_key) >= 500 then
    raise exception 'too many saved chats';
  end if;
  return new;
end;
$$;

-- The key is given when a chat is added and never changed, so a chat cannot move to
-- another guest (0009's update grant, title and messages only, is unchanged).
grant insert (course_code, title, messages, guest_key) on public.conversations to authenticated;
