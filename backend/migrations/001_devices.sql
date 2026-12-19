create extension if not exists pgcrypto;

create table if not exists public.devices (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  name text not null,
  secret_hash text not null,
  last_seen_at timestamptz
);

create index if not exists devices_user_id_idx on public.devices(user_id);

alter table public.devices enable row level security;
