// App shell for the redesign foundation: the sticky header with the Twiggy
// wordmark and the current city, the desktop top nav, and the mobile bottom
// nav. The view switch itself stays in App.tsx; Shell only reports navigation
// intent through onNavigate. Legacy class names are kept so app.css keeps
// styling the frame while the page slices migrate each view.

import type { ReactNode } from 'react';
import { useMediaQuery } from '../utils/useMediaQuery';

export type View = 'chat' | 'browse' | 'menu' | 'orders' | 'profile';

export const NAV_ITEMS: { view: View; label: string }[] = [
  { view: 'chat', label: 'Chat' },
  { view: 'browse', label: 'Browse' },
  { view: 'orders', label: 'Orders' },
  { view: 'profile', label: 'Profile' },
];

export interface ShellProps {
  city: string | null;
  activeView: View;
  onNavigate: (view: View) => void;
  children: ReactNode;
  actions?: ReactNode;
}

function NavButtons({
  activeView,
  onNavigate,
}: {
  activeView: View;
  onNavigate: (view: View) => void;
}) {
  return (
    <>
      {NAV_ITEMS.map((item) => (
        <button
          key={item.view}
          type="button"
          className="nav-button"
          aria-current={activeView === item.view ? 'page' : undefined}
          onClick={() => onNavigate(item.view)}
        >
          {item.label}
        </button>
      ))}
    </>
  );
}

export function Shell({
  city,
  activeView,
  onNavigate,
  children,
  actions,
}: ShellProps) {
  const isMobile = useMediaQuery('(max-width: 767px)');
  return (
    <div className="app-shell">
      <header className="app-header">
        <span className="brand">
          <span className="brand-mark" aria-hidden="true">
            T
          </span>
          <span className="shell-wordmark text-[var(--brand-strong)]">
            Twiggy
          </span>
        </span>
        {isMobile ? null : (
          <nav className="nav" aria-label="Main">
            <NavButtons activeView={activeView} onNavigate={onNavigate} />
          </nav>
        )}
        <div className="header-context">
          {city ? <span className="hint shell-city">{city}</span> : null}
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
