-- One Moon account for the catalogue and Moon Studio (supabase/functions/server/oneAccountRoutes.tsx).
-- A reader account can be joined to a Moon Studio (staff) account: staff_username names it. The join is made only
-- when the person proves both (the same password, or signed in to both at once), so nobody reaches another
-- person's loans or reading history. A reader may also keep a small profile photo for the catalogue header
-- (the same 128 x 128 picture Moon Studio keeps; a joined account shows its Moon Studio photo).
-- Safe for existing rows: both columns start empty and nothing else changes.

alter table public.readers add column if not exists staff_username text;
alter table public.readers add column if not exists photo text;

do $$ begin
  alter table public.readers add constraint readers_photo_size check (photo is null or length(photo) <= 100000);
exception when duplicate_object then null; end $$;

create unique index if not exists readers_staff_username_idx on public.readers (lower(staff_username)) where staff_username is not null;
