import { describe, expect, it } from 'vitest';
import { renderToStaticMarkup } from 'react-dom/server';
import type { OrderPlacedEvent, OrderStatusEvent } from '../../types';
import type { ConfirmState } from '../../state/chatReducer';
import { ConfirmCard, OrderPlacedCard } from './chatParts';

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
    expect(html).not.toContain('Place order');
  });

  it('shows the place-order action once the amount is acknowledged', () => {
    const html = renderConfirm(
      confirmFixture({ over_2000: true, requires_ack: true, total_inr: 3430, subtotal_inr: 3430, acknowledged: true }),
    );
    expect(html).toContain('Place order');
  });

  it('keys the gate off requires_ack alone, not the over_2000 flag', () => {
    // The agent sets requires_ack exactly when the total is over the limit, so the
    // gate must follow requires_ack; an over_2000 flag without requires_ack does
    // not block the place action.
    const html = renderConfirm(confirmFixture({ over_2000: true, requires_ack: false, acknowledged: false }));
    expect(html).toContain('Place order');
    expect(html).not.toContain('Confirm amount');
  });

  it('always renders the full bill before any place action', () => {
    const html = renderConfirm(confirmFixture({ requires_ack: false }));
    const billIndex = html.indexOf('Item total');
    const placeIndex = html.indexOf('Place order');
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
