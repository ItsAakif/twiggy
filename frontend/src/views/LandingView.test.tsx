// @vitest-environment jsdom
/* Landing page pins: the brand wordmark, the ink hero with the hand-drawn
   plate scene, the icon request cards, the honest footer, and the routing of
   every call to action (anonymous visitors go to /auth, authenticated ones to
   /app). Auth state is mocked through a mutable status; the router is real.
   The copy pins also guard resemblance: the reference page's phrases must
   not appear. */

import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';

const auth = vi.hoisted(() => ({
  status: 'anonymous' as string,
  loginDemo: vi.fn(),
}));

vi.mock('../state/auth', () => ({
  useAuth: () => ({
    status: auth.status,
    profile: null,
    demoName: null,
    login: vi.fn(),
    signup: vi.fn(),
    loginDemo: auth.loginDemo,
    logout: vi.fn(),
    saveProfile: vi.fn(),
  }),
}));

import { LandingView } from './LandingView';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let container: HTMLDivElement;
let root: Root;

beforeEach(() => {
  auth.status = 'anonymous';
  auth.loginDemo.mockReset();
  auth.loginDemo.mockResolvedValue(undefined);
  window.history.replaceState({}, '', '/');
  container = document.createElement('div');
  document.body.appendChild(container);
  root = createRoot(container);
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
  window.history.replaceState({}, '', '/');
  sessionStorage.clear();
});

function renderLanding(): void {
  act(() => {
    root.render(<LandingView />);
  });
}

function clickButton(label: string): void {
  const button = Array.from(container.querySelectorAll('button')).find(
    (candidate) => candidate.textContent?.includes(label),
  );
  expect(button).toBeDefined();
  act(() => {
    button?.dispatchEvent(new MouseEvent('click', { bubbles: true }));
  });
}

describe('landing page content', () => {
  it('renders the brand, the hero, the plate, the cards and the honest footer', () => {
    renderLanding();
    const text = container.textContent ?? '';
    expect(text).toContain('Twiggy');
    expect(text).toContain('Ask for dinner.');
    expect(text).toContain('Get dinner.');
    expect(text).toContain('Chat with Genie');
    expect(text).toContain('Things you can ask');
    expect(text).toContain('Surprise me');
    expect(text).toContain('A full meal under ₹300');
    expect(text).toContain('Nothing ordered without your yes');
    expect(text).toContain('Practice mode · No real orders or payments');
    // No voice claim until speech-to-text actually ships.
    expect(text).not.toContain('Speak or type');
    const plate = Array.from(container.querySelectorAll('img')).find((img) =>
      img.getAttribute('src')?.includes('plate'),
    );
    expect(plate).toBeDefined();
    expect(plate?.getAttribute('alt')).toContain('naan');
  });

  it('does not resemble the reference page wording', () => {
    renderLanding();
    const text = container.textContent ?? '';
    for (const phrase of [
      'Your next meal',
      'in your words',
      'Start Ordering',
      'Try a request',
      'Create an account',
      'Simulation only',
      'Conversational ordering',
      'You approve every order',
      // The competing submission's distinctive wording stays out too.
      'Try it in one click',
      'throwaway account',
      'MCP playground',
    ]) {
      expect(text).not.toContain(phrase);
    }
  });

  it('renders five request cards, each with an icon', () => {
    renderLanding();
    const cards = Array.from(container.querySelectorAll('button')).filter(
      (button) => button.textContent?.includes('→'),
    );
    expect(cards).toHaveLength(5);
    for (const card of cards) {
      expect(card.querySelector('svg')).not.toBeNull();
    }
  });

  it('styles the request cards as centered glass cards', () => {
    renderLanding();
    const cards = Array.from(container.querySelectorAll('button')).filter(
      (button) => button.textContent?.includes('→'),
    );
    expect(cards).toHaveLength(5);
    for (const card of cards) {
      expect(card.className).toContain('items-center');
      expect(card.className).toContain('text-center');
      const pane = card.parentElement;
      expect(pane?.className).toContain('request-card');
      const icon = card.querySelector('svg');
      expect(icon?.getAttribute('width')).toBe('32');
    }
  });

  it('backs the page with the sky image and glass panes, no silk', () => {
    renderLanding();
    const sky = container.querySelector('img[src*="sky"]');
    expect(sky).not.toBeNull();
    expect(sky?.getAttribute('aria-hidden')).toBe('true');
    expect(sky?.getAttribute('alt')).toBe('');
    expect(sky?.className).toContain('object-cover');
    expect(sky?.className).toContain('-z-10');
    expect(sky?.className).toContain('opacity-85');
    expect(container.querySelector('.silk-container')).toBeNull();
    expect(container.querySelector('.hero-card')).not.toBeNull();
    expect(container.querySelectorAll('.request-card')).toHaveLength(5);
  });
});

describe('landing page routing', () => {
  it('sends an anonymous visitor to /auth from every call to action', () => {
    renderLanding();
    expect(container.textContent).toContain('Sign in');
    expect(container.textContent).toContain('First time here? Make an account');
    clickButton('Chat with Genie');
    expect(window.location.pathname).toBe('/auth');
    window.history.replaceState({}, '', '/');
    renderLanding();
    clickButton('Sign in');
    expect(window.location.pathname).toBe('/auth');
  });

  it('sends a request card click to /auth carrying its exact words', () => {
    renderLanding();
    clickButton('Surprise me');
    expect(window.location.pathname).toBe('/auth');
    expect(sessionStorage.getItem('twiggy.pendingAsk')).toBe('Surprise me');
    sessionStorage.clear();
  });

  it('carries the card words to /app for an authenticated visitor', () => {
    auth.status = 'authenticated';
    renderLanding();
    clickButton('Dosa, idli and vada');
    expect(window.location.pathname).toBe('/app');
    expect(sessionStorage.getItem('twiggy.pendingAsk')).toBe('Dosa, idli and vada');
    sessionStorage.clear();
  });

  it('does not store a pending ask from the plain hero button', () => {
    renderLanding();
    clickButton('Chat with Genie');
    expect(sessionStorage.getItem('twiggy.pendingAsk')).toBeNull();
  });

  it('offers Open app and routes to /app when authenticated', () => {
    auth.status = 'authenticated';
    renderLanding();
    const text = container.textContent ?? '';
    expect(text).toContain('Open app');
    expect(text).not.toContain('Sign in');
    expect(text).not.toContain('First time here?');
    clickButton('Chat with Genie');
    expect(window.location.pathname).toBe('/app');
  });
});

describe('one-click practice accounts', () => {
  async function clickAsync(label: string): Promise<void> {
    const button = Array.from(container.querySelectorAll('button')).find(
      (candidate) => candidate.textContent?.includes(label),
    );
    expect(button).toBeDefined();
    await act(async () => {
      button?.dispatchEvent(new MouseEvent('click', { bubbles: true }));
    });
  }

  it('renders the four personas with their profiles', () => {
    renderLanding();
    const text = container.textContent ?? '';
    expect(text).toContain('Skip the signup');
    for (const name of ['Riya', 'Kabir', 'Sana', 'Dev']) {
      expect(text).toContain(name);
      expect(text).toContain(`Try as ${name}`);
    }
    expect(text).toContain('Vegetarian, allergic to dairy, Chennai, ₹400 budget');
    expect(text).toContain('Jain (no onion, garlic or root vegetables), Delhi, ₹600 budget');
    expect(text).toContain('Non-vegetarian, avoids shellfish, Mumbai, ₹1,500 budget');
    expect(text).toContain('Eggetarian, allergic to gluten, Pune, ₹350 budget');
  });

  it('mints the persona profile and enters the app on click', async () => {
    renderLanding();
    await clickAsync('Try as Kabir');
    expect(auth.loginDemo).toHaveBeenCalledWith(
      { diet: 'jain', allergens: [], city: 'Delhi', budget: 600 },
      'Kabir',
      expect.any(AbortSignal),
    );
    expect(window.location.pathname).toBe('/app');
  });

  it('shows an honest alert and stays put when the mint fails', async () => {
    auth.loginDemo.mockRejectedValue(new Error('network down'));
    renderLanding();
    await clickAsync('Try as Riya');
    const alert = container.querySelector('[role="alert"]');
    expect(alert?.textContent).toContain('Could not create the practice account');
    expect(window.location.pathname).toBe('/');
  });

  it('links to the status page from the footer, carrying the origin', () => {
    renderLanding();
    clickButton('System status');
    expect(window.location.pathname).toBe('/status');
    expect((window.history.state as { from?: string } | null)?.from).toBe('/');
  });

  it('shows the cold-start overlay while the account is being created', () => {
    auth.loginDemo.mockImplementation(() => new Promise<void>(() => {}));
    renderLanding();
    clickButton('Try as Riya');
    const dialog = container.querySelector('[role="dialog"]');
    expect(dialog).not.toBeNull();
    expect(dialog?.textContent).toContain('Signing you in as Riya');
    expect(dialog?.textContent).toContain('0s');
  });

  it('cancels the wait silently from the overlay', async () => {
    auth.loginDemo.mockImplementation(
      (_body: unknown, _label: string, signal?: AbortSignal) =>
        new Promise<void>((_resolve, reject) => {
          signal?.addEventListener('abort', () =>
            reject(new DOMException('Aborted', 'AbortError')),
          );
        }),
    );
    renderLanding();
    clickButton('Try as Kabir');
    expect(container.querySelector('[role="dialog"]')).not.toBeNull();

    await act(async () => {
      const cancel = Array.from(container.querySelectorAll('button')).find(
        (button) => button.textContent === 'Cancel',
      );
      cancel?.dispatchEvent(new MouseEvent('click', { bubbles: true }));
    });

    expect(container.querySelector('[role="dialog"]')).toBeNull();
    expect(container.querySelector('[role="alert"]')).toBeNull();
    expect(window.location.pathname).toBe('/');
  });

  it('hints at the cold start when a long wait fails', async () => {
    let now = 1000;
    const nowSpy = vi.spyOn(Date, 'now').mockImplementation(() => now);
    let rejectLogin: (cause: unknown) => void = () => {};
    auth.loginDemo.mockImplementation(
      () =>
        new Promise<void>((_resolve, reject) => {
          rejectLogin = reject;
        }),
    );
    renderLanding();
    clickButton('Try as Sana');
    expect(container.querySelector('[role="dialog"]')).not.toBeNull();

    now = 17000;
    await act(async () => {
      rejectLogin(new Error('server down'));
    });
    nowSpy.mockRestore();

    const alert = container.querySelector('[role="alert"]');
    expect(alert?.textContent).toContain('still be waking up');
    expect(container.querySelector('[role="dialog"]')).toBeNull();
  });
});
