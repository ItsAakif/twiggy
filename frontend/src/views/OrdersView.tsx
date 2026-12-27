// Orders view, restyled on the redesign primitives: order cards with the
// derived tracking timeline, skeleton loaders, an illustrated empty state and
// the same on-demand refresh. Statuses refresh on demand because the simulator
// computes status from elapsed time on read, so a refresh is the honest way to
// see progress. Legacy order classes are dropped: unlayered app.css rules
// would beat the Tailwind utilities.

import { useCallback, useEffect, useState } from 'react';
import { ordersApi } from '../api/endpoints';
import { toApiError } from '../api/http';
import { Illustration } from '../components/Illustration';
import { OrderCard } from '../components/orders/OrderCard';
import { Button, Skeleton } from '../components/primitives';
import { cn } from '../components/primitives/utils';
import type { OrderView } from '../types';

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
    <section aria-label="Your orders" className="mx-auto flex max-w-[720px] flex-col gap-3">
      <div
        className={[
          'flex flex-wrap items-center justify-between gap-2 pb-3',
          'border-b border-[var(--color-border)]',
        ].join(' ')}
      >
        <h1 className="text-xl font-bold">Your orders</h1>
        <Button
          variant="secondary"
          size="sm"
          onClick={() => void load()}
          disabled={loading}
        >
          Refresh statuses
        </Button>
      </div>

      {error ? (
        <p
          role="alert"
          className={cn(
            'rounded-[var(--radius-md)] border border-[var(--color-nonveg)]',
            'px-3 py-2 text-sm text-[var(--color-nonveg)]',
          )}
        >
          {error}
        </p>
      ) : null}

      {loading && orders === null ? (
        <div role="status" aria-label="Loading orders" className="flex flex-col gap-3">
          <Skeleton className="h-28 w-full" />
          <Skeleton className="h-28 w-full" />
        </div>
      ) : null}

      {!loading && orders !== null && orders.length === 0 ? (
        <div className="flex flex-col items-center gap-3 py-8 text-center">
          <Illustration
            name="empty-orders"
            className="h-40 w-40"
            title="No orders yet"
          />
          <p className="text-sm text-[var(--text-muted)]">
            No orders yet. Ask Genie for something, or browse restaurants.
          </p>
        </div>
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
