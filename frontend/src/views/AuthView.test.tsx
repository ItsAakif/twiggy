// @vitest-environment jsdom
/* AuthView tests for the redesign slice. The split-screen layout renders the
   hero illustration beside the form on desktop and hides it below the md
   breakpoint, where the form takes the full width. The form card keeps the
   auth contract intact: password input types and autocomplete attributes,
   the API error text verbatim, the mode toggle labels, and a disabled submit
   while busy. Auth state and the cities endpoint are mocked; the media query
   is stubbed through window.matchMedia with a mutable desktop flag. */

import { act, type ReactNode } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiError } from '../api/http';

const auth = vi.hoisted(() => ({
  login: vi.fn(),
  signup: vi.fn(),
}));

vi.mock('../state/auth', () => ({
  useAuth: () => ({
    status: 'anonymous',
    profile: null,
    login: auth.login,
    signup: auth.signup,
    logout: vi.fn(),
    saveProfile: vi.fn(),
  }),
}));

vi.mock('../api/endpoints', () => ({
  catalogApi: {
    cities: () =>
      Promise.resolve({
        cities: [
          { name: 'Bengaluru', lat: 12.97, lng: 77.59, avg_speed_kmh: 20 },
          { name: 'Chennai', lat: 13.08, lng: 80.27, avg_speed_kmh: 20 },
          { name: 'Delhi', lat: 28.61, lng: 77.21, avg_speed_kmh: 20 },
          { name: 'Hyderabad', lat: 17.38, lng: 78.49, avg_speed_kmh: 20 },
          { name: 'Mumbai', lat: 19.08, lng: 72.88, avg_speed_kmh: 20 },
          { name: 'Pune', lat: 18.52, lng: 73.86, avg_speed_kmh: 20 },
        ],
      }),
  },
}));

vi.mock('motion/react', () => ({
  motion: {
    div: (props: Record<string, unknown>) => {
      const { children, initial, animate, transition, ...rest } = props as
        Record<string, unknown> & { children?: ReactNode };
      return <div {...rest}>{children}</div>;
    },
    button: (props: Record<string, unknown>) => {
      const { children, whileHover, whileTap, ...rest } = props as
        Record<string, unknown> & { children?: ReactNode };
      return <button {...rest}>{children}</button>;
    },
  },
}));

import { AuthView } from './AuthView';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let desktop = true;
let container: HTMLDivElement;
let root: Root;

beforeEach(() => {
  desktop = true;
  window.history.replaceState({}, '', '/auth');
  auth.login.mockReset().mockResolvedValue(undefined);
  auth.signup.mockReset().mockResolvedValue(undefined);
  window.matchMedia = vi.fn().mockImplementation((query: string) => ({
    matches: query.includes('min-width') ? desktop : false,
    media: query,
    onchange: null,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
    addListener: vi.fn(),
    removeListener: vi.fn(),
    dispatchEvent: vi.fn(),
  })) as unknown as typeof window.matchMedia;
  container = document.createElement('div');
  document.body.appendChild(container);
  root = createRoot(container);
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
  window.history.replaceState({}, '', '/');
});

async function renderView(): Promise<void> {
  await act(async () => {
    root.render(<AuthView />);
  });
  await act(async () => {});
}

function click(element: Element | null | undefined): void {
  act(() => {
    element?.dispatchEvent(new MouseEvent('click', { bubbles: true }));
  });
}

async function submitForm(): Promise<void> {
  const form = container.querySelector('form');
  expect(form).not.toBeNull();
  await act(async () => {
    form?.dispatchEvent(new Event('submit', { bubbles: true, cancelable: true }));
  });
}

function modeToggle(label: string): HTMLButtonElement | undefined {
  const group = container.querySelector(
    '[aria-label="Choose log in or create account"]',
  );
  return Array.from(group?.querySelectorAll('button') ?? []).find(
    (candidate) => candidate.textContent?.trim() === label,
  );
}

describe('split-screen layout', () => {
  it('renders the hero illustration beside the form on desktop', async () => {
    await renderView();
    const img = container.querySelector('img');
    expect(img).not.toBeNull();
    expect(img?.getAttribute('src')).toContain('auth-hero');
    const layout = container.querySelector('[data-testid="auth-layout"]');
    expect(layout?.className).toContain('md:grid-cols-2');
  });

  it('lays out exactly two full-bleed sections on desktop', async () => {
    await renderView();
    const layout = container.querySelector('[data-testid="auth-layout"]');
    expect(layout?.className).toContain('md:grid-cols-2');
    expect(layout?.className).not.toContain('max-w-6xl');
    expect(layout?.className).not.toContain('mx-auto');
  });

  it('hides the hero and lets the form take the full width below md', async () => {
    desktop = false;
    await renderView();
    expect(container.querySelector('img')).toBeNull();
    const layout = container.querySelector('[data-testid="auth-layout"]');
    expect(layout?.className).not.toContain('md:grid-cols-2');
    expect(container.textContent).toContain('Email');
  });
});

describe('auth form card', () => {
  it('keeps the password type and autocomplete attributes in both modes', async () => {
    await renderView();
    const loginPassword = container.querySelector('input[type="password"]');
    expect(loginPassword).not.toBeNull();
    expect(loginPassword?.getAttribute('autocomplete')).toBe('current-password');
    click(modeToggle('Create account'));
    const signupPassword = container.querySelector('input[type="password"]');
    expect(signupPassword?.getAttribute('autocomplete')).toBe('new-password');
    expect(signupPassword?.getAttribute('minlength')).toBe('8');
    expect(container.textContent).toContain('Display name (optional)');
  });

  it('renders the API error message verbatim inside the form card', async () => {
    auth.login.mockRejectedValue(
      new ApiError('invalid_credentials', 'Email or password is incorrect.', 401),
    );
    await renderView();
    await submitForm();
    const alert = container.querySelector('[role="alert"]');
    expect(alert?.textContent).toBe('Email or password is incorrect.');
    expect(alert?.closest('form')).not.toBeNull();
  });

  it('switches the mode labels from the toggle', async () => {
    await renderView();
    const heading = () => container.querySelector('h1')?.textContent;
    const submit = () =>
      container.querySelector('button[type="submit"]')?.textContent;
    expect(heading()).toBe('Log in');
    expect(submit()).toBe('Log in');
    click(modeToggle('Create account'));
    expect(heading()).toBe('Create account');
    expect(submit()).toBe('Create account');
    click(modeToggle('Log in'));
    expect(heading()).toBe('Log in');
  });

  it('disables the submit button while busy', async () => {
    auth.login.mockReturnValue(new Promise<void>(() => {}));
    await renderView();
    await submitForm();
    const submit = container.querySelector('button[type="submit"]');
    expect(submit?.hasAttribute('disabled')).toBe(true);
    expect(submit?.textContent).toBe('Please wait...');
  });

  it('states honestly that the session persists on this device', async () => {
    await renderView();
    expect(container.textContent).toContain(
      'You stay signed in on this device until you log out.',
    );
    expect(container.textContent).not.toContain('memory only');
    expect(container.textContent).toContain('Practice mode');
  });
});

describe('auth navigation', () => {
  it('navigates back to the landing page from the back-home link', async () => {
    await renderView();
    const back = Array.from(container.querySelectorAll('button')).find(
      (candidate) => candidate.textContent?.includes('Back to home'),
    );
    expect(back).toBeDefined();
    click(back);
    expect(window.location.pathname).toBe('/');
  });

  it('navigates to /app after a successful login', async () => {
    await renderView();
    await submitForm();
    expect(auth.login).toHaveBeenCalledTimes(1);
    expect(window.location.pathname).toBe('/app');
  });
});
