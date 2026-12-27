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

const auth = vi.hoisted(() => ({ status: 'anonymous' as string }));

vi.mock('../state/auth', () => ({
  useAuth: () => ({
    status: auth.status,
    profile: null,
    login: vi.fn(),
    signup: vi.fn(),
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
  window.history.replaceState({}, '', '/');
  container = document.createElement('div');
  document.body.appendChild(container);
  root = createRoot(container);
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
  window.history.replaceState({}, '', '/');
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

  it('layers the decorative silk wash behind the page, inert and hidden', () => {
    renderLanding();
    const layer = container.querySelector('.silk-container');
    expect(layer).not.toBeNull();
    const wrapper = layer?.parentElement;
    expect(wrapper?.getAttribute('aria-hidden')).toBe('true');
    expect(wrapper?.className).toContain('pointer-events-none');
    expect(wrapper?.className).toContain('-z-10');
    expect(layer?.querySelector('canvas.silk-canvas')).not.toBeNull();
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

  it('sends a request card click to /auth for an anonymous visitor', () => {
    renderLanding();
    clickButton('Surprise me');
    expect(window.location.pathname).toBe('/auth');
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
