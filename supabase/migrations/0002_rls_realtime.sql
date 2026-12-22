-- Row-level security, realtime and extras for Supabase.
-- The FastAPI backend connects with the service role (bypasses RLS) and is the only writer.
-- The web app may read a few tables directly with the anon key + the user's JWT; these
-- policies limit that to the user's own rows and the parties / windows they joined.

create extension if not exists vector;          -- pgvector, for dish embeddings
create extension if not exists pgcrypto;

-- pgvector column for dish embeddings (SASRec item vectors, 64 dims); the ORM keeps a JSON copy
alter table dishes add column if not exists embedding_vec vector(64);
create index if not exists dishes_embedding_idx on dishes using hnsw (embedding_vec vector_cosine_ops);

-- helper: our users.id for the signed-in Supabase user
create or replace function public.me() returns text language sql stable security definer
set search_path = public as $$
  select id from public.users where auth_user_id = auth.uid()::text
$$;

do $$
declare t text;
begin
  foreach t in array array['users','budieee_chats','hostels','zones','restaurants','dishes','orders_history','parties','party_members',
    'suggestions','windows','window_members','window_orders','leftover_forecasts','flash_deals','deal_claims','deal_alerts',
    'feed_events','badges','user_badges','window_suggestions','food_saved','payments','mcp_cache','oauth_states','kv','model_runs']
  loop
    execute format('alter table public.%I enable row level security', t);
  end loop;
end $$;

-- public catalogue data: readable by any signed-in user
create policy "read catalogue" on hostels for select to authenticated using (true);
create policy "read zones" on zones for select to authenticated using (true);
create policy "read restaurants" on restaurants for select to authenticated using (true);
create policy "read dishes" on dishes for select to authenticated using (true);
create policy "read badges" on badges for select to authenticated using (true);
create policy "read live deals" on flash_deals for select to authenticated using (status in ('live','closed'));
create policy "read windows" on windows for select to authenticated using (true);
create policy "read leaderboard" on food_saved for select to authenticated using (true);
create policy "read feed" on feed_events for select to authenticated using (true);
create policy "read suggestions" on window_suggestions for select to authenticated using (true);

-- own rows only
create policy "own profile" on users for select to authenticated using (id = public.me());
create policy "own history" on orders_history for select to authenticated using (user_id = public.me());
create policy "own suggestions" on suggestions for select to authenticated using (user_id = public.me());
create policy "own badges" on user_badges for select to authenticated using (user_id = public.me());
create policy "own payments" on payments for select to authenticated using (user_id = public.me());
create policy "own claims" on deal_claims for select to authenticated using (user_id = public.me());
create policy "own alerts" on deal_alerts for select to authenticated using (user_id = public.me());
create policy "own window orders" on window_orders for select to authenticated using (user_id = public.me());

-- parties and windows the user joined (security definer helpers avoid recursive policies)
create or replace function public.my_party_ids() returns setof text language sql stable security definer
set search_path = public as $$
  select party_id from party_members where user_id = public.me()
  union select id from parties where host_id = public.me()
$$;
create or replace function public.my_window_ids() returns setof text language sql stable security definer
set search_path = public as $$
  select window_id from window_members where user_id = public.me()
$$;
create policy "joined parties" on parties for select to authenticated using (id in (select public.my_party_ids()));
create policy "party members of joined parties" on party_members for select to authenticated
  using (party_id in (select public.my_party_ids()));
create policy "members of joined windows" on window_members for select to authenticated
  using (window_id in (select public.my_window_ids()));

-- forecasts, caches, OAuth state, KV and model runs: service role only (no policy = no access)

-- Realtime: the backend broadcasts on channels party:{id}, window:{id}, deal:{id}, zone:{id}:feed,
-- user:{id} through the Realtime broadcast REST API. Postgres-changes on these tables are a fallback:
alter publication supabase_realtime add table party_members, windows, flash_deals, feed_events, food_saved;
