// @vitest-environment jsdom
/* CartPanel contract tests for slice B: line items render with quantity
   steppers and the shared BillRows bill, the stepper and remove actions call
   the existing cart actions with the same arguments as before, the review and
   place flow runs against the orders API with the second confirmation above
   the threshold, the empty state shows the empty-cart illustration, and the
   sheet closes on Escape and stays inert while closed below lg. */

import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import type { CartView, ConfirmationView, OrderView } from '../types';
import { CartPanel } from './CartPanel';

const mocks = vi.hoisted(() => ({
  cart: null as CartView | null,
  loading: false,
  error: null as null | { code: string; message: string },
  refresh: vi.fn(),
  setQuantity: vi.fn(),
  removeItem: vi.fn(),
  clear: vi.fn(),
  preview: vi.fn(),
  place: vi.fn(),
}));

vi.mock('../state/cart', () => ({
  useCart: () => ({
    cart: mocks.cart,
    loading: mocks.loading,
    error: mocks.error,
    refresh: mocks.refresh,
    setCart: vi.fn(),
    addItem: vi.fn(),
    setQuantity: mocks.setQuantity,
    removeItem: mocks.removeItem,
    clear: mocks.clear,
  }),
}));

vi.mock('../api/endpoints', () => ({
  ordersApi: { preview: mocks.preview, place: mocks.place },
}));

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

function stubMatchMedia(options: { belowLg?: boolean } = {}): void {
  const { belowLg = false } = options;
  window.matchMedia = vi.fn().mockImplementation((query: string) => ({
    matches: query.includes('1023') ? belowLg : query.includes('prefers-reduced-motion'),
    media: query,
    onchange: null,
    addEventListener: vi.fn(),
    removeEventListener: vi.fn(),
    addListener: vi.fn(),
    removeListener: vi.fn(),
    dispatchEvent: vi.fn(),
  })) as unknown as typeof window.matchMedia;
}

const LINES = [
  {
    dish_id: 'D1',
    name: 'Masala Dosa',
    veg_type: 'veg' as const,
    jain_friendly: false,
    allergens: [],
    quantity: 2,
    unit_price_inr: 140,
    line_total_inr: 280,
  },
  {
    dish_id: 'D2',
    name: 'Filter Coffee',
    veg_type: 'veg' as const,
    jain_friendly: true,
    allergens: ['dairy'],
    quantity: 1,
    unit_price_inr: 60,
    line_total_inr: 60,
  },
];

function makeCart(overrides: Partial<CartView> = {}): CartView {
  return {
    cart_id: 'C1',
    restaurant_id: 'R1',
    restaurant_name: 'Test Restaurant',
    is_open: true,
    items: LINES,
    item_count: 3,
    subtotal_inr: 340,
    delivery_fee_inr: 30,
    total_inr: 370,
    currency: 'INR',
    is_empty: false,
    version: 1,
    updated_at: '2026-12-26T10:00:00.000Z',
    warnings: [],
    ...overrides,
  };
}

function makePreview(overrides: Partial<ConfirmationView> = {}): ConfirmationView {
  return {
    confirmation_id: 'CONF1',
    cart_hash: 'hash1',
    restaurant_id: 'R1',
    restaurant_name: 'Test Restaurant',
    items: LINES,
    item_count: 3,
    subtotal_inr: 340,
    delivery_fee_inr: 30,
    total_inr: 370,
    currency: 'INR',
    over_2000: false,
    over_budget_disclosed: false,
    budget_threshold_inr: 2000,
    expires_at: '2026-12-26T10:30:00.000Z',
    warnings: [],
    ...overrides,
  };
}

function makeOrder(overrides: Partial<OrderView> = {}): OrderView {
  return {
    order_id: 'ORDER12345678',
    confirmation_id: 'CONF1',
    restaurant_id: 'R1',
    restaurant_name: 'Test Restaurant',
    status: 'PLACED',
    items: LINES,
    item_count: 3,
    subtotal_inr: 340,
    delivery_fee_inr: 30,
    total_inr: 370,
    currency: 'INR',
    eta_minutes: 30,
    eta_minutes_remaining: 30,
    promised_by: '2026-12-26T11:00:00.000Z',
    travel_km: 2.5,
    delivery_address: 'Some address',
    delivery_lat: 18.5,
    delivery_lng: 73.8,
    schedule: {
      placed_at: '2026-12-26T10:00:00.000Z',
      accepted_at: '',
      preparing_at: '',
      out_for_delivery_at: '',
      delivered_at: '',
    },
    placed_at: '2026-12-26T10:00:00.000Z',
    cancelled_at: null,
    cancellable: true,
    is_terminal: false,
    warnings: [],
    ...overrides,
  };
}

let container: HTMLDivElement;
let root: Root;

beforeEach(() => {
  stubMatchMedia({ belowLg: false });
  mocks.cart = makeCart();
  mocks.loading = false;
  mocks.error = null;
  mocks.refresh.mockReset().mockResolvedValue(undefined);
  mocks.setQuantity.mockReset().mockResolvedValue({});
  mocks.removeItem.mockReset().mockResolvedValue({});
  mocks.clear.mockReset().mockResolvedValue({});
  mocks.preview.mockReset();
  mocks.place.mockReset();
  container = document.createElement('div');
  document.body.appendChild(container);
  root = createRoot(container);
});

afterEach(() => {
  act(() => root.unmount());
  container.remove();
});

async function renderPanel(
  props: { open?: boolean; onClose?: () => void; onViewOrders?: () => void } = {},
): Promise<void> {
  const { open = true, onClose = () => {}, onViewOrders = () => {} } = props;
  await act(async () => {
    root.render(<CartPanel open={open} onClose={onClose} onViewOrders={onViewOrders} />);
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

function buttonByLabel(label: string): HTMLButtonElement {
  const found = Array.from(container.querySelectorAll('button')).find(
    (button) => button.getAttribute('aria-label') === label,
  );
  if (!(found instanceof HTMLButtonElement)) {
    throw new Error(`No button with aria-label ${label}`);
  }
  return found;
}

function click(element: HTMLElement): void {
  element.dispatchEvent(new MouseEvent('click', { bubbles: true }));
}

describe('CartPanel', () => {
  it('renders line items with steppers and the bill rows', async () => {
    await renderPanel();
    expect(container.textContent).toContain('Masala Dosa');
    expect(container.textContent).toContain('Filter Coffee');
    expect(container.textContent).toContain('₹140 each, ₹280 total');
    expect(container.textContent).toContain('Item total');
    expect(container.textContent).toContain('₹340');
    expect(container.textContent).toContain('Delivery fee');
    expect(container.textContent).toContain('Total');
    expect(container.textContent).toContain('₹370');
    expect(container.querySelector('[aria-label="Quantity 2"]')).not.toBeNull();
    expect(container.querySelector('[aria-label="Quantity 1"]')).not.toBeNull();
  });

  it('labels the stepper buttons with the line item name', async () => {
    await renderPanel();
    expect(buttonByLabel('Decrease quantity for Masala Dosa')).toBeInstanceOf(
      HTMLButtonElement,
    );
    expect(buttonByLabel('Increase quantity for Masala Dosa')).toBeInstanceOf(
      HTMLButtonElement,
    );
    expect(buttonByLabel('Decrease quantity for Filter Coffee')).toBeInstanceOf(
      HTMLButtonElement,
    );
    expect(buttonByLabel('Increase quantity for Filter Coffee')).toBeInstanceOf(
      HTMLButtonElement,
    );
  });

  it('calls the cart actions from the stepper and the remove button', async () => {
    await renderPanel();
    await act(async () => {
      click(buttonByLabel('Increase quantity for Masala Dosa'));
    });
    expect(mocks.setQuantity).toHaveBeenCalledWith('D1', 3);
    // Minus on the line with quantity 1 removes it, as before the restyle.
    await act(async () => {
      click(buttonByLabel('Decrease quantity for Filter Coffee'));
    });
    expect(mocks.removeItem).toHaveBeenCalledWith('D2');
    await act(async () => {
      click(buttonByLabel('Remove Filter Coffee from cart'));
    });
    expect(mocks.removeItem).toHaveBeenCalledWith('D2');
  });

  it('shows the empty state with the empty-cart illustration', async () => {
    mocks.cart = makeCart({
      items: [],
      item_count: 0,
      subtotal_inr: 0,
      delivery_fee_inr: 0,
      total_inr: 0,
      is_empty: true,
    });
    await renderPanel();
    expect(container.textContent).toContain('Your cart is empty');
    const img = container.querySelector('img');
    expect(img?.getAttribute('alt')).toBe('Empty cart illustration');
  });

  it('runs the review and place flow against the orders API', async () => {
    mocks.preview.mockResolvedValue(makePreview());
    mocks.place.mockResolvedValue(makeOrder());
    await renderPanel();
    await act(async () => {
      click(buttonByText('Review order'));
    });
    expect(mocks.preview).toHaveBeenCalledTimes(1);
    expect(container.textContent).toContain('Order preview');
    await act(async () => {
      click(buttonByText('Place order'));
    });
    expect(mocks.place).toHaveBeenCalledWith('CONF1');
    expect(container.textContent).toContain('Order placed');
  });

  it('requires the second confirmation above the threshold', async () => {
    mocks.preview.mockResolvedValue(
      makePreview({ over_2000: true, total_inr: 2500, budget_threshold_inr: 2000 }),
    );
    await renderPanel();
    await act(async () => {
      click(buttonByText('Review order'));
    });
    expect(container.textContent).toContain('above the');
    const placeBefore = Array.from(container.querySelectorAll('button')).find(
      (button) => (button.textContent ?? '').includes('Place order'),
    );
    expect(placeBefore).toBeUndefined();
    await act(async () => {
      click(buttonByText('Confirm amount'));
    });
    expect(buttonByText('Place order')).toBeTruthy();
  });

  it('renders the cart error with a retry', async () => {
    mocks.cart = null;
    mocks.error = { code: 'network_error', message: 'Could not reach the server' };
    await renderPanel();
    expect(container.textContent).toContain('Could not reach the server');
    await act(async () => {
      click(buttonByText('Retry loading cart'));
    });
    expect(mocks.refresh).toHaveBeenCalledTimes(1);
  });

  it('closes on Escape below the lg breakpoint', async () => {
    stubMatchMedia({ belowLg: true });
    const onClose = vi.fn();
    await renderPanel({ open: true, onClose });
    await act(async () => {
      window.dispatchEvent(new KeyboardEvent('keydown', { key: 'Escape' }));
    });
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it('is inert while closed below the lg breakpoint', async () => {
    stubMatchMedia({ belowLg: true });
    await renderPanel({ open: false });
    const aside = container.querySelector('aside');
    expect(aside?.hasAttribute('inert')).toBe(true);
    expect(aside?.getAttribute('aria-hidden')).toBe('true');
  });

  it('stays live on desktop even when closed', async () => {
    stubMatchMedia({ belowLg: false });
    await renderPanel({ open: false });
    const aside = container.querySelector('aside');
    expect(aside?.hasAttribute('inert')).toBe(false);
  });
});
