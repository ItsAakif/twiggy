// @vitest-environment jsdom
/* Tests for the suggestion data and the suggestion components. buildSuggestions
   returns four cards with diet-adaptive copy and a budget-aware subtitle, the
   surprise card message is the exact allowlisted phrase so deterministic
   seeding engages, and every card and chip hands its exact text to onPick. */

import { act, type ReactElement } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { QuickChips } from './QuickChips';
import { SuggestionCards } from './SuggestionCards';
import { buildSuggestions, QUICK_CHIPS } from './suggestions';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

let container: HTMLDivElement;
let root: Root;

beforeEach(() => {
  window.matchMedia = vi.fn().mockImplementation((query: string) => ({
    matches: query.includes('prefers-reduced-motion'),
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

describe('buildSuggestions', () => {
  it('returns four cards with non-empty messages for a veg profile', () => {
    const cards = buildSuggestions('veg', null);
    expect(cards).toHaveLength(4);
    for (const card of cards) {
      expect(card.id.length).toBeGreaterThan(0);
      expect(card.title.length).toBeGreaterThan(0);
      expect(card.subtitle.length).toBeGreaterThan(0);
      expect(card.message.length).toBeGreaterThan(0);
    }
    expect(cards.some((card) => card.title === 'South Indian')).toBe(true);
  });

  it('adapts the copy to a nonveg profile', () => {
    const veg = buildSuggestions('veg', null).map((card) => card.title);
    const nonveg = buildSuggestions('nonveg', null).map((card) => card.title);
    expect(nonveg).toHaveLength(4);
    expect(nonveg).not.toEqual(veg);
    expect(nonveg.some((title) => title === 'Biryani night')).toBe(true);
    expect(nonveg).not.toContain('South Indian');
  });

  it('treats a null or non-nonveg diet as the veg copy', () => {
    expect(buildSuggestions(null, null).map((card) => card.title)).toEqual(
      buildSuggestions('veg', null).map((card) => card.title),
    );
    expect(buildSuggestions('jain', null).map((card) => card.title)).toEqual(
      buildSuggestions('veg', null).map((card) => card.title),
    );
  });

  it('puts the profile budget in the budget card subtitle, else the default', () => {
    const withBudget = buildSuggestions('veg', 500);
    const budgetCard = withBudget.find((card) => card.id === 'budget');
    expect(budgetCard?.subtitle).toContain('₹500');
    expect(budgetCard?.message).toContain('500');
    const withoutBudget = buildSuggestions('veg', null);
    const defaultCard = withoutBudget.find((card) => card.id === 'budget');
    expect(defaultCard?.subtitle).toContain('₹300');
  });

  it('uses the exact allowlisted phrase for the surprise card', () => {
    const surprise = buildSuggestions('veg', null).find((card) => card.id === 'surprise');
    expect(surprise?.message).toBe('surprise me');
  });
});

describe('SuggestionCards', () => {
  it('renders one card per suggestion and sends the exact message on click', async () => {
    const onPick = vi.fn();
    const cards = buildSuggestions('veg', 500);
    await render(<SuggestionCards suggestions={cards} onPick={onPick} />);
    for (const card of cards) {
      expect(container.textContent).toContain(card.title);
    }
    await act(async () => {
      buttonWithText('Surprise me').click();
    });
    expect(onPick).toHaveBeenCalledWith('surprise me');
    await act(async () => {
      buttonWithText('Within budget').click();
    });
    expect(onPick).toHaveBeenCalledWith('something good under ₹500');
  });
});

describe('QuickChips', () => {
  it('renders the allowlisted phrases and sends the exact text on click', async () => {
    const onPick = vi.fn();
    await render(<QuickChips onPick={onPick} />);
    for (const chip of QUICK_CHIPS) {
      expect(container.textContent).toContain(chip);
    }
    expect(QUICK_CHIPS).toContain('kuch acha batao');
    expect(QUICK_CHIPS).toContain('surprise me');
    await act(async () => {
      buttonWithText('kuch acha batao').click();
    });
    expect(onPick).toHaveBeenCalledWith('kuch acha batao');
  });
});
