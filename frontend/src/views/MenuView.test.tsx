// @vitest-environment jsdom
/* MenuView contract tests for slice B: dish cards render the name, price,
   rating, and veg marker; add-to-cart calls the existing cart action with the
   same arguments as before; the replace-cart conflict flow, the diet and
   allergen annotations, and the loading and error states still work. */

import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiError } from '../api/http';
import type {
  AppliedFilters,
  DishHit,
  MenuResponse,
  RestaurantHit,
} from '../types';
import { MenuView } from './MenuView';

const mocks = vi.hoisted(() => ({
  profile: null as null | { diet: string; allergens: string[]; city: string },
  menu: vi.fn(),
  addItem: vi.fn(),
}));

vi.mock('../api/endpoints', () => ({
  catalogApi: { menu: mocks.menu },
}));

vi.mock('../state/auth', () => ({
  useAuth: () => ({ profile: mocks.profile }),
}));

vi.mock('../state/cart', () => ({
  useCart: () => ({ addItem: mocks.addItem }),
}));

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

function stubMatchMedia(): void {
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
}

function makeDish(partial: Partial<DishHit> & { dish_id: string }): DishHit {
  return {
    restaurant_id: 'R1',
    restaurant_name: 'Test Restaurant',
    name: 'Masala Dosa',
    veg_type: 'veg',
    jain_friendly: false,
    spice_level: 2,
    allergens: [],
    price_inr: 140,
    prep_minutes: 15,
    rating: 4.3,
    eta_minutes: 30,
    distance_km: 2.5,
    is_open: true,
    orderable: true,
    ...partial,
  };
}

function makeRestaurant(partial: Partial<RestaurantHit> = {}): RestaurantHit {
  return {
    restaurant_id: 'R1',
    name: 'Test Restaurant',
    city: 'Pune',
    cuisine: 'South Indian',
    rating: 4.2,
    price_band: 2,
    is_open: true,
    orderable: true,
    open_hours: '9:00-23:00',
    description: '',
    description_is_untrusted: false,
    eta_minutes: 30,
    distance_km: 2.5,
    min_price_inr: 100,
    max_price_inr: 400,
    dishes_matched: 2,
    ...partial,
  };
}

function makeApplied(): AppliedFilters {
  return {
    city: 'Pune',
    city_resolution: 'exact',
    cuisine: null,
    diet: null,
    veg: false,
    max_price_inr: null,
    min_rating: null,
    eta_max_minutes: null,
    q: null,
    restaurant_id: 'R1',
    open_only: true,
    sort: 'relevance',
    limit: 20,
    offset: 0,
    user_lat: 0,
    user_lng: 0,
    avg_speed_kmh: 20,
    handling_buffer_minutes: 5,
    excluded_allergens: [],
    allowed_veg_types: ['veg', 'egg', 'nonveg'],
    require_jain_friendly: false,
    eta_rule: 'default',
  };
}

function makeMenu(
  dishes: DishHit[],
  overrides: Partial<MenuResponse> = {},
): MenuResponse {
  return {
    restaurant: makeRestaurant(),
    dishes,
    orderable: true,
    applied_filters: makeApplied(),
    warnings: [],
    ...overrides,
  };
}

interface Deferred<T> {
  promise: Promise<T>;
  resolve: (value: T) => void;
}

function deferred<T>(): Deferred<T> {
  let resolve: (value: T) => void = () => {};
  const promise = new Promise<T>((res) => {
    resolve = res;
  });
  return { promise, resolve };
}

let container: HTMLDivElement;
let root: Root;

beforeEach(() => {
  stubMatchMedia();
  mocks.profile = { diet: 'nonveg', allergens: [], city: 'Pune' };
  mocks.menu.mockReset();
  mocks.addItem.mockReset();
  mocks.addItem.mockResolvedValue({});
  container = document.createElement('div');
  document.body.appendChild(container);
  root = createRoot(container);
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
});

async function renderMenu(onBack: () => void = () => {}): Promise<void> {
  await act(async () => {
    root.render(<MenuView restaurantId="R1" onBack={onBack} />);
  });
}

function buttonByText(text: string): HTMLButtonElement {
  const found = Array.from(container.querySelectorAll('button')).find((button) =>
    (button.textContent ?? '').includes(text),
  );
  if (!(found instanceof HTMLButtonElement)) {
    throw new Error(`No button found with text ${text}`);
  }
  return found;
}

function click(element: HTMLElement): void {
  element.dispatchEvent(new MouseEvent('click', { bubbles: true }));
}

describe('MenuView', () => {
  it('shows skeleton placeholders while the menu loads', async () => {
    const pending = deferred<MenuResponse>();
    mocks.menu.mockImplementation(() => pending.promise);
    await renderMenu();
    const skeletons = container.querySelectorAll('[data-testid="dish-skeleton"]');
    expect(skeletons.length).toBeGreaterThan(0);
    await act(async () => {
      pending.resolve(makeMenu([makeDish({ dish_id: 'D1' })]));
      await Promise.resolve();
    });
    expect(container.querySelectorAll('[data-testid="dish-skeleton"]')).toHaveLength(0);
    expect(container.textContent).toContain('Masala Dosa');
  });

  it('renders dish cards with name, price, rating, and veg marker', async () => {
    mocks.menu.mockResolvedValue(
      makeMenu([
        makeDish({ dish_id: 'D1', name: 'Masala Dosa', price_inr: 140, rating: 4.3 }),
        makeDish({
          dish_id: 'D2',
          name: 'Chicken Biryani',
          price_inr: 286,
          rating: 4.6,
          veg_type: 'nonveg',
        }),
      ]),
    );
    await renderMenu();
    expect(container.textContent).toContain('Masala Dosa');
    expect(container.textContent).toContain('₹140');
    expect(container.textContent).toContain('4.3');
    expect(container.textContent).toContain('Veg');
    expect(container.textContent).toContain('Chicken Biryani');
    expect(container.textContent).toContain('₹286');
    expect(container.textContent).toContain('Non-veg');
  });

  it('renders the restaurant header', async () => {
    mocks.menu.mockResolvedValue(
      makeMenu([makeDish({ dish_id: 'D1' })], {
        restaurant: makeRestaurant({ name: 'Dosa House', open_hours: '8:00-22:00' }),
      }),
    );
    await renderMenu();
    expect(container.textContent).toContain('Dosa House');
    expect(container.textContent).toContain('South Indian, Pune');
    expect(container.textContent).toContain('8:00-22:00');
  });

  it('calls the cart action with the same arguments as before on add', async () => {
    mocks.menu.mockResolvedValue(makeMenu([makeDish({ dish_id: 'D1' })]));
    await renderMenu();
    await act(async () => {
      click(buttonByText('Add to cart'));
    });
    expect(mocks.addItem).toHaveBeenCalledTimes(1);
    expect(mocks.addItem).toHaveBeenCalledWith('D1', { replaceCart: false });
  });

  it('offers the replace-cart flow on a restaurant conflict', async () => {
    mocks.menu.mockResolvedValue(makeMenu([makeDish({ dish_id: 'D1' })]));
    mocks.addItem.mockRejectedValue(
      new ApiError('cart_restaurant_conflict', 'Cart has another restaurant', 409),
    );
    await renderMenu();
    await act(async () => {
      click(buttonByText('Add to cart'));
    });
    expect(container.textContent).toContain('Cart has another restaurant');
    await act(async () => {
      click(buttonByText('Replace cart with this dish'));
    });
    expect(mocks.addItem).toHaveBeenLastCalledWith('D1', { replaceCart: true });
  });

  it('warns when a dish is outside the profile diet', async () => {
    mocks.profile = { diet: 'veg', allergens: [], city: 'Pune' };
    mocks.menu.mockResolvedValue(
      makeMenu([makeDish({ dish_id: 'D1', veg_type: 'nonveg' })]),
    );
    await renderMenu();
    expect(container.textContent).toContain('Outside your veg diet');
  });

  it('flags allergens that are on the profile list', async () => {
    mocks.profile = { diet: 'nonveg', allergens: ['dairy'], city: 'Pune' };
    mocks.menu.mockResolvedValue(
      makeMenu([makeDish({ dish_id: 'D1', allergens: ['dairy', 'soy'] })]),
    );
    await renderMenu();
    expect(container.textContent).toContain('Contains dairy, on your allergen list');
    expect(container.textContent).toContain('Contains soy');
  });

  it('renders the error state with a way back', async () => {
    mocks.menu.mockRejectedValue(new ApiError('not_found', 'Restaurant not found', 404));
    const onBack = vi.fn();
    await renderMenu(onBack);
    expect(container.textContent).toContain('Restaurant not found');
    await act(async () => {
      click(buttonByText('Back to results'));
    });
    expect(onBack).toHaveBeenCalledTimes(1);
  });
});
