// @vitest-environment jsdom
/* GreetingHero tests: the mascot and the time-of-day headline render for a
   given hour, the profile name personalizes the headline, the sub-copy keeps
   the pinned "Ask Genie" string, suggestion cards and quick chips send their
   exact text through onSuggestion, and the headline is static under
   prefers-reduced-motion but animated (one span per word) otherwise. */

import { act, type ReactElement } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { buildSuggestions } from './suggestions';
import { GreetingHero } from './GreetingHero';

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

function buttonWithText(text: string): HTMLButtonElement {
  const button = Array.from(container.querySelectorAll('button')).find(
    (candidate) => candidate.textContent?.includes(text),
  );
  if (!button) {
    throw new Error(`missing button ${text}`);
  }
  return button;
}

function headlineText(): string {
  const headline = container.querySelector('.greeting-headline');
  return (headline?.textContent ?? '').replace(/\u00A0/g, ' ');
}

describe('GreetingHero', () => {
  it('renders the mascot and the afternoon headline for hour 14', async () => {
    stubMatchMedia(true);
    await render(
      <GreetingHero
        hour={14}
        suggestions={buildSuggestions('veg', null)}
        onSuggestion={() => {}}
      />,
    );
    expect(container.querySelector('svg')).not.toBeNull();
    expect(headlineText()).toBe('Good afternoon. What are you hungry for?');
  });

  it('personalizes the headline with the profile name', async () => {
    stubMatchMedia(true);
    await render(
      <GreetingHero
        hour={9}
        profileName="Asha"
        suggestions={buildSuggestions('veg', null)}
        onSuggestion={() => {}}
      />,
    );
    expect(headlineText()).toBe('Good morning, Asha. What are you hungry for?');
  });

  it('keeps the pinned Ask Genie string in the sub-copy', async () => {
    stubMatchMedia(true);
    await render(
      <GreetingHero
        hour={9}
        suggestions={buildSuggestions('veg', null)}
        onSuggestion={() => {}}
      />,
    );
    expect(container.textContent).toContain('Ask Genie');
  });

  it('sends a suggestion card exact message through onSuggestion', async () => {
    stubMatchMedia(true);
    const onSuggestion = vi.fn();
    await render(
      <GreetingHero
        hour={9}
        suggestions={buildSuggestions('veg', null)}
        onSuggestion={onSuggestion}
      />,
    );
    await act(async () => {
      buttonWithText('Surprise me').click();
    });
    expect(onSuggestion).toHaveBeenCalledWith('surprise me');
  });

  it('sends a quick chip exact text through onSuggestion', async () => {
    stubMatchMedia(true);
    const onSuggestion = vi.fn();
    await render(
      <GreetingHero
        hour={9}
        suggestions={buildSuggestions('veg', null)}
        onSuggestion={onSuggestion}
      />,
    );
    await act(async () => {
      buttonWithText('kuch acha batao').click();
    });
    expect(onSuggestion).toHaveBeenCalledWith('kuch acha batao');
  });

  it('renders the headline static under reduced motion', async () => {
    stubMatchMedia(true);
    await render(
      <GreetingHero
        hour={18}
        suggestions={buildSuggestions('veg', null)}
        onSuggestion={() => {}}
      />,
    );
    const headline = container.querySelector('.greeting-headline');
    expect(headline?.querySelectorAll('span').length).toBe(0);
    expect(headlineText()).toBe('Good evening. What are you hungry for?');
  });

  it('renders the headline animated, one span per word, when motion is allowed', async () => {
    stubMatchMedia(false);
    await render(
      <GreetingHero
        hour={18}
        suggestions={buildSuggestions('veg', null)}
        onSuggestion={() => {}}
      />,
    );
    const headline = container.querySelector('.greeting-headline');
    expect(headline?.querySelectorAll('span').length).toBeGreaterThan(1);
    expect(headlineText()).toBe('Good evening. What are you hungry for?');
  });
});
