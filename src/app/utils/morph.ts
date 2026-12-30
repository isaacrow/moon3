/**
 * Going from one of Moon's screens to another moves the way the OPAC does between a book and its author: the old screen
 * blurs away, the new one rises into focus, and the logo that was pressed (or the one at the top) glides to its place on
 * the next screen. The movement itself is in src/styles/travel.css. Browsers without it simply change the screen.
 */
import { flushSync } from 'react-dom';

const NAME = 'moon-logo';
let pressed: HTMLElement | null = null;
if (typeof document !== 'undefined') document.addEventListener('pointerdown', (e) => { pressed = (e.target as Element | null)?.closest?.('button, a, [role="menuitem"]') as HTMLElement | null; }, true);

type Vt = Document & { startViewTransition?: (f: () => void | Promise<void>) => { finished: Promise<void> } };
export const canMorph = () => typeof document !== 'undefined' && !!(document as Vt).startViewTransition && !matchMedia('(prefers-reduced-motion: reduce)').matches;

const onScreen = (el: HTMLElement | null | undefined) => {
  if (!el?.isConnected) return null;
  const r = el.getBoundingClientRect();
  return r.width > 0 && r.bottom > 0 && r.top < innerHeight ? el : null;
};
/** The logo of a card that is on the screen, or its icon: what glides. */
export const pictureOf = (el: HTMLElement | null | undefined) => onScreen(el?.querySelector<HTMLElement>('img') ?? el?.querySelector<HTMLElement>('svg'));
const logos = () => [...document.querySelectorAll<HTMLElement>('[data-moon-logo]')];
/** What stands on both screens (a record's cover, a section's icon, the light under the open section) carries `data-morph`, one name for one thing, and glides. */
const travellers = () => [...document.querySelectorAll<HTMLElement>('[data-morph]')].filter(onScreen);
const topLogo = () => onScreen(logos().find((l) => getComputedStyle(l).visibility !== 'hidden')) ?? null;

/** `change` puts the new screen on; `from` and `to` find the logo's place before and after it. */
export function morph(change: () => void, from?: () => HTMLElement | null, to?: () => HTMLElement | null): void {
  if (!canMorph()) { change(); return; }
  const named = new Set<HTMLElement>();
  // Two of one name on a page and the browser moves nothing, so only the one that glides keeps it.
  const only = (el: HTMLElement | null) => {
    for (const l of [...logos(), ...named]) { l.style.viewTransitionName = 'none'; named.add(l); }
    if (!el) return;
    named.add(el);
    // An element that eases every change still counts as hidden for a moment; the logo has to be seen at once.
    el.style.transition = 'none'; el.style.visibility = 'visible';
    el.style.viewTransitionName = NAME;
  };
  const things = () => {
    const seen = new Set<string>();
    for (const el of travellers()) {
      const name = el.dataset.morph!.replace(/[^\w-]/g, '_');
      if (seen.has(name)) continue;
      seen.add(name); named.add(el);
      el.style.viewTransitionName = name;
    }
  };
  const bar = () => !!onScreen(document.querySelector<HTMLElement>('[data-moon-bar]'));
  const hadBar = bar();
  const card = pressed;
  pressed = null;
  only((from ? from() : pictureOf(card)) ?? topLogo());
  things();
  const t = (document as Vt).startViewTransition!(async () => {
    flushSync(change);
    // A screen that is still being fetched is waited for, so that it is the screen that rises and not a spinner.
    for (let i = 0; i < 40 && document.querySelector('[data-screen-loading]'); i++) await new Promise((r) => setTimeout(r, 30));
    for (const l of named) l.style.visibility = '';
    only((to ? to() : null) ?? topLogo());
    things();
    // The same bar before and after stays still instead of fading into itself.
    document.documentElement.classList.toggle('moon-bar-stays', hadBar && bar());
  });
  t.finished.catch(() => {}).finally(() => {
    for (const l of named) { l.style.viewTransitionName = ''; l.style.visibility = ''; l.style.transition = ''; }
    document.documentElement.classList.remove('moon-bar-stays');
  });
}
