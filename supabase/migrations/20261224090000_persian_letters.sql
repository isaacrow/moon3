-- "کتاب" typed on a Persian or Urdu keyboard looks like "كتاب" but uses other characters, so nothing matched.
-- moon_normalize now reads those letters as the Arabic ones, as supabase/functions/server/arabicLetters.tsx does:
-- ک ڪ → ك, ی ۍ ې → ي, ھ ہ ە ۀ ۂ → ه, ۃ → ه. Everything else is as it was. Stored titles and names are not changed.
create or replace function public.moon_normalize(t text)
returns text
language sql
immutable
parallel safe
as $$
  select btrim(regexp_replace(
    translate(
      regexp_replace(lower(coalesce(t, '')),
        '[' || chr(1611) || '-' || chr(1618) || chr(1648) || chr(1600) || ']', '', 'g'),
      'أإآٱىةؤئ' || chr(1705) || chr(1706) || chr(1740) || chr(1741) || chr(1744)
        || chr(1726) || chr(1729) || chr(1749) || chr(1728) || chr(1730) || chr(1731) || 'āīūēōḥṣḍṭẓḳġṯḏšḫʻʼ’ʿʾ''',
      'اااايهويككييي' || 'هههههه' || 'aiueohsdtzkgtdsh'),
    '\s+', ' ', 'g'))
$$;

-- The search columns are kept by Postgres and were written with the old rule. Only rows that hold one of these
-- letters need writing again; the triggers are off meanwhile, so no version, date or history entry changes.
do $$
declare
  letters constant text := '[' || chr(1705) || chr(1706) || chr(1740) || chr(1741) || chr(1744) || chr(1726) || chr(1729) || chr(1749) || chr(1728) || chr(1730) || chr(1731) || ']';
begin
  alter table public.records disable trigger user;
  update public.records set title = title where search_text ~ letters;
  alter table public.records enable trigger user;

  alter table public.record_versions disable trigger user;
  update public.record_versions set title = title where search_text ~ letters;
  alter table public.record_versions enable trigger user;

  alter table public.authorities disable trigger user;
  update public.authorities set label = label where search_text ~ letters or name_key ~ letters;
  alter table public.authorities enable trigger user;

  alter table public.manuscripts disable trigger user;
  update public.manuscripts set fields = fields where search_text ~ letters;
  alter table public.manuscripts enable trigger user;
end $$;
