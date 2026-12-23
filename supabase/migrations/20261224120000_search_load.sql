-- How much of the public search is robots (searchLoad.tsx): searches a day by door and kind of caller. Counts only;
-- no address, browser or search words. Kept 400 days, like the visit counts.

create table if not exists public.search_load (
  day date not null,
  door text not null check (door in ('catalogue', 'search', 'authorities', 'sparql')),
  caller text not null check (caller in ('browser', 'robot', 'unnamed')),
  searches integer not null default 0,
  fast integer not null default 0,
  long integer not null default 0,
  primary key (day, door, caller)
);
alter table public.search_load enable row level security;
revoke all on public.search_load from public, anon, authenticated;

create or replace function public.moon_count_searches(p_rows jsonb)
returns void
language plpgsql
set search_path = public
as $$
begin
  insert into search_load (day, door, caller, searches, fast, long)
  select r.day, r.door, r.caller, r.searches, r.fast, r.long
  from jsonb_to_recordset(p_rows) as r(day date, door text, caller text, searches integer, fast integer, long integer)
  on conflict (day, door, caller) do update set
    searches = search_load.searches + excluded.searches, fast = search_load.fast + excluded.fast, long = search_load.long + excluded.long;
  if random() < 0.01 then
    delete from search_load where day < current_date - 400;
  end if;
end
$$;

create or replace function public.moon_search_load(p_today date, p_days integer default 30)
returns jsonb
language sql
stable
set search_path = public
as $$
  select coalesce(jsonb_agg(to_jsonb(x) order by x.searches desc), '[]'::jsonb) from (
    select caller, door, sum(searches)::int as searches, sum(fast)::int as fast, sum(long)::int as long
    from search_load
    where day > p_today - greatest(1, least(coalesce(p_days, 30), 366)) and day <= p_today
    group by caller, door
  ) x
$$;

revoke all on function public.moon_count_searches(jsonb) from public, anon, authenticated;
revoke all on function public.moon_search_load(date, integer) from public, anon, authenticated;
