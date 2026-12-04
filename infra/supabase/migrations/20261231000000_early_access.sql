-- Early access sign-ups ("Coming Soon" mode).
-- Visitors never touch the table directly: the anon role can only call join_early_access(),
-- which validates input and silently ignores repeat sign-ups (no email enumeration).

create table if not exists public.early_access_signups (
  id          uuid primary key default gen_random_uuid(),
  name        text not null check (char_length(name) between 1 and 120),
  email       text not null unique
              check (email = lower(email) and char_length(email) <= 254 and email ~ '^[^@\s]+@[^@\s]+\.[^@\s]+$'),
  user_type   text not null check (user_type in ('user', 'lawyer')),
  created_at  timestamptz not null default now()
);

comment on table public.early_access_signups is 'Early access sign-ups: name, email and user type (user / lawyer).';

create index if not exists early_access_signups_created_at_idx on public.early_access_signups (created_at desc);

-- Locked down: RLS on with no policies, and no table privileges for API roles.
alter table public.early_access_signups enable row level security;
revoke all on table public.early_access_signups from anon, authenticated;

create or replace function public.join_early_access(p_name text, p_email text, p_user_type text)
returns void
language plpgsql
security definer
set search_path = ''
as $$
declare
  v_name  text := btrim(coalesce(p_name, ''));
  v_email text := lower(btrim(coalesce(p_email, '')));
  v_type  text := lower(btrim(coalesce(p_user_type, '')));
begin
  if char_length(v_name) not between 1 and 120 then
    raise exception 'Please enter your name (up to 120 characters).' using errcode = '22023';
  end if;
  if char_length(v_email) > 254 or v_email !~ '^[^@\s]+@[^@\s]+\.[^@\s]+$' then
    raise exception 'Please enter a valid email address.' using errcode = '22023';
  end if;
  if v_type not in ('user', 'lawyer') then
    raise exception 'User type must be "user" or "lawyer".' using errcode = '22023';
  end if;

  insert into public.early_access_signups (name, email, user_type)
  values (v_name, v_email, v_type)
  on conflict (email) do nothing;
end;
$$;

revoke all on function public.join_early_access(text, text, text) from public;
grant execute on function public.join_early_access(text, text, text) to anon, authenticated;
