// @vitest-environment jsdom
/* Shell contract tests for the redesign foundation: the wordmark, the city
   label, the nav callback, children placement, the actions slot, and the
   mobile bottom nav that follows useMediaQuery. */

import { act } from 'react';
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
}

function renderShell(options: RenderOptions = {}): void {
  const { city = 'Delhi', activeView = 'chat', onNavigate = () => {} } = options;
  act(() => {
    root.render(
      <Shell city={city} activeView={activeView} onNavigate={onNavigate}>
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

describe('Shell header', () => {
  it('renders the wordmark in the strong brand color', () => {
    stubMatchMedia(false);
    renderShell();
    const wordmark = container.querySelector('.shell-wordmark');
    expect(wordmark).not.toBeNull();
    expect(wordmark?.textContent).toContain('Twiggy');
    expect(wordmark?.className).toContain('text-[var(--brand-strong)]');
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

  it('renders the actions slot inside the header context', () => {
    stubMatchMedia(false);
    act(() => {
      root.render(
        <Shell
          city="Delhi"
          activeView="chat"
          onNavigate={() => {}}
          actions={<button type="button">Log out</button>}
        >
          <p>child content</p>
        </Shell>,
      );
    });
    expect(container.querySelector('.header-context')?.textContent).toContain(
      'Log out',
    );
  });
});

describe('Shell navigation', () => {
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

  it('renders children below the header', () => {
    stubMatchMedia(false);
    renderShell();
    expect(container.textContent).toContain('child content');
  });
});

describe('Shell responsive nav', () => {
  it('renders the top nav on desktop and no bottom nav', () => {
    stubMatchMedia(false);
    renderShell();
    expect(container.querySelector('.app-header .nav')).not.toBeNull();
    expect(container.querySelector('.bottom-nav')).toBeNull();
  });

  it('renders the bottom nav on mobile and no top nav', () => {
    stubMatchMedia(true);
    const visited: View[] = [];
    renderShell({ onNavigate: (view) => visited.push(view) });
    expect(container.querySelector('.bottom-nav')).not.toBeNull();
    expect(container.querySelector('.app-header .nav')).toBeNull();
    click(navButton('Profile'));
    expect(visited).toEqual(['profile']);
  });
});
