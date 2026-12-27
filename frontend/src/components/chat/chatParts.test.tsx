// @vitest-environment jsdom
/* ConfirmCard and OrderPlacedCard pins. The static-markup tests pin the bill
   order, the over-2000 acknowledge gate, the tracking-link sanitization and
   the live status line. The restyle in this increment renamed the place
   button to "Yes, place order" and replaced "Cancel checkout" (which sent
   "no") with "Change something" (which sends the change message "change
   something", an edit that never places an order); the string assertions below
   were updated deliberately in the same increment, and the jsdom click tests
   pin the exact sent text. */

import { act } from 'react';
import { createRoot, type Root } from 'react-dom/client';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { renderToStaticMarkup } from 'react-dom/server';
import type { OrderPlacedEvent, OrderStatusEvent } from '../../types';
import type { ConfirmState } from '../../state/chatReducer';
import { ConfirmCard, OrderPlacedCard } from './chatParts';

(globalThis as { IS_REACT_ACT_ENVIRONMENT?: boolean }).IS_REACT_ACT_ENVIRONMENT = true;

function confirmFixture(overrides: Partial<ConfirmState> = {}): ConfirmState {
  return {
    confirmation_id: 'c1',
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
    over_2000: false,
    requires_ack: false,
    expires_at: '2026-12-22T10:05:00Z',
    restaurant_id: 'R001',
    restaurant_name: 'Meghana Foods',
    warnings: [],
    acknowledged: false,
    ...overrides,
  };
}

function renderConfirm(confirm: ConfirmState): string {
  return renderToStaticMarkup(
    <ConfirmCard
      confirm={confirm}
      disabled={false}
      onSend={() => {}}
      onAcknowledge={() => {}}
    />,
  );
}

const PLACED: OrderPlacedEvent = {
  order_id: 'o1',
  status: 'PLACED',
  total_inr: 686,
  currency: 'INR',
  eta_minutes: 30,
  estimated_delivery_at: '2026-12-22T10:35:00Z',
  restaurant_name: 'Meghana Foods',
  tracking_url: null,
};

describe('ConfirmCard second-confirmation gate', () => {
  it('blocks the place-order action until the amount is acknowledged when requires_ack is set', () => {
    const html = renderConfirm(
      confirmFixture({ over_2000: true, requires_ack: true, total_inr: 3430, subtotal_inr: 3430, acknowledged: false }),
    );
    expect(html).toContain('Confirm amount');
    expect(html).not.toContain('Yes, place order');
  });

  it('shows the place-order action once the amount is acknowledged', () => {
    const html = renderConfirm(
      confirmFixture({ over_2000: true, requires_ack: true, total_inr: 3430, subtotal_inr: 3430, acknowledged: true }),
    );
    expect(html).toContain('Yes, place order');
  });

  it('keys the gate off requires_ack alone, not the over_2000 flag', () => {
    // The agent sets requires_ack exactly when the total is over the limit, so the
    // gate must follow requires_ack; an over_2000 flag without requires_ack does
    // not block the place action.
    const html = renderConfirm(confirmFixture({ over_2000: true, requires_ack: false, acknowledged: false }));
    expect(html).toContain('Yes, place order');
    expect(html).not.toContain('Confirm amount');
  });

  it('always renders the full bill before any place action', () => {
    const html = renderConfirm(confirmFixture({ requires_ack: false }));
    const billIndex = html.indexOf('Item total');
    const placeIndex = html.indexOf('Yes, place order');
    expect(billIndex).toBeGreaterThan(-1);
    expect(placeIndex).toBeGreaterThan(billIndex);
    expect(html).toContain('All amounts in INR');
  });
});

describe('OrderPlacedCard tracking link', () => {
  it('renders an http(s) tracking_url as a link', () => {
    const html = renderToStaticMarkup(
      <OrderPlacedCard order={{ ...PLACED, tracking_url: 'https://example.test/t/1' }} onViewOrders={() => {}} />,
    );
    expect(html).toContain('href="https://example.test/t/1"');
  });

  it('renders a non-http tracking_url as plain text, never as an href', () => {
    const html = renderToStaticMarkup(
      <OrderPlacedCard order={{ ...PLACED, tracking_url: 'javascript:alert(1)' }} onViewOrders={() => {}} />,
    );
    expect(html).not.toContain('href="javascript:');
    expect(html).toContain('Tracking reference');
  });
});

describe('OrderPlacedCard live tracking line', () => {
  const liveFrame = (overrides: Partial<OrderStatusEvent> = {}): OrderStatusEvent => ({
    order_id: 'o1',
    status: 'ACCEPTED',
    at: '2026-12-22T10:02:00Z',
    eta_minutes_remaining: 28,
    is_terminal: false,
    ...overrides,
  });

  function renderCard(liveStatus: OrderStatusEvent | null): string {
    return renderToStaticMarkup(
      <OrderPlacedCard order={PLACED} liveStatus={liveStatus} onViewOrders={() => {}} />,
    );
  }

  it('renders the status word and remaining ETA when the frame matches the placed order', () => {
    const html = renderCard(liveFrame({ status: 'OUT_FOR_DELIVERY', eta_minutes_remaining: 12 }));
    expect(html).toContain('Live tracking');
    expect(html).toContain('Out for delivery');
    expect(html).toContain('12 min remaining');
  });

  it('shows the terminal treatment without the ETA when is_terminal is true', () => {
    const html = renderCard(
      liveFrame({ status: 'DELIVERED', is_terminal: true, eta_minutes_remaining: 0 }),
    );
    expect(html).toContain('Live tracking');
    expect(html).toContain('Delivered');
    expect(html).not.toContain('min remaining');
  });

  it('shows the cancelled word without the ETA for a terminal cancellation', () => {
    const html = renderCard(liveFrame({ status: 'CANCELLED', is_terminal: true }));
    expect(html).toContain('Cancelled');
    expect(html).not.toContain('min remaining');
  });

  it('does not render the line when the order_id does not match the placed order', () => {
    const html = renderCard(liveFrame({ order_id: 'o999' }));
    expect(html).not.toContain('Live tracking');
    // The live region itself stays mounted so the first real frame is announced.
    expect(html).toContain('aria-live="polite"');
  });

  it('renders no line when there is no live status frame, but keeps the region mounted', () => {
    const html = renderCard(null);
    expect(html).not.toContain('Live tracking');
    expect(html).toContain('aria-live="polite"');
    const withoutProp = renderToStaticMarkup(
      <OrderPlacedCard order={PLACED} onViewOrders={() => {}} />,
    );
    expect(withoutProp).not.toContain('Live tracking');
    expect(withoutProp).toContain('aria-live="polite"');
  });

  it('updates the line when a new order.status frame arrives', () => {
    const first = renderCard(liveFrame({ status: 'ACCEPTED', eta_minutes_remaining: 28 }));
    const second = renderCard(liveFrame({ status: 'PREPARING', eta_minutes_remaining: 20 }));
    expect(first).toContain('Accepted');
    expect(first).toContain('28 min remaining');
    expect(second).toContain('Preparing');
    expect(second).toContain('20 min remaining');
    expect(second).not.toContain('Accepted');
  });

  it('shows the static status row only until a matching live frame exists', () => {
    const staticHtml = renderCard(null);
    expect(staticHtml).toContain('>Status<');
    expect(staticHtml).toContain('>Placed<');
    const liveHtml = renderCard(liveFrame({ status: 'PREPARING' }));
    expect(liveHtml).not.toContain('>Status<');
    expect(liveHtml).not.toContain('>Placed<');
    expect(liveHtml).toContain('Live tracking');
  });

  it('never shows two disagreeing statuses on the card', () => {
    const html = renderCard(liveFrame({ status: 'CANCELLED', is_terminal: true }));
    expect(html).toContain('Cancelled');
    expect(html).not.toContain('>Placed<');
    expect(html).not.toContain('>Status<');
  });
});

describe('ConfirmCard restyled actions (click behavior)', () => {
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
  });

  async function renderCard(
    confirm: ConfirmState,
    onSend: (text: string) => void,
    onAcknowledge: () => void = () => {},
  ): Promise<void> {
    await act(async () => {
      root.render(
        <ConfirmCard
          confirm={confirm}
          disabled={false}
          onSend={onSend}
          onAcknowledge={onAcknowledge}
        />,
      );
    });
  }

  function buttonWithText(text: string): HTMLButtonElement | undefined {
    return Array.from(container.querySelectorAll('button')).find(
      (candidate) => candidate.textContent === text,
    );
  }

  it('sends exactly "yes" from the place-order button', async () => {
    const onSend = vi.fn();
    await renderCard(confirmFixture(), onSend);
    const button = buttonWithText('Yes, place order');
    if (!button) {
      throw new Error('missing place-order button');
    }
    await act(async () => {
      button.click();
    });
    expect(onSend).toHaveBeenCalledTimes(1);
    expect(onSend).toHaveBeenCalledWith('yes');
  });

  it('sends the change message, never "yes", from the change button', async () => {
    const onSend = vi.fn();
    await renderCard(confirmFixture(), onSend);
    const button = buttonWithText('Change something');
    if (!button) {
      throw new Error('missing change button');
    }
    await act(async () => {
      button.click();
    });
    expect(onSend).toHaveBeenCalledTimes(1);
    expect(onSend).toHaveBeenCalledWith('change something');
    expect(onSend).not.toHaveBeenCalledWith('yes');
  });

  it('keeps the over-2000 gate: no place button until the amount is acknowledged', async () => {
    const onSend = vi.fn();
    const onAcknowledge = vi.fn();
    await renderCard(
      confirmFixture({
        over_2000: true,
        requires_ack: true,
        total_inr: 3430,
        subtotal_inr: 3430,
      }),
      onSend,
      onAcknowledge,
    );
    expect(buttonWithText('Yes, place order')).toBeUndefined();
    const acknowledge = buttonWithText('Confirm amount, ₹3,430');
    if (!acknowledge) {
      throw new Error('missing acknowledge button');
    }
    await act(async () => {
      acknowledge.click();
    });
    expect(onAcknowledge).toHaveBeenCalledTimes(1);
    expect(onSend).not.toHaveBeenCalled();
  });
});

describe('ConfirmCard check badges', () => {
  it('renders the diet badge from the item veg types', () => {
    const veg = renderConfirm(confirmFixture());
    expect(veg).toContain('>Veg<');
    const egg = renderConfirm(
      confirmFixture({
        items: [
          {
            dish_id: 'D0001',
            name: 'Egg Dosa',
            veg_type: 'egg',
            jain_friendly: false,
            allergens: ['egg'],
            quantity: 1,
            unit_price_inr: 100,
            line_total_inr: 100,
          },
        ],
      }),
    );
    expect(egg).toContain('Veg + egg');
    const nonveg = renderConfirm(
      confirmFixture({
        items: [
          {
            dish_id: 'D0002',
            name: 'Chicken Biryani',
            veg_type: 'nonveg',
            jain_friendly: false,
            allergens: [],
            quantity: 1,
            unit_price_inr: 300,
            line_total_inr: 300,
          },
        ],
      }),
    );
    expect(nonveg).toContain('Non-veg');
  });

  it('renders the budget badge from the over_2000 flag', () => {
    expect(renderConfirm(confirmFixture())).toContain('Within ₹2,000');
    expect(
      renderConfirm(confirmFixture({ over_2000: true, requires_ack: true })),
    ).toContain('Over ₹2,000');
  });

  it('renders the restaurant name and the ETA badge in the header', () => {
    const html = renderConfirm(confirmFixture());
    expect(html).toContain('Meghana Foods');
    expect(html).toContain('ETA 30 min');
  });
});

describe('OrderPlacedCard mascot', () => {
  it('renders the celebrating mascot with an accessible name', () => {
    const html = renderToStaticMarkup(
      <OrderPlacedCard order={PLACED} onViewOrders={() => {}} />,
    );
    expect(html).toContain('Genie celebrating');
  });
});
