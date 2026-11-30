/** The big button to the public catalogue (opac.html): on the sign-in screen and the Moon Studio dashboard. */
import { Library, ArrowLeft, ArrowRight } from 'lucide-react';
import { CATALOGUE_PATH } from '../utils/oneAccount';

export function GoToCatalogue({ isAr, className = '', note }: { isAr: boolean; className?: string; note?: string }) {
  const Arrow = isAr ? ArrowLeft : ArrowRight;
  return (
    <a
      href={CATALOGUE_PATH}
      dir={isAr ? 'rtl' : 'ltr'}
      lang={isAr ? 'ar' : 'en'}
      data-testid="go-to-catalogue"
      className={`group flex w-full items-center gap-4 rounded-2xl bg-slate-950 px-5 py-4 text-white no-underline shadow-[0_10px_30px_rgba(2,6,23,0.25)] transition hover:bg-slate-800 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-slate-950 min-h-[64px] ${className}`}
    >
      <span className="grid h-11 w-11 shrink-0 place-items-center rounded-xl bg-white/15">
        <Library className="h-6 w-6" aria-hidden="true" />
      </span>
      <span className="min-w-0 flex-1 text-start">
        <span className="block text-lg font-black leading-tight">{isAr ? 'اذهب إلى الفهرس' : 'Go to the catalogue'}</span>
        <span className="block text-[13px] font-medium text-white/75">{note || (isAr ? 'ابحث في كتب المكتبة' : 'Search the library’s books')}</span>
      </span>
      <Arrow className="h-5 w-5 shrink-0 transition group-hover:translate-x-0.5" aria-hidden="true" />
    </a>
  );
}
