-- X10 Investment Lab: Supabase-owned identity and per-user application data.
-- Market data, SSI ingestion, analytics and backtests remain on Azure.

begin;

create extension if not exists pgcrypto;

create table if not exists public.x10_profiles (
  user_id uuid primary key references auth.users(id) on delete cascade,
  username text unique,
  display_name text not null default '',
  avatar_url text not null default '',
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  constraint x10_profiles_username_format check (
    username is null or username ~ '^[a-z0-9_.-]{3,40}$'
  )
);

create table if not exists public.x10_watchlist (
  user_id uuid not null references auth.users(id) on delete cascade,
  ticker text not null,
  created_at timestamptz not null default now(),
  primary key (user_id, ticker),
  constraint x10_watchlist_ticker_format check (ticker ~ '^[A-Z0-9-]{1,24}$')
);

create table if not exists public.x10_preferences (
  user_id uuid primary key references auth.users(id) on delete cascade,
  daily_digest boolean not null default false,
  theme text not null default 'light',
  reduced_motion boolean not null default false,
  updated_at timestamptz not null default now(),
  constraint x10_preferences_theme check (theme in ('light', 'dark', 'system'))
);

create table if not exists public.x10_alert_rules (
  id bigint generated always as identity primary key,
  user_id uuid not null references auth.users(id) on delete cascade,
  ticker text not null,
  kind text not null,
  threshold double precision not null,
  enabled boolean not null default true,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  unique (user_id, ticker, kind),
  constraint x10_alert_rule_ticker_format check (ticker ~ '^[A-Z0-9-]{1,24}$'),
  constraint x10_alert_rule_threshold_finite check (
    threshold > '-Infinity'::double precision
    and threshold < 'Infinity'::double precision
  )
);

create table if not exists public.x10_alerts (
  id bigint generated always as identity primary key,
  user_id uuid not null references auth.users(id) on delete cascade,
  event_key text not null,
  ticker text not null,
  kind text not null,
  severity text not null,
  title text not null,
  body text not null,
  created_at timestamptz not null default now(),
  read_at timestamptz,
  unique (user_id, event_key),
  constraint x10_alert_severity check (severity in ('info', 'warning', 'critical'))
);

create table if not exists public.x10_paper_accounts (
  user_id uuid primary key references auth.users(id) on delete cascade,
  initial_cash numeric(20,2) not null default 1000000000,
  cash numeric(20,2) not null default 1000000000,
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  constraint x10_paper_initial_cash_positive check (initial_cash > 0),
  constraint x10_paper_cash_nonnegative check (cash >= 0)
);

create table if not exists public.x10_paper_positions (
  user_id uuid not null references auth.users(id) on delete cascade,
  ticker text not null,
  quantity bigint not null,
  average_price numeric(20,6) not null,
  updated_at timestamptz not null default now(),
  primary key (user_id, ticker),
  constraint x10_position_quantity_positive check (quantity > 0),
  constraint x10_position_average_price_positive check (average_price > 0),
  constraint x10_position_ticker_format check (ticker ~ '^[A-Z0-9-]{1,24}$')
);

create table if not exists public.x10_paper_trades (
  id bigint generated always as identity primary key,
  user_id uuid not null references auth.users(id) on delete cascade,
  ticker text not null,
  side text not null,
  quantity bigint not null,
  price numeric(20,6) not null,
  gross_value numeric(20,2) not null,
  fee numeric(20,2) not null default 0,
  price_source text not null,
  traded_at timestamptz not null default now(),
  constraint x10_trade_side check (side in ('BUY', 'SELL')),
  constraint x10_trade_quantity_positive check (quantity > 0),
  constraint x10_trade_price_positive check (price > 0),
  constraint x10_trade_ticker_format check (ticker ~ '^[A-Z0-9-]{1,24}$')
);

create table if not exists public.x10_research_history (
  id bigint generated always as identity primary key,
  user_id uuid not null references auth.users(id) on delete cascade,
  ticker text not null,
  question text not null,
  answer text not null,
  sources jsonb not null default '[]'::jsonb,
  created_at timestamptz not null default now(),
  constraint x10_research_ticker_format check (ticker ~ '^[A-Z0-9-]{1,24}$'),
  constraint x10_research_sources_array check (jsonb_typeof(sources) = 'array')
);

create table if not exists public.x10_api_keys (
  id uuid primary key default gen_random_uuid(),
  user_id uuid not null references auth.users(id) on delete cascade,
  name text not null,
  key_prefix text not null,
  key_hash text not null unique,
  scopes text[] not null default '{}',
  created_at timestamptz not null default now(),
  last_used_at timestamptz,
  revoked_at timestamptz,
  total_requests bigint not null default 0,
  constraint x10_api_key_no_raw_secret check (length(key_hash) >= 32)
);

create index if not exists x10_alerts_user_created_idx
  on public.x10_alerts (user_id, created_at desc);
create index if not exists x10_alert_rules_enabled_idx
  on public.x10_alert_rules (enabled, kind) where enabled;
create index if not exists x10_paper_trades_user_time_idx
  on public.x10_paper_trades (user_id, traded_at desc);
create index if not exists x10_research_user_time_idx
  on public.x10_research_history (user_id, created_at desc);
create index if not exists x10_api_keys_user_idx
  on public.x10_api_keys (user_id, created_at desc);

create or replace function public.x10_touch_updated_at()
returns trigger
language plpgsql
security invoker
set search_path = public
as $$
begin
  new.updated_at = now();
  return new;
end;
$$;

create or replace function public.x10_create_profile()
returns trigger
language plpgsql
security definer
set search_path = public
as $$
begin
  insert into public.x10_profiles (user_id, display_name, avatar_url)
  values (
    new.id,
    coalesce(new.raw_user_meta_data ->> 'full_name', new.raw_user_meta_data ->> 'name', ''),
    coalesce(new.raw_user_meta_data ->> 'avatar_url', new.raw_user_meta_data ->> 'picture', '')
  )
  on conflict (user_id) do nothing;

  insert into public.x10_preferences (user_id) values (new.id)
  on conflict (user_id) do nothing;

  insert into public.x10_paper_accounts (user_id) values (new.id)
  on conflict (user_id) do nothing;
  return new;
end;
$$;

drop trigger if exists x10_auth_user_created on auth.users;
create trigger x10_auth_user_created
after insert on auth.users
for each row execute function public.x10_create_profile();

drop trigger if exists x10_profiles_touch on public.x10_profiles;
create trigger x10_profiles_touch before update on public.x10_profiles
for each row execute function public.x10_touch_updated_at();
drop trigger if exists x10_preferences_touch on public.x10_preferences;
create trigger x10_preferences_touch before update on public.x10_preferences
for each row execute function public.x10_touch_updated_at();
drop trigger if exists x10_alert_rules_touch on public.x10_alert_rules;
create trigger x10_alert_rules_touch before update on public.x10_alert_rules
for each row execute function public.x10_touch_updated_at();
drop trigger if exists x10_paper_accounts_touch on public.x10_paper_accounts;
create trigger x10_paper_accounts_touch before update on public.x10_paper_accounts
for each row execute function public.x10_touch_updated_at();
drop trigger if exists x10_paper_positions_touch on public.x10_paper_positions;
create trigger x10_paper_positions_touch before update on public.x10_paper_positions
for each row execute function public.x10_touch_updated_at();

alter table public.x10_profiles enable row level security;
alter table public.x10_watchlist enable row level security;
alter table public.x10_preferences enable row level security;
alter table public.x10_alert_rules enable row level security;
alter table public.x10_alerts enable row level security;
alter table public.x10_paper_accounts enable row level security;
alter table public.x10_paper_positions enable row level security;
alter table public.x10_paper_trades enable row level security;
alter table public.x10_research_history enable row level security;
alter table public.x10_api_keys enable row level security;

-- Tables that a signed-in browser may manage directly. Financial ledger rows and
-- generated alerts remain backend-owned so a client cannot forge its history.
do $$
declare
  table_name text;
begin
  foreach table_name in array array[
    'x10_profiles', 'x10_watchlist', 'x10_preferences', 'x10_alert_rules'
  ] loop
    execute format('drop policy if exists x10_owner_select on public.%I', table_name);
    execute format(
      'create policy x10_owner_select on public.%I for select to authenticated using (auth.uid() = user_id)',
      table_name
    );
    execute format('drop policy if exists x10_owner_insert on public.%I', table_name);
    execute format(
      'create policy x10_owner_insert on public.%I for insert to authenticated with check (auth.uid() = user_id)',
      table_name
    );
    execute format('drop policy if exists x10_owner_update on public.%I', table_name);
    execute format(
      'create policy x10_owner_update on public.%I for update to authenticated using (auth.uid() = user_id) with check (auth.uid() = user_id)',
      table_name
    );
    execute format('drop policy if exists x10_owner_delete on public.%I', table_name);
    execute format(
      'create policy x10_owner_delete on public.%I for delete to authenticated using (auth.uid() = user_id)',
      table_name
    );
  end loop;
end;
$$;

-- Read-only owner access for rows written by the trusted Azure service.
do $$
declare
  table_name text;
begin
  foreach table_name in array array[
    'x10_paper_accounts', 'x10_paper_positions', 'x10_paper_trades',
    'x10_api_keys'
  ] loop
    execute format('drop policy if exists x10_owner_insert on public.%I', table_name);
    execute format('drop policy if exists x10_owner_update on public.%I', table_name);
    execute format('drop policy if exists x10_owner_delete on public.%I', table_name);
    execute format('drop policy if exists x10_owner_select on public.%I', table_name);
    execute format(
      'create policy x10_owner_select on public.%I for select to authenticated using (auth.uid() = user_id)',
      table_name
    );
  end loop;
end;
$$;

drop policy if exists x10_owner_select on public.x10_alerts;
drop policy if exists x10_owner_insert on public.x10_alerts;
drop policy if exists x10_owner_delete on public.x10_alerts;
create policy x10_owner_select on public.x10_alerts
for select to authenticated using (auth.uid() = user_id);
drop policy if exists x10_owner_update on public.x10_alerts;
create policy x10_owner_update on public.x10_alerts
for update to authenticated
using (auth.uid() = user_id)
with check (auth.uid() = user_id);

drop policy if exists x10_owner_select on public.x10_research_history;
drop policy if exists x10_owner_insert on public.x10_research_history;
drop policy if exists x10_owner_update on public.x10_research_history;
create policy x10_owner_select on public.x10_research_history
for select to authenticated using (auth.uid() = user_id);
drop policy if exists x10_owner_delete on public.x10_research_history;
create policy x10_owner_delete on public.x10_research_history
for delete to authenticated using (auth.uid() = user_id);

-- Never change privileges for unrelated public tables in a shared Supabase project.
revoke all on
  public.x10_profiles,
  public.x10_watchlist,
  public.x10_preferences,
  public.x10_alert_rules,
  public.x10_alerts,
  public.x10_paper_accounts,
  public.x10_paper_positions,
  public.x10_paper_trades,
  public.x10_research_history,
  public.x10_api_keys
from anon;
revoke all on
  public.x10_profiles,
  public.x10_watchlist,
  public.x10_preferences,
  public.x10_alert_rules,
  public.x10_alerts,
  public.x10_paper_accounts,
  public.x10_paper_positions,
  public.x10_paper_trades,
  public.x10_research_history,
  public.x10_api_keys
from authenticated;
grant usage on schema public to authenticated;
grant select, insert, update, delete on
  public.x10_profiles,
  public.x10_watchlist,
  public.x10_preferences,
  public.x10_alert_rules
to authenticated;
grant select, update on public.x10_alerts to authenticated;
grant select on
  public.x10_paper_accounts,
  public.x10_paper_positions,
  public.x10_paper_trades,
  public.x10_api_keys
to authenticated;
grant select, delete on public.x10_research_history to authenticated;
grant usage, select on sequence public.x10_alert_rules_id_seq to authenticated;

comment on table public.x10_profiles is 'Supabase-authenticated X10 user profile.';
comment on table public.x10_watchlist is 'User-owned stock watchlist protected by RLS.';
comment on table public.x10_paper_trades is 'Simulation-only trades; never routes real orders.';
comment on table public.x10_api_keys is 'Hashed X10 Open API credentials; raw keys are never stored.';

commit;
