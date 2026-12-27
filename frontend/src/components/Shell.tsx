// App shell for the sidebar layout: on desktop a left sidebar carries the
// brand mark and wordmark, the vertical pill nav, the profile pills, an
// optional footer slot (the usage meter) and the actions slot at the bottom;
// the view content and the cart panel live to its right. Below the md
// breakpoint the sidebar is replaced by the slim topbar (mark plus actions)
// and the mobile bottom nav, exactly as before. The view switch itself stays
// in App.tsx; Shell only reports navigation intent through onNavigate.
// Legacy app.css rules are unlayered and beat Tailwind utilities, so the
// reworked frame drops the legacy header classes from its markup; the rules
// themselves stay in app.css for the views that still reference them.

import { useState, type ReactNode } from 'react';
import { dietLabel } from '../utils/format';
import { formatInr } from '../utils/money';
import { useMediaQuery } from '../utils/useMediaQuery';
import { LogoMark, Wordmark } from './brand';
import { cn } from './primitives/utils';
import { Glass } from 'glisse';
import { ResizeHandle, storedWidth, storeWidth } from './ResizeHandle';

const SIDEBAR_WIDTH_KEY = 'twiggy.sidebarWidth';
const SIDEBAR_MIN = 200;
const SIDEBAR_MAX = 360;
const SIDEBAR_DEFAULT = 240;

export type View = 'chat' | 'browse' | 'menu' | 'orders' | 'profile';

export const NAV_ITEMS: { view: View; label: string }[] = [
  { view: 'chat', label: 'Chat' },
  { view: 'browse', label: 'Browse' },
  { view: 'orders', label: 'Orders' },
  { view: 'profile', label: 'Profile' },
];

// Additive profile summary for the sidebar pills. Every field is nullable: a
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
  /** Persona label of a one-click practice account, shown as a pill. */
  demoName?: string | null;
  /** Extra slot directly under the nav pills (e.g. the status page link). */
  navExtra?: ReactNode;
  // Optional sidebar bottom slot, rendered above the actions on desktop only.
  footer?: ReactNode;
}

interface NavProps {
  activeView: View;
  onNavigate: (view: View) => void;
}

// Sidebar pill nav, Tailwind utilities only, one full-width row per view. The
// active state carries a border, a tint fill, and a bold weight on top of the
// color change, so the current view is never signaled by color alone.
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
                'flex min-h-11 w-full items-center justify-start',
                'rounded-[var(--radius-full)] border px-4 text-sm font-medium',
                'transition-colors',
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
      className="shell-pills flex flex-wrap items-center gap-2"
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

// The sidebar profile cluster. When a profile is provided its pills are the
// single source of truth and the standalone city label stays hidden, so the
// city never renders twice. Without a profile the city prop keeps working as
// before. The cluster only exists on desktop; mobile renders no profile area.
function ProfileArea({
  profile,
  city,
  demoName = null,
}: {
  profile: ShellProfile | null;
  city: string | null;
  demoName?: string | null;
}) {
  if (profile) {
    return (
      <div className="flex flex-col items-start gap-2">
        {demoName ? (
          <span className={PILL_CLASS} data-testid="demo-pill">
            {demoName} (demo)
          </span>
        ) : null}
        <ProfilePills profile={profile} />
      </div>
    );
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
  demoName = null,
  navExtra = null,
  footer = null,
}: ShellProps) {
  const isMobile = useMediaQuery('(max-width: 767px)');
  const [sidebarWidth, setSidebarWidth] = useState(() =>
    storedWidth(SIDEBAR_WIDTH_KEY, SIDEBAR_DEFAULT, SIDEBAR_MIN, SIDEBAR_MAX),
  );
  return (
    <div className="app-shell">
      {isMobile ? (
        <header
          className={[
            'sticky top-0 z-10 flex min-h-14 items-center gap-3 px-4',
            'border-b border-[var(--color-border)] bg-[var(--surface)]',
          ].join(' ')}
        >
          <LogoMark size={32} title="Twiggy" />
          <div className="ml-auto flex items-center gap-2">{actions}</div>
        </header>
      ) : null}
      <div className="flex min-h-0 flex-1">
        {isMobile ? null : (
          <aside
            style={{ width: sidebarWidth }}
            className={[
              'sticky top-0 flex h-screen shrink-0 flex-col gap-4',
              'overflow-y-auto border-r border-[var(--color-border)]',
              'p-4 relative isolate',
            ].join(' ')}
          >
            <ResizeHandle
              value={sidebarWidth}
              min={SIDEBAR_MIN}
              max={SIDEBAR_MAX}
              onChange={setSidebarWidth}
              onCommit={(next) => storeWidth(SIDEBAR_WIDTH_KEY, next)}
              label="Resize sidebar"
              className="-right-1"
            />
            <div
              className={[
                'flex items-center gap-2 px-1 pb-4',
                'border-b border-[var(--color-border)]',
              ].join(' ')}
            >
              <LogoMark size={32} title="Twiggy" />
              <Wordmark withGenie={activeView === 'chat'} className="text-lg" />
            </div>
            <nav className="flex flex-col gap-1" aria-label="Main">
              <NavPills activeView={activeView} onNavigate={onNavigate} />
            </nav>
            {navExtra}
            <ProfileArea profile={profile} city={city} demoName={demoName} />
            <div className="mt-auto flex flex-col gap-3">
              {footer}
              {actions}
            </div>
            <Glass
              variant="regular"
              aria-hidden="true"
              className="pointer-events-none absolute inset-0 -z-10"
            />
          </aside>
        )}
        <div className="flex min-w-0 flex-1 flex-col">{children}</div>
      </div>
      {isMobile ? (
        <nav className="bottom-nav" aria-label="Main">
          <NavButtons activeView={activeView} onNavigate={onNavigate} />
        </nav>
      ) : null}
    </div>
  );
}
