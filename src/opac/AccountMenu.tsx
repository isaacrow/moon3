/**
 * The catalogue header when someone is signed in: their photo (initials in a circle when none) and their ID, and
 * a menu: my account, my loans and holds, my list, Moon Studio (staff only), sign out.
 * The ID is the library card (borrower) number when the library has linked a card, else the Moon Studio username
 * (src/app/utils/oneAccount.ts accountId).
 */
import { useEffect, useRef, useState } from 'react';
import { User, BookOpen, Bookmark, PenLine, LogOut, ChevronDown } from 'lucide-react';
import { t } from './i18n';
import { signOut, type ReaderMe } from './readerAccount';
import { accountId, initials, isStaffRole, keptStaff, STUDIO_PATH } from '../app/utils/oneAccount';

export function Avatar({ name, photo, size = 34 }: { name: string; photo?: string | null; size?: number }) {
  return photo
    ? <img className="acct-avatar" src={photo} alt="" width={size} height={size} style={{ width: size, height: size }} />
    : <span className="acct-avatar acct-initials" aria-hidden="true" style={{ width: size, height: size, fontSize: Math.round(size * 0.4) }}>{initials(name)}</span>;
}

/** "Card 10442" / "isaac", in the reader's language. */
export function idText(id: ReturnType<typeof accountId>): string {
  if (!id) return '';
  return id.kind === 'card' ? t(`بطاقة ${id.value}`, `Card ${id.value}`) : id.value;
}

export function AccountMenu({ me, onAccount, onLoans, onSaved }: {
  me: ReaderMe; onAccount: () => void; onLoans: () => void; onSaved: () => void;
}) {
  const [open, setOpen] = useState(false);
  const box = useRef<HTMLDivElement>(null);
  const staff = keptStaff();
  const id = accountId(me.libraries, me.reader.staffUsername || staff?.username);
  const name = me.reader.name || staff?.username || '';
  useEffect(() => {
    if (!open) return;
    const away = (e: MouseEvent) => { if (box.current && !box.current.contains(e.target as Node)) setOpen(false); };
    const esc = (e: KeyboardEvent) => { if (e.key === 'Escape') setOpen(false); };
    document.addEventListener('mousedown', away);
    document.addEventListener('keydown', esc);
    return () => { document.removeEventListener('mousedown', away); document.removeEventListener('keydown', esc); };
  }, [open]);
  const pick = (fn: () => void) => () => { setOpen(false); fn(); };
  const label = t(`حسابك: ${name}${id ? `، ${idText(id)}` : ''}`, `Your account: ${name}${id ? `, ${idText(id)}` : ''}`);
  return (
    <div className="acct" ref={box}>
      <button className="acct-btn" onClick={() => setOpen((o) => !o)} aria-haspopup="menu" aria-expanded={open} aria-label={label}>
        <Avatar name={name} photo={me.reader.photo} />
        {/* On a phone only the number (or username) shows; the word "Card" is in the menu and the label. */}
        <span className="acct-id" dir="auto">{id?.kind === 'card' && <span className="acct-id-word">{t('بطاقة ', 'Card ')}</span>}{id ? id.value : name}</span>
        <ChevronDown size={14} aria-hidden="true" className="acct-caret" />
      </button>
      {open && (
        <div className="acct-menu glass" role="menu">
          <div className="acct-who">
            <Avatar name={name} photo={me.reader.photo} size={44} />
            <div style={{ minWidth: 0 }}>
              <b dir="auto">{name}</b>
              {id && <span className="muted" dir="auto">{id.kind === 'card' ? idText(id) : t(`اسم المستخدم: ${id.value}`, `Username: ${id.value}`)}</span>}
            </div>
          </div>
          <button role="menuitem" onClick={pick(onAccount)}><User size={16} />{t('حسابي', 'My account')}</button>
          <button role="menuitem" onClick={pick(onLoans)}><BookOpen size={16} />{t('إعاراتي وحجوزاتي', 'My loans and holds')}</button>
          <button role="menuitem" onClick={pick(onSaved)}><Bookmark size={16} />{t('قائمتي', 'My list')}</button>
          {staff && isStaffRole(staff.role) && (
            <a role="menuitem" href={STUDIO_PATH}><PenLine size={16} />{t('افتح محرر Moon', 'Open the Moon editor')}</a>
          )}
          <button role="menuitem" onClick={pick(() => { signOut(); })}><LogOut size={16} />{t('خروج', 'Sign out')}</button>
        </div>
      )}
    </div>
  );
}
