-- 0035_course_reviews.sql
-- Course reviews: one Thumbs Up ('up') or Thumbs Down ('down') vote per buyer per course
-- (doc 01 epic E8: US-801, US-802, US-803; pick L-04).
--
-- Privacy (US-803, NFR-PRIV-04): there is NO free-text column, and nobody can read other
-- people's votes. Everyone (guests too) sees only the TOTALS, through course_review_counts().
--
-- A NEW migration on purpose: earlier migrations are already applied, so we never edit them.
-- Safe to run twice.

-- ---------------------------------------------------------------------------
-- 1) The table
-- ---------------------------------------------------------------------------
create table if not exists public.course_reviews (
  id         bigint generated always as identity primary key,
  -- Deleting a user (demo reset script) or a course also deletes their votes.
  user_id    uuid   not null references public.profiles (id) on delete cascade,
  course_id  bigint not null references public.courses (id)  on delete cascade,
  vote       text   not null check (vote in ('up', 'down')),
  created_at timestamptz not null default now(),
  updated_at timestamptz not null default now(),
  -- One vote per user per course (US-801 AC2). Its index also serves "my votes" lookups by user_id.
  constraint course_reviews_one_vote_per_user unique (user_id, course_id)
);

-- Counting votes per course reads by course_id (US-802), so index it.
create index if not exists course_reviews_course_id_idx on public.course_reviews (course_id);

-- Keep updated_at correct when a vote is changed (same helper as every other table, 0001).
drop trigger if exists course_reviews_set_updated_at on public.course_reviews;
create trigger course_reviews_set_updated_at
  before update on public.course_reviews
  for each row execute function public.set_updated_at();

-- ---------------------------------------------------------------------------
-- 2) "Did the CURRENT user buy this course?"
-- ---------------------------------------------------------------------------
-- SECURITY DEFINER so the security rules below can look at orders in one quick, indexed check.
-- It only ever answers for the caller (auth.uid()), so it reveals nothing about other users.
create or replace function public.owns_course(p_course_id bigint)
returns boolean
language sql
stable
security definer
set search_path = ''
as $$
  select exists (
    select 1
    from public.orders o
    join public.order_items oi on oi.order_id = o.id
    where o.user_id = (select auth.uid())
      and o.status = 'confirmed'      -- a cancelled order does not count (US-801 AC1)
      and oi.course_id = p_course_id
  );
$$;

-- Policies run as the caller, so signed-in users must be able to call it. Guests never vote.
revoke execute on function public.owns_course(bigint) from public, anon;
grant execute on function public.owns_course(bigint) to authenticated;

-- ---------------------------------------------------------------------------
-- 3) Public totals (US-802)
-- ---------------------------------------------------------------------------
-- Returns only numbers per course, never user ids, so guests can see counts but not voters.
-- SECURITY DEFINER because callers are not allowed to read the vote rows themselves.
-- Only published courses, and only votes from users who STILL own the course (a cancelled
-- order stops counting, US-802 AC2).
create or replace function public.course_review_counts(p_course_ids bigint[])
returns table (course_id bigint, up_count integer, down_count integer)
language sql
stable
security definer
set search_path = ''
as $$
  select
    c.id                                               as course_id,
    count(r.id) filter (where r.vote = 'up')::integer   as up_count,
    count(r.id) filter (where r.vote = 'down')::integer as down_count
  from public.courses c
  left join public.course_reviews r
    on r.course_id = c.id
   and exists (
     select 1
     from public.orders o
     join public.order_items oi on oi.order_id = o.id
     where o.user_id = r.user_id
       and o.status = 'confirmed'
       and oi.course_id = r.course_id
   )
  where c.id = any (p_course_ids)
    and c.is_published
  group by c.id;
$$;

revoke execute on function public.course_review_counts(bigint[]) from public;
grant execute on function public.course_review_counts(bigint[]) to anon, authenticated;

-- ---------------------------------------------------------------------------
-- 4) Privileges (what a role may touch at all)
-- ---------------------------------------------------------------------------
-- Supabase gives new tables full access by default; start from nothing (least privilege).
revoke all on public.course_reviews from anon, authenticated;

-- Guests get no table access at all: they read totals through course_review_counts().
-- Signed-in users may read, add and remove votes; the policies below limit them to their own.
grant select, delete on public.course_reviews to authenticated;
grant insert (user_id, course_id, vote) on public.course_reviews to authenticated;
-- Only the vote itself may change: a vote can never be moved to another user or course.
grant update (vote) on public.course_reviews to authenticated;

-- ---------------------------------------------------------------------------
-- 5) Row Level Security (which rows)
-- ---------------------------------------------------------------------------
alter table public.course_reviews enable row level security;

drop policy if exists course_reviews_select_own on public.course_reviews;
drop policy if exists course_reviews_insert_own_if_bought on public.course_reviews;
drop policy if exists course_reviews_update_own_if_bought on public.course_reviews;
drop policy if exists course_reviews_delete_own on public.course_reviews;

-- A signed-in user can read only their own votes, so nobody can see how others voted (US-803 AC2).
create policy course_reviews_select_own on public.course_reviews
  for select to authenticated
  using (user_id = (select auth.uid()));

-- A user can add a vote only for themselves and only for a course they bought (US-801 AC1, AC7).
create policy course_reviews_insert_own_if_bought on public.course_reviews
  for insert to authenticated
  with check (
    user_id = (select auth.uid())
    and public.owns_course(course_id)
  );

-- A user can change only their own vote, and only while they still own the course (US-801 AC3).
create policy course_reviews_update_own_if_bought on public.course_reviews
  for update to authenticated
  using (user_id = (select auth.uid()))
  with check (
    user_id = (select auth.uid())
    and public.owns_course(course_id)
  );

-- A user can remove their own vote, e.g. by clicking the selected thumb again (US-801 AC3).
create policy course_reviews_delete_own on public.course_reviews
  for delete to authenticated
  using (user_id = (select auth.uid()));
