// @vitest-environment jsdom
/* ChatSidePanel contract tests: the Cart tab renders the existing cart panel
   content, the Orders tab loads recent orders through the existing orders api
   with loading, error and empty states, tabs switch by click and by arrow
   keys with aria-selected pinned, and below lg the panel is inert while
   closed and closes on Escape. */

import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ApiError } from '../../api/http';
import type { CartView, OrderView } from '../../types';
import { ChatSidePanel } from './ChatSidePanel';

const mocks = vi.hoisted(() => ({
  cart: null as CartView | null,
  loading: false,
  error: null as null | { code: string; message: string },
  refresh: vi.fn(),
  setQuantity: vi.fn(),
  removeItem: vi.fn(),
  clear: vi.fn(),
  list: vi.fn(),
  preview: vi.fn(),
  place: vi.fn(),
}));

vi.mock('../../state/cart', () => ({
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

vi.mock('../../api/endpoints', () => ({
  ordersApi: {
    list: mocks.list,
    preview: mocks.preview,
    place: mocks.place,
  },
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
];

function makeCart(overrides: Partial<CartView> = {}): CartView {
  return {
    cart_id: 'C1',
    restaurant_id: 'R1',
    restaurant_name: 'Test Restaurant',
    is_open: true,
    items: LINES,
    item_count: 2,
    subtotal_inr: 280,
    delivery_fee_inr: 0,
    total_inr: 280,
    currency: 'INR',
    is_empty: false,
    version: 1,
    updated_at: '2026-12-26T10:00:00.000Z',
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
    status: 'PREPARING',
    items: LINES,
    item_count: 2,
    subtotal_inr: 280,
    delivery_fee_inr: 0,
    total_inr: 280,
    currency: 'INR',
    eta_minutes: 30,
    eta_minutes_remaining: 20,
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
  mocks.list.mockReset();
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
    root.render(
      <ChatSidePanel open={open} onClose={onClose} onViewOrders={onViewOrders} />,
    );
  });
}

function tabByLabel(label: string): HTMLButtonElement {
  const tab = Array.from(container.querySelectorAll('[role="tab"]')).find(
    (candidate) => candidate.textContent === label,
  );
  if (!(tab instanceof HTMLButtonElement)) {
    throw new Error(`No tab found with label ${label}`);
  }
  return tab;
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

async function click(element: HTMLElement): Promise<void> {
  await act(async () => {
    element.dispatchEvent(new MouseEvent('click', { bubbles: true }));
  });
}

describe('ChatSidePanel tabs', () => {
  it('starts on the Cart tab with the existing cart content', async () => {
    await renderPanel();
    expect(tabByLabel('Cart').getAttribute('aria-selected')).toBe('true');
    expect(tabByLabel('Orders').getAttribute('aria-selected')).toBe('false');
    expect(container.textContent).toContain('Masala Dosa');
    expect(container.textContent).toContain('Item total');
  });

  it('switches tabs by click and updates aria-selected', async () => {
    mocks.list.mockResolvedValue([makeOrder()]);
    await renderPanel();
    await click(tabByLabel('Orders'));
    expect(tabByLabel('Orders').getAttribute('aria-selected')).toBe('true');
    expect(tabByLabel('Cart').getAttribute('aria-selected')).toBe('false');
    await click(tabByLabel('Cart'));
    expect(tabByLabel('Cart').getAttribute('aria-selected')).toBe('true');
  });

  it('moves between tabs with the arrow keys and focuses the new tab', async () => {
    mocks.list.mockResolvedValue([]);
    await renderPanel();
    const cartTab = tabByLabel('Cart');
    cartTab.focus();
    await act(async () => {
      cartTab.dispatchEvent(
        new KeyboardEvent('keydown', { key: 'ArrowRight', bubbles: true }),
      );
    });
    expect(tabByLabel('Orders').getAttribute('aria-selected')).toBe('true');
    expect(document.activeElement?.id).toBe('chat-panel-tab-orders');
    await act(async () => {
      tabByLabel('Orders').dispatchEvent(
        new KeyboardEvent('keydown', { key: 'ArrowLeft', bubbles: true }),
      );
    });
    expect(tabByLabel('Cart').getAttribute('aria-selected')).toBe('true');
    expect(document.activeElement?.id).toBe('chat-panel-tab-cart');
  });
});

describe('ChatSidePanel orders tab', () => {
  it('shows the loading state, then the orders list', async () => {
    let resolveList: (orders: OrderView[]) => void = () => {};
    mocks.list.mockImplementation(
      () =>
        new Promise<OrderView[]>((resolve) => {
          resolveList = resolve;
        }),
    );
    await renderPanel();
    await click(tabByLabel('Orders'));
    // Intermediate state: the request is in flight, so the loader shows.
    expect(container.querySelector('[aria-label="Loading orders"]')).not.toBeNull();
    await act(async () => {
      resolveList([makeOrder()]);
    });
    expect(container.querySelector('[aria-label="Loading orders"]')).toBeNull();
    expect(container.textContent).toContain('Test Restaurant');
    expect(container.textContent).toContain('Preparing');
    expect(container.textContent).toContain('₹280');
  });

  it('renders the empty state when there are no orders', async () => {
    mocks.list.mockResolvedValue([]);
    await renderPanel();
    await click(tabByLabel('Orders'));
    expect(container.textContent).toContain('No orders yet');
  });

  it('renders the error state with a retry that reloads', async () => {
    mocks.list.mockRejectedValueOnce(
      new ApiError('network_error', 'Could not reach the server', 0),
    );
    mocks.list.mockResolvedValueOnce([makeOrder()]);
    await renderPanel();
    await click(tabByLabel('Orders'));
    expect(container.textContent).toContain('Could not reach the server');
    await click(buttonByText('Retry loading orders'));
    expect(mocks.list).toHaveBeenCalledTimes(2);
    expect(container.textContent).toContain('Test Restaurant');
  });
});

describe('ChatSidePanel sheet behavior below lg', () => {
  it('is inert while closed below the lg breakpoint', async () => {
    stubMatchMedia({ belowLg: true });
    await renderPanel({ open: false });
    const aside = container.querySelector('aside');
    expect(aside?.hasAttribute('inert')).toBe(true);
    expect(aside?.getAttribute('aria-hidden')).toBe('true');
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

  it('stays live on desktop even when closed', async () => {
    stubMatchMedia({ belowLg: false });
    await renderPanel({ open: false });
    const aside = container.querySelector('aside');
    expect(aside?.hasAttribute('inert')).toBe(false);
  });
});
