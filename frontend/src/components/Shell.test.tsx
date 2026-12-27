// @vitest-environment jsdom
/* Shell contract tests for the sidebar layout: on desktop the brand mark and
   wordmark, the vertical pill nav, the profile pills, the footer slot and the
   actions slot live in the sidebar aside; below md the slim topbar (mark plus
   actions) and the mobile bottom nav take over, exactly as before. The nav
   callback, children placement and aria-current contract are unchanged. */

import { act, type ReactNode } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { Shell, type View } from './Shell';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

function stubMatchMedia(mobile: boolean): void {
  window.matchMedia = vi.fn().mockImplementation((query: string) => ({
    matches: mobile,
    media: query,
    onchange: null,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
    addListener: vi.fn(),
    removeListener: vi.fn(),
    dispatchEvent: vi.fn(),
  })) as unknown as typeof window.matchMedia;
}

let container: HTMLDivElement;
let root: Root;

beforeEach(() => {
  container = document.createElement('div');
  document.body.appendChild(container);
  root = createRoot(container);
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
});

interface RenderOptions {
  city?: string | null;
  activeView?: View;
  onNavigate?: (view: View) => void;
  profile?: { diet: string | null; city: string | null; budget: number | null } | null;
  demoName?: string | null;
  actions?: ReactNode;
  footer?: ReactNode;
}

function renderShell(options: RenderOptions = {}): void {
  const {
    city = 'Delhi',
    activeView = 'chat',
    onNavigate = () => {},
    profile,
    demoName,
    actions,
    footer,
  } = options;
  act(() => {
    root.render(
      <Shell
        city={city}
        activeView={activeView}
        onNavigate={onNavigate}
        profile={profile}
        demoName={demoName}
        actions={actions}
        footer={footer}
      >
        <p>child content</p>
      </Shell>,
    );
  });
}

function navButton(label: string): HTMLButtonElement {
  const button = Array.from(container.querySelectorAll('button')).find(
    (candidate) => candidate.textContent === label,
  );
  if (!button) {
    throw new Error(`nav button not found: ${label}`);
  }
  return button;
}

function click(element: Element): void {
  act(() => {
    element.dispatchEvent(new MouseEvent('click', { bubbles: true }));
  });
}

function pillTexts(): (string | null)[] {
  return Array.from(container.querySelectorAll('.shell-pill')).map(
    (pill) => pill.textContent,
  );
}

describe('Shell sidebar', () => {
  it('renders the logo mark and the wordmark in the strong brand color', () => {
    stubMatchMedia(false);
    renderShell();
    const aside = container.querySelector('aside');
    const mark = aside?.querySelector('svg');
    expect(mark).not.toBeNull();
    expect(mark?.getAttribute('aria-label')).toBe('Twiggy');
    expect(aside?.querySelector('.brand-mark')).toBeNull();
    const wordmark = Array.from(aside?.querySelectorAll('span') ?? []).find(
      (span) => span.textContent === 'Twiggy',
    );
    expect(wordmark).toBeDefined();
    expect(wordmark?.getAttribute('style')).toContain('var(--brand-strong)');
    expect(wordmark?.getAttribute('style')).not.toContain('#FC8019');
    expect(wordmark?.parentElement?.className).toContain('text-lg');
  });

  it('shows the Genie accent only on the chat view', () => {
    stubMatchMedia(false);
    renderShell({ activeView: 'chat' });
    expect(container.querySelector('aside')?.textContent).toContain('Genie');
    renderShell({ activeView: 'orders' });
    expect(container.querySelector('aside')?.textContent).not.toContain('Genie');
  });

  it('renders the city label when a city is provided', () => {
    stubMatchMedia(false);
    renderShell({ city: 'Delhi' });
    expect(container.querySelector('.shell-city')?.textContent).toBe('Delhi');
  });

  it('renders no city element when the city is null', () => {
    stubMatchMedia(false);
    renderShell({ city: null });
    expect(container.querySelector('.shell-city')).toBeNull();
  });

  it('renders the actions slot inside the sidebar', () => {
    stubMatchMedia(false);
    renderShell({ actions: <button type="button">Log out</button> });
    expect(container.querySelector('aside')?.textContent).toContain('Log out');
  });

  it('separates the logo section with a divider line', () => {
    stubMatchMedia(false);
    renderShell();
    const aside = container.querySelector('aside');
    const logoRow = Array.from(aside?.children ?? []).find(
      (el) => el.getAttribute('role') !== 'separator',
    );
    expect(logoRow?.className).toContain('border-b');
  });

  it('renders the footer slot inside the sidebar on desktop', () => {
    stubMatchMedia(false);
    renderShell({ footer: <p>usage meter</p> });
    expect(container.querySelector('aside')?.textContent).toContain('usage meter');
  });

  it('does not render the sidebar or the footer on mobile', () => {
    stubMatchMedia(true);
    renderShell({ footer: <p>usage meter</p> });
    expect(container.querySelector('aside')).toBeNull();
    expect(container.textContent).not.toContain('usage meter');
  });

  it('sizes the sidebar from state and offers a resize separator on desktop', () => {
    stubMatchMedia(false);
    renderShell();
    const aside = container.querySelector('aside') as HTMLElement;
    expect(aside.style.width).toBe('240px');
    const handle = aside.querySelector('[role="separator"]');
    expect(handle).not.toBeNull();
    expect(handle?.getAttribute('aria-label')).toBe('Resize sidebar');
    expect(handle?.getAttribute('aria-valuenow')).toBe('240');
    expect(handle?.getAttribute('aria-valuemin')).toBe('200');
    expect(handle?.getAttribute('aria-valuemax')).toBe('360');
  });

  it('restores a persisted sidebar width within bounds', () => {
    window.localStorage.setItem('twiggy.sidebarWidth', '300');
    stubMatchMedia(false);
    renderShell();
    const aside = container.querySelector('aside') as HTMLElement;
    expect(aside.style.width).toBe('300px');
    window.localStorage.removeItem('twiggy.sidebarWidth');
  });

  it('renders no resize separator on mobile', () => {
    stubMatchMedia(true);
    renderShell();
    expect(container.querySelector('[role="separator"]')).toBeNull();
  });
});

describe('Shell navigation', () => {
  it('renders all four views as pill buttons in the sidebar nav', () => {
    stubMatchMedia(false);
    renderShell();
    expect(container.querySelector('aside nav')).not.toBeNull();
    for (const label of ['Chat', 'Browse', 'Orders', 'Profile']) {
      const button = navButton(label);
      expect(button.className).toContain('rounded-[var(--radius-full)]');
      expect(button.className).toContain('min-h-11');
    }
  });

  it('marks the active view with aria-current', () => {
    stubMatchMedia(false);
    renderShell({ activeView: 'orders' });
    expect(navButton('Orders').getAttribute('aria-current')).toBe('page');
    expect(navButton('Chat').getAttribute('aria-current')).toBeNull();
  });

  it('calls onNavigate with the view when a nav item is clicked', () => {
    stubMatchMedia(false);
    const visited: View[] = [];
    renderShell({ onNavigate: (view) => visited.push(view) });
    click(navButton('Browse'));
    expect(visited).toEqual(['browse']);
  });

  it('renders children next to the sidebar', () => {
    stubMatchMedia(false);
    renderShell();
    expect(container.textContent).toContain('child content');
  });
});

describe('Shell profile pills', () => {
  it('renders diet, city, and budget pills for a complete profile', () => {
    stubMatchMedia(false);
    renderShell({ profile: { diet: 'veg', city: 'Delhi', budget: 500 } });
    expect(pillTexts()).toEqual(['Veg', 'Delhi', '₹500']);
    expect(container.querySelector('.shell-city')).toBeNull();
  });

  it('renders no pills when the profile is null and keeps the city label', () => {
    stubMatchMedia(false);
    renderShell({ profile: null, city: 'Delhi' });
    expect(container.querySelectorAll('.shell-pill')).toHaveLength(0);
    expect(container.querySelector('.shell-city')?.textContent).toBe('Delhi');
  });

  it('renders only the available pills for a partial profile', () => {
    stubMatchMedia(false);
    renderShell({ profile: { diet: null, city: 'Mumbai', budget: null } });
    expect(pillTexts()).toEqual(['Mumbai']);
    const aside = container.querySelector('aside');
    expect(aside?.textContent).not.toContain('null');
    expect(aside?.textContent).not.toContain('undefined');
  });

  it('renders no pills container when every profile field is null', () => {
    stubMatchMedia(false);
    renderShell({ profile: { diet: null, city: null, budget: null } });
    expect(container.querySelector('.shell-pills')).toBeNull();
    expect(container.querySelector('.shell-city')).toBeNull();
  });

  it('renders a zero budget as a pill instead of dropping it', () => {
    stubMatchMedia(false);
    renderShell({ profile: { diet: null, city: null, budget: 0 } });
    expect(pillTexts()).toEqual(['₹0']);
  });
});

describe('Shell responsive nav', () => {
  it('renders the sidebar on desktop, no topbar and no bottom nav', () => {
    stubMatchMedia(false);
    renderShell();
    expect(container.querySelector('aside nav')).not.toBeNull();
    expect(container.querySelector('header')).toBeNull();
    expect(container.querySelector('.bottom-nav')).toBeNull();
  });

  it('renders the bottom nav on mobile and no sidebar', () => {
    stubMatchMedia(true);
    const visited: View[] = [];
    renderShell({ onNavigate: (view) => visited.push(view) });
    expect(container.querySelector('.bottom-nav')).not.toBeNull();
    expect(container.querySelector('aside')).toBeNull();
    expect(container.querySelector('header nav')).toBeNull();
    click(navButton('Profile'));
    expect(visited).toEqual(['profile']);
  });

  it('keeps four destinations with aria-current and 44px targets on mobile', () => {
    stubMatchMedia(true);
    renderShell({ activeView: 'browse' });
    expect(container.querySelector('.bottom-nav')).not.toBeNull();
    for (const label of ['Chat', 'Browse', 'Orders', 'Profile']) {
      expect(navButton(label).className).toContain('min-h-11');
    }
    expect(navButton('Browse').getAttribute('aria-current')).toBe('page');
    expect(navButton('Chat').getAttribute('aria-current')).toBeNull();
  });

  it('collapses the header to the mark and the actions on mobile', () => {
    stubMatchMedia(true);
    renderShell({
      profile: { diet: 'veg', city: 'Delhi', budget: 500 },
      actions: <button type="button">Log out</button>,
    });
    const header = container.querySelector('header');
    expect(header?.querySelector('svg')).not.toBeNull();
    expect(header?.textContent).not.toContain('Twiggy');
    expect(header?.textContent).not.toContain('Veg');
    expect(header?.querySelector('.shell-pills')).toBeNull();
    expect(header?.textContent).toContain('Log out');
  });

  it('hides the city label on mobile', () => {
    stubMatchMedia(true);
    renderShell({ city: 'Delhi' });
    expect(container.querySelector('.shell-city')).toBeNull();
  });
});

describe('Shell demo account pill', () => {
  it('shows the persona label next to the profile pills', () => {
    stubMatchMedia(false);
    renderShell({
      profile: { diet: 'jain', city: 'Delhi', budget: 600 },
      demoName: 'Kabir',
    });
    const pill = container.querySelector('[data-testid="demo-pill"]');
    expect(pill?.textContent).toBe('Kabir (demo)');
    expect(container.textContent).toContain('Jain');
  });

  it('renders no demo pill for a real account', () => {
    stubMatchMedia(false);
    renderShell({ profile: { diet: 'veg', city: 'Delhi', budget: null } });
    expect(container.querySelector('[data-testid="demo-pill"]')).toBeNull();
  });
});
