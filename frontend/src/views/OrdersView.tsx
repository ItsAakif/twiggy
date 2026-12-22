// Orders view: the user's orders with the computed status, the lifecycle stepper,
// and a two-step cancel action while the server says the order is cancellable.
// Statuses refresh on demand because the simulator computes status from elapsed
// time on read, so a refresh is the honest way to see progress.

import { useCallback, useEffect, useState } from 'react';
import { ordersApi } from '../api/endpoints';
import { toApiError } from '../api/http';
import { Button, ErrorText, StateText } from '../components/ui';
import type { OrderStatus, OrderView } from '../types';
import { formatDayTime, formatEta, shortId, statusLabel } from '../utils/format';
import { formatInr } from '../utils/money';

const STEPS: { status: OrderStatus; label: string; at: keyof OrderView['schedule'] }[] = [
  { status: 'PLACED', label: 'Placed', at: 'placed_at' },
  { status: 'ACCEPTED', label: 'Accepted', at: 'accepted_at' },
  { status: 'PREPARING', label: 'Preparing', at: 'preparing_at' },
  { status: 'OUT_FOR_DELIVERY', label: 'Out for delivery', at: 'out_for_delivery_at' },
  { status: 'DELIVERED', label: 'Delivered', at: 'delivered_at' },
];

function OrderStepper({ order }: { order: OrderView }) {
  const currentIndex = STEPS.findIndex((step) => step.status === order.status);
  return (
    <ol className="stepper" aria-label="Order progress">
      {STEPS.map((step, index) => {
        const state =
          index < currentIndex ? 'completed' : index === currentIndex ? 'active' : 'upcoming';
        return (
          <li key={step.status} className={`step step-${state}`}>
            <span className="step-marker" aria-hidden="true">
              {state === 'completed' ? (
                <svg width="12" height="12" viewBox="0 0 12 12">
                  <path
                    d="M2 6.5 L4.8 9 L10 3.5"
                    fill="none"
                    stroke="currentColor"
                    strokeWidth="2"
                    strokeLinecap="round"
                    strokeLinejoin="round"
                  />
                </svg>
              ) : (
                index + 1
              )}
            </span>
            <span className="step-label">
              {step.label}
              {state === 'active' ? ', Current' : ''}
              {state === 'completed' ? ', Done' : ''}
            </span>
            <span className="step-time tnum">{formatDayTime(order.schedule[step.at])}</span>
          </li>
        );
      })}
    </ol>
  );
}

function OrderCard({
  order,
  busy,
  onCancel,
  onRefresh,
}: {
  order: OrderView;
  busy: boolean;
  onCancel: (order: OrderView) => Promise<void>;
  onRefresh: (order: OrderView) => Promise<void>;
}) {
  // Cancelling is destructive, so it takes two steps, mirroring the double
  // confirmation needed to place an order: the first click arms, the second acts.
  const [cancelArmed, setCancelArmed] = useState(false);

  return (
    <article className="card order-card">
      <div className="order-card-top">
        <div>
          <h2 className="title-md">Order {shortId(order.order_id)}</h2>
          <p className="body-sm muted">
            {order.restaurant_name ?? order.restaurant_id}, placed{' '}
            {formatDayTime(order.placed_at)}
          </p>
        </div>
        <p className="label-md">{statusLabel(order.status)}</p>
      </div>

      <p className="body-sm">
        {order.item_count} {order.item_count === 1 ? 'item' : 'items'}, total{' '}
        <span className="price tnum">{formatInr(order.total_inr)}</span>
      </p>
      <p className="hint">All amounts in {order.currency}.</p>

      <p className="body-sm muted">
        {order.items.map((item) => `${item.name} x ${item.quantity}`).join(', ')}
      </p>

      {order.status === 'CANCELLED' ? (
        <p className="warning-text">
          Cancelled{order.cancelled_at ? ` at ${formatDayTime(order.cancelled_at)}` : ''}.
        </p>
      ) : (
        <OrderStepper order={order} />
      )}

      {!order.is_terminal && order.status !== 'CANCELLED' ? (
        <p className="hint tnum">
          {formatEta(order.eta_minutes_remaining)} remaining, arriving by{' '}
          {formatDayTime(order.promised_by)}.
        </p>
      ) : null}

      <div className="button-row">
        {!order.is_terminal && order.status !== 'CANCELLED' ? (
          <Button
            variant="secondary"
            className="btn-small"
            disabled={busy}
            onClick={() => void onRefresh(order)}
          >
            Refresh status
          </Button>
        ) : null}
        {order.cancellable && !cancelArmed ? (
          <Button
            variant="danger"
            className="btn-small"
            disabled={busy}
            onClick={() => setCancelArmed(true)}
          >
            Cancel order
          </Button>
        ) : null}
        {order.cancellable && cancelArmed ? (
          <>
            <Button
              variant="danger"
              className="btn-small"
              disabled={busy}
              onClick={() => {
                setCancelArmed(false);
                void onCancel(order);
              }}
            >
              Confirm cancellation
            </Button>
            <Button
              variant="secondary"
              className="btn-small"
              disabled={busy}
              onClick={() => setCancelArmed(false)}
            >
              Keep order
            </Button>
          </>
        ) : null}
      </div>
    </article>
  );
}

export function OrdersView() {
  const [orders, setOrders] = useState<OrderView[] | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busyId, setBusyId] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setOrders(await ordersApi.list());
    } catch (cause) {
      setError(toApiError(cause).message);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  function replaceOrder(updated: OrderView): void {
    setOrders((current) =>
      current
        ? current.map((item) => (item.order_id === updated.order_id ? updated : item))
        : current,
    );
  }

  async function onCancel(order: OrderView): Promise<void> {
    setBusyId(order.order_id);
    setError(null);
    try {
      replaceOrder(await ordersApi.cancel(order.order_id));
    } catch (cause) {
      setError(toApiError(cause).message);
    } finally {
      setBusyId(null);
    }
  }

  async function onRefreshOne(order: OrderView): Promise<void> {
    setBusyId(order.order_id);
    setError(null);
    try {
      replaceOrder(await ordersApi.get(order.order_id));
    } catch (cause) {
      setError(toApiError(cause).message);
    } finally {
      setBusyId(null);
    }
  }

  return (
    <section aria-label="Your orders">
      <div className="row space-between section-title">
        <h1 className="headline-md">Your orders</h1>
        <Button variant="secondary" className="btn-small" onClick={() => void load()} disabled={loading}>
          Refresh statuses
        </Button>
      </div>

      {error ? <ErrorText message={error} /> : null}

      {loading && orders === null ? <StateText>Loading orders...</StateText> : null}

      {!loading && orders !== null && orders.length === 0 ? (
        <StateText>No orders yet. Ask Genie for something, or browse restaurants.</StateText>
      ) : null}

      {orders?.map((order) => (
        <OrderCard
          key={order.order_id}
          order={order}
          busy={busyId === order.order_id}
          onCancel={onCancel}
          onRefresh={onRefreshOne}
        />
      ))}
    </section>
  );
}
