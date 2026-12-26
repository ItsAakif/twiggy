// @vitest-environment jsdom
/* OrdersView tests with the orders API mocked: loading skeletons, the
   illustrated empty state, the derived timeline per status, the cancelled
   state, the two-step cancel flow and the on-demand refresh. StatusTimeline is
   also unit-tested directly for every status through static markup. */

import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { renderToStaticMarkup } from 'react-dom/server';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ordersApi } from '../api/endpoints';
import { StatusTimeline } from '../components/orders/StatusTimeline';
import type { OrderStatus, OrderView } from '../types';
import { OrdersView } from './OrdersView';

vi.mock('../api/endpoints', () => ({
  ordersApi: {
    list: vi.fn(),
    get: vi.fn(),
    cancel: vi.fn(),
  },
}));

const api = vi.mocked(ordersApi);

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

function orderFixture(overrides: Partial<OrderView> = {}): OrderView {
  return {
    order_id: 'o1234567890',
    confirmation_id: 'c1',
    restaurant_id: 'R001',
    restaurant_name: 'Meghana Foods',
    status: 'PREPARING',
    items: [
      {
        dish_id: 'D0001',
        name: 'Mysore Masala Dosa',
        veg_type: 'veg',
        jain_friendly: false,
        allergens: [],
        quantity: 2,
        unit_price_inr: 343,
        line_total_inr: 686,
      },
    ],
    item_count: 2,
    subtotal_inr: 686,
    delivery_fee_inr: 0,
    total_inr: 686,
    currency: 'INR',
    eta_minutes: 30,
    eta_minutes_remaining: 20,
    promised_by: '2026-12-22T10:35:00Z',
    travel_km: 4.2,
    delivery_address: '12 Test Street',
    delivery_lat: 12.9,
    delivery_lng: 77.6,
    schedule: {
      placed_at: '2026-12-22T10:00:00Z',
      accepted_at: '2026-12-22T10:01:00Z',
      preparing_at: '2026-12-22T10:03:00Z',
      out_for_delivery_at: '2026-12-22T10:15:00Z',
      delivered_at: '2026-12-22T10:35:00Z',
    },
    placed_at: '2026-12-22T10:00:00Z',
    cancelled_at: null,
    cancellable: true,
    is_terminal: false,
    warnings: [],
    ...overrides,
  };
}

describe('StatusTimeline derivation', () => {
  const cases: [OrderStatus, number, string][] = [
    ['PLACED', 0, 'Placed'],
    ['ACCEPTED', 1, 'Accepted'],
    ['PREPARING', 2, 'Preparing'],
    ['OUT_FOR_DELIVERY', 3, 'Out for delivery'],
    ['DELIVERED', 4, 'Delivered'],
  ];

  it('marks the steps before the status done and the status current', () => {
    for (const [status, doneCount, currentLabel] of cases) {
      const html = renderToStaticMarkup(<StatusTimeline status={status} />);
      expect((html.match(/data-state="done"/g) ?? []).length).toBe(doneCount);
      expect((html.match(/data-state="current"/g) ?? []).length).toBe(1);
      expect(html).toContain(`${currentLabel}, Current`);
      expect(html).toContain('aria-current="step"');
    }
  });

  it('renders a distinct cancelled state instead of the progression', () => {
    const html = renderToStaticMarkup(<StatusTimeline status="CANCELLED" />);
    expect(html).toContain('Cancelled');
    expect(html).not.toContain('data-state');
    expect(html).not.toContain('Out for delivery');
  });

  it('shows the remaining ETA when etaMinutes is provided', () => {
    const html = renderToStaticMarkup(
      <StatusTimeline status="PREPARING" etaMinutes={12} />,
    );
    expect(html).toContain('12 min remaining');
  });

  it('hides the ETA note for a delivered order', () => {
    const html = renderToStaticMarkup(
      <StatusTimeline status="DELIVERED" etaMinutes={0} />,
    );
    expect(html).not.toContain('min remaining');
  });
});

let container: HTMLDivElement;
let root: Root;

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

async function renderView(): Promise<void> {
  await act(async () => {
    root.render(<OrdersView />);
  });
}

function buttonWithText(text: string): HTMLButtonElement {
  const button = Array.from(container.querySelectorAll('button')).find(
    (candidate) => candidate.textContent === text,
  );
  if (!button) {
    throw new Error(`missing button ${text}`);
  }
  return button;
}

describe('OrdersView', () => {
  it('shows skeletons while loading and then the order cards', async () => {
    let resolveList: (orders: OrderView[]) => void = () => {};
    api.list.mockImplementation(
      () =>
        new Promise<OrderView[]>((resolve) => {
          resolveList = resolve;
        }),
    );
    await renderView();
    expect(container.querySelector('[aria-label="Loading orders"]')).not.toBeNull();
    await act(async () => {
      resolveList([orderFixture()]);
    });
    expect(container.querySelector('[aria-label="Loading orders"]')).toBeNull();
    expect(container.textContent).toContain('Meghana Foods');
    expect(container.textContent).toContain('Order o1234567');
  });

  it('renders the derived timeline for the order status', async () => {
    api.list.mockResolvedValue([orderFixture({ status: 'PREPARING' })]);
    await renderView();
    const done = Array.from(container.querySelectorAll('[data-state="done"]'));
    expect(done).toHaveLength(2);
    expect(done[0].textContent).toContain('Placed');
    expect(done[1].textContent).toContain('Accepted');
    const current = container.querySelector('[data-state="current"]');
    expect(current?.textContent).toContain('Preparing');
    expect(container.textContent).toContain('20 min remaining');
  });

  it('renders a distinct cancelled state for a cancelled order', async () => {
    api.list.mockResolvedValue([
      orderFixture({
        status: 'CANCELLED',
        is_terminal: true,
        cancellable: false,
        cancelled_at: '2026-12-22T10:05:00Z',
      }),
    ]);
    await renderView();
    expect(container.textContent).toContain('Cancelled');
    expect(container.querySelector('[data-state]')).toBeNull();
    expect(container.textContent).not.toContain('Out for delivery');
  });

  it('arms the cancel action first and acts on the second click', async () => {
    api.list.mockResolvedValue([orderFixture({ cancellable: true })]);
    api.cancel.mockResolvedValue(
      orderFixture({
        status: 'CANCELLED',
        is_terminal: true,
        cancellable: false,
        cancelled_at: '2026-12-22T10:05:00Z',
      }),
    );
    await renderView();
    await act(async () => {
      buttonWithText('Cancel order').click();
    });
    // Armed only: the API is not called until the second click confirms.
    expect(api.cancel).not.toHaveBeenCalled();
    expect(buttonWithText('Confirm cancellation')).toBeDefined();
    await act(async () => {
      buttonWithText('Confirm cancellation').click();
    });
    expect(api.cancel).toHaveBeenCalledWith('o1234567890');
    expect(container.textContent).toContain('Cancelled');
  });

  it('keeps the order when the armed cancel is dismissed', async () => {
    api.list.mockResolvedValue([orderFixture({ cancellable: true })]);
    await renderView();
    await act(async () => {
      buttonWithText('Cancel order').click();
    });
    await act(async () => {
      buttonWithText('Keep order').click();
    });
    expect(api.cancel).not.toHaveBeenCalled();
    expect(buttonWithText('Cancel order')).toBeDefined();
  });

  it('refreshes a single order on demand', async () => {
    api.list.mockResolvedValue([orderFixture({ status: 'ACCEPTED' })]);
    api.get.mockResolvedValue(orderFixture({ status: 'OUT_FOR_DELIVERY' }));
    await renderView();
    const before = container.querySelector('[data-state="current"]');
    expect(before?.textContent).toContain('Accepted');
    await act(async () => {
      buttonWithText('Refresh status').click();
    });
    expect(api.get).toHaveBeenCalledWith('o1234567890');
    const after = container.querySelector('[data-state="current"]');
    expect(after?.textContent).toContain('Out for delivery');
  });

  it('renders the illustrated empty state when there are no orders', async () => {
    api.list.mockResolvedValue([]);
    await renderView();
    expect(container.textContent).toContain('No orders yet');
    expect(container.querySelector('img')).not.toBeNull();
  });

  it('shows an alert when the list call fails', async () => {
    api.list.mockRejectedValue(new Error('network down'));
    await renderView();
    const alert = container.querySelector('[role="alert"]');
    expect(alert?.textContent).toContain('Something went wrong. Retry the action.');
  });
});
