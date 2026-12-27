// @vitest-environment jsdom
/* Tests for the copied React Bits components (see LICENSE-note.md). BlurText
   renders every word and wraps each in a span when motion is allowed, renders
   one static paragraph under prefers-reduced-motion, and survives an
   environment without IntersectionObserver. SpotlightCard renders its
   children, tracks the mouse into CSS variables when motion is allowed, and
   stays static under prefers-reduced-motion. */

import { act, type ReactElement } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { BlurText } from './BlurText';
import { SpotlightCard } from './SpotlightCard';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let container: HTMLDivElement;
let root: Root;

function stubMatchMedia(reduced: boolean): void {
  window.matchMedia = vi.fn().mockImplementation((query: string) => ({
    matches: query.includes('prefers-reduced-motion') ? reduced : false,
    media: query,
    onchange: null,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
    addListener: vi.fn(),
    removeListener: vi.fn(),
    dispatchEvent: vi.fn(),
  })) as unknown as typeof window.matchMedia;
}

beforeEach(() => {
  container = document.createElement('div');
  document.body.appendChild(container);
  root = createRoot(container);
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
  vi.clearAllMocks();
});

async function render(node: ReactElement): Promise<void> {
  await act(async () => {
    root.render(node);
  });
}

describe('BlurText', () => {
  it('renders every word, one span per word, when motion is allowed', async () => {
    stubMatchMedia(false);
    await render(<BlurText text="Good afternoon. What are you hungry for?" />);
    const paragraph = container.querySelector('p');
    expect(paragraph?.textContent).toContain('Good');
    expect(paragraph?.textContent).toContain('hungry');
    expect(paragraph?.querySelectorAll('span').length).toBeGreaterThan(1);
  });

  it('renders one static paragraph under prefers-reduced-motion', async () => {
    stubMatchMedia(true);
    await render(<BlurText text="Good afternoon. What are you hungry for?" />);
    const paragraph = container.querySelector('p');
    expect(paragraph?.textContent).toBe('Good afternoon. What are you hungry for?');
    expect(paragraph?.querySelectorAll('span').length).toBe(0);
  });

  it('renders without IntersectionObserver, which jsdom does not provide', async () => {
    stubMatchMedia(false);
    expect(typeof IntersectionObserver).toBe('undefined');
    await render(<BlurText text="Still up? What are you hungry for?" />);
    // Animated mode joins words with non-breaking spaces, as upstream does.
    const text = container.querySelector('p')?.textContent ?? '';
    expect(text.replace(/\u00A0/g, ' ')).toContain('Still up? What are you hungry for?');
  });
});

describe('SpotlightCard', () => {
  it('renders children inside the spotlight card', async () => {
    stubMatchMedia(false);
    await render(
      <SpotlightCard>
        <button type="button">Pick</button>
      </SpotlightCard>,
    );
    const card = container.querySelector('.card-spotlight');
    expect(card?.textContent).toContain('Pick');
  });

  it('tracks the mouse into CSS variables when motion is allowed', async () => {
    stubMatchMedia(false);
    await render(
      <SpotlightCard>
        <span>Body</span>
      </SpotlightCard>,
    );
    const card = container.querySelector<HTMLElement>('.card-spotlight');
    if (!card) {
      throw new Error('missing card');
    }
    await act(async () => {
      card.dispatchEvent(
        new MouseEvent('mousemove', { bubbles: true, clientX: 40, clientY: 24 }),
      );
    });
    expect(card.style.getPropertyValue('--mouse-x')).toBe('40px');
    expect(card.style.getPropertyValue('--mouse-y')).toBe('24px');
  });

  it('does not track the mouse under prefers-reduced-motion', async () => {
    stubMatchMedia(true);
    await render(
      <SpotlightCard>
        <span>Body</span>
      </SpotlightCard>,
    );
    const card = container.querySelector<HTMLElement>('.card-spotlight');
    if (!card) {
      throw new Error('missing card');
    }
    await act(async () => {
      card.dispatchEvent(
        new MouseEvent('mousemove', { bubbles: true, clientX: 40, clientY: 24 }),
      );
    });
    expect(card.style.getPropertyValue('--mouse-x')).toBe('');
    expect(card.style.getPropertyValue('--mouse-y')).toBe('');
  });
});
