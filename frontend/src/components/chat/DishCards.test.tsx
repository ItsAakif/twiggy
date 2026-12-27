// @vitest-environment jsdom
/* DishCards tests: one card per suggested dish with its diet marker, name,
   restaurant and price; the Add button puts the dish in the cart through the
   cart store and then reads Added; a failed add surfaces an honest alert.
   The cart store is mocked because these tests pin the card, not the cart. */

import { act, type ReactNode } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { DishCard } from '../../types';
import { DishCards } from './DishCards';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

const mocks = vi.hoisted(() => ({ addItem: vi.fn() }));

vi.mock('../../state/cart', () => ({
  useCart: () => ({ addItem: mocks.addItem }),
}));

function card(id: string, overrides: Partial<DishCard> = {}): DishCard {
  return {
    dish_id: id,
    name: `Dish ${id}`,
    restaurant_name: 'Test Kitchen',
    price_inr: 200,
    veg_type: 'veg',
    spice_level: 2,
    ...overrides,
  };
}

let container: HTMLDivElement;
let root: Root;

beforeEach(() => {
  container = document.createElement('div');
  document.body.appendChild(container);
  root = createRoot(container);
  mocks.addItem.mockReset();
  mocks.addItem.mockResolvedValue({});
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
});

function render(element: ReactNode): void {
  act(() => {
    root.render(element);
  });
}

function addButton(dish: DishCard): HTMLButtonElement {
  const button = container.querySelector<HTMLButtonElement>(
    `button[aria-label="Add ${dish.name} to cart"]`,
  );
  expect(button).not.toBeNull();
  return button as HTMLButtonElement;
}

describe('DishCards', () => {
  it('renders one card per dish with marker, name, restaurant and price', () => {
    const dosa = card('D1', { name: 'Mysore Masala Dosa', price_inr: 343 });
    const idli = card('D2', { name: 'Idli Vada', veg_type: 'veg', price_inr: 120 });
    render(<DishCards dishes={[dosa, idli]} />);

    const items = container.querySelectorAll('[role="listitem"]');
    expect(items).toHaveLength(2);
    expect(container.textContent).toContain('Mysore Masala Dosa');
    expect(container.textContent).toContain('Test Kitchen · ₹343');
    expect(container.textContent).toContain('Idli Vada');
    const markers = container.querySelectorAll('.diet-marker');
    expect(markers).toHaveLength(2);
    expect(markers[0].classList.contains('diet-veg')).toBe(true);
  });

  it('adds the dish through the cart store and then reads Added', async () => {
    const dosa = card('D1', { name: 'Mysore Masala Dosa' });
    render(<DishCards dishes={[dosa]} />);

    await act(async () => {
      addButton(dosa).click();
    });

    expect(mocks.addItem).toHaveBeenCalledWith('D1');
    expect(addButton(dosa).textContent).toBe('Added');
    expect(addButton(dosa).disabled).toBe(true);
  });

  it('shows an honest alert when the add fails', async () => {
    mocks.addItem.mockRejectedValue(new Error('network down'));
    const dosa = card('D1', { name: 'Mysore Masala Dosa' });
    render(<DishCards dishes={[dosa]} />);

    await act(async () => {
      addButton(dosa).click();
    });

    const alert = container.querySelector('[role="alert"]');
    expect(alert).not.toBeNull();
    expect(alert?.textContent).toContain('Could not add that dish');
    expect(addButton(dosa).textContent).toBe('Add');
  });
});
