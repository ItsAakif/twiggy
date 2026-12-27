// App shell for the redesign topbar: the sticky header with the brand mark
// and wordmark on the left, the pill nav, the profile pills and the actions
// slot on the right, and the mobile bottom nav. The view switch itself stays
// in App.tsx; Shell only reports navigation intent through onNavigate.
// Legacy app.css rules are unlayered and beat Tailwind utilities, so the
// reworked header drops the legacy header classes from its markup; the rules
// themselves stay in app.css for the views that still reference them.

import type { ReactNode } from 'react';
import { dietLabel } from '../utils/format';
import { formatInr } from '../utils/money';
import { useMediaQuery } from '../utils/useMediaQuery';
import { LogoMark, Wordmark } from './brand';
import { cn } from './primitives/utils';

export type View = 'chat' | 'browse' | 'menu' | 'orders' | 'profile';

export const NAV_ITEMS: { view: View; label: string }[] = [
  { view: 'chat', label: 'Chat' },
  { view: 'browse', label: 'Browse' },
  { view: 'orders', label: 'Orders' },
  { view: 'profile', label: 'Profile' },
];

// Additive profile summary for the header pills. Every field is nullable: a
// pill renders only when its field is non-null.
export interface ShellProfile {
  diet: string | null;
  city: string | null;
  budget: number | null;
}

export interface ShellProps {
  city: string | null;
  activeView: View;
  onNavigate: (view: View) => void;
  children: ReactNode;
  actions?: ReactNode;
  profile?: ShellProfile | null;
}

interface NavProps {
  activeView: View;
  onNavigate: (view: View) => void;
}

// Header pill nav, Tailwind utilities only. The active state carries a border,
// a tint fill, and a bold weight on top of the color change, so the current
// view is never signaled by color alone.
function NavPills({ activeView, onNavigate }: NavProps) {
  return (
    <>
      {NAV_ITEMS.map((item) => {
        const active = activeView === item.view;
        return (
          <button
            key={item.view}
            type="button"
            aria-current={active ? 'page' : undefined}
            onClick={() => onNavigate(item.view)}
            className={cn(
              [
                'inline-flex min-h-11 items-center rounded-[var(--radius-full)]',
                'border px-4 text-sm font-medium transition-colors',
                'focus-visible:outline-2 focus-visible:outline-[var(--brand-strong)]',
              ].join(' '),
              active
                ? [
                    'border-[var(--brand-strong)]',
                    'bg-[var(--color-surface-brand-tint)]',
                    'font-bold text-[var(--brand-strong)]',
                  ].join(' ')
                : [
                    'border-transparent text-[var(--text-muted)]',
                    'hover:bg-[var(--surface-muted)]',
                  ].join(' '),
            )}
          >
            {item.label}
          </button>
        );
      })}
    </>
  );
}

// Mobile bottom nav: keeps the legacy classes so app.css keeps styling it,
// with min-h-11 making the 44px target explicit in the markup as well.
function NavButtons({ activeView, onNavigate }: NavProps) {
  return (
    <>
      {NAV_ITEMS.map((item) => (
        <button
          key={item.view}
          type="button"
          className="nav-button min-h-11"
          aria-current={activeView === item.view ? 'page' : undefined}
          onClick={() => onNavigate(item.view)}
        >
          {item.label}
        </button>
      ))}
    </>
  );
}

const PILL_CLASS = [
  'shell-pill inline-flex items-center rounded-[var(--radius-full)] border',
  'border-[var(--color-border)] bg-[var(--surface-muted)] px-3 py-1',
  'text-xs font-medium text-[var(--text)]',
].join(' ');

// Profile pills: one pill per non-null field, the diet via dietLabel and the
// budget via formatInr. Null fields render nothing, so "null" and "undefined"
// never reach the screen.
function ProfilePills({ profile }: { profile: ShellProfile }) {
  const hasAny =
    Boolean(profile.diet) || Boolean(profile.city) || profile.budget != null;
  if (!hasAny) {
    return null;
  }
  return (
    <div
      className="shell-pills flex items-center gap-2"
      role="group"
      aria-label="Profile summary"
    >
      {profile.diet ? (
        <span className={PILL_CLASS}>{dietLabel(profile.diet)}</span>
      ) : null}
      {profile.city ? (
        <span className={PILL_CLASS}>{profile.city}</span>
      ) : null}
      {profile.budget != null ? (
        <span className={PILL_CLASS}>{formatInr(profile.budget)}</span>
      ) : null}
    </div>
  );
}

// The right-side profile cluster. When a profile is provided its pills are
// the single source of truth and the standalone city label stays hidden, so
// the city never renders twice. Without a profile the city prop keeps working
// as before. The whole cluster collapses on mobile to keep the header slim.
function ProfileArea({
  isMobile,
  profile,
  city,
}: {
  isMobile: boolean;
  profile: ShellProfile | null;
  city: string | null;
}) {
  if (isMobile) {
    return null;
  }
  if (profile) {
    return <ProfilePills profile={profile} />;
  }
  if (city) {
    return (
      <span className="shell-city text-sm text-[var(--text-muted)]">{city}</span>
    );
  }
  return null;
}

export function Shell({
  city,
  activeView,
  onNavigate,
  children,
  actions,
  profile = null,
}: ShellProps) {
  const isMobile = useMediaQuery('(max-width: 767px)');
  return (
    <div className="app-shell">
      <header
        className={[
          'sticky top-0 z-10 flex min-h-14 items-center gap-3 px-4',
          'border-b border-[var(--color-border)] bg-[var(--surface)]',
        ].join(' ')}
      >
        <div className="flex items-center gap-2">
          <LogoMark size={isMobile ? 32 : 36} title="Twiggy" />
          {isMobile ? null : (
            <Wordmark withGenie={activeView === 'chat'} className="text-xl" />
          )}
        </div>
        {isMobile ? null : (
          <nav className="flex items-center gap-1" aria-label="Main">
            <NavPills activeView={activeView} onNavigate={onNavigate} />
          </nav>
        )}
        <div className="ml-auto flex items-center gap-2">
          <ProfileArea isMobile={isMobile} profile={profile} city={city} />
          {actions}
        </div>
      </header>
      {children}
      {isMobile ? (
        <nav className="bottom-nav" aria-label="Main">
          <NavButtons activeView={activeView} onNavigate={onNavigate} />
        </nav>
      ) : null}
    </div>
  );
}
