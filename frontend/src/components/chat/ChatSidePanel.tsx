// Tabbed right panel for the flagship chat view: the Cart tab renders the
// existing cart panel content (extracted as CartPanelContent, checkout flow
// included) and the Orders tab lists recent orders through the existing
// orders api with loading, error and empty states. On desktop it takes the
// sticky right column frame the cart panel uses; below lg it is a bottom
// sheet, inert while closed, closing on Escape. Tabs follow the ARIA tabs
// pattern: arrow keys move the selection and focus, aria-selected pins the
// active tab.

import { useCallback, useEffect, useState, type KeyboardEvent } from 'react';
import { ordersApi } from '../../api/endpoints';
import { toApiError } from '../../api/http';
import type { OrderView } from '../../types';
import { formatEta, statusLabel } from '../../utils/format';
import { formatInr } from '../../utils/money';
import { useMediaQuery } from '../../utils/useMediaQuery';
import { CartPanelContent } from '../CartPanel';
import { Button, Skeleton } from '../primitives';
import { cn } from '../primitives/utils';

type TabId = 'cart' | 'orders';

const TABS: { id: TabId; label: string }[] = [
  { id: 'cart', label: 'Cart' },
  { id: 'orders', label: 'Orders' },
];

function OrdersTab({ onViewOrders }: { onViewOrders: () => void }) {
  const [orders, setOrders] = useState<OrderView[] | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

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

  if (loading && orders === null) {
    return (
      <div role="status" aria-label="Loading orders" className="flex flex-col gap-3">
        <Skeleton className="h-20 w-full" />
        <Skeleton className="h-20 w-full" />
      </div>
    );
  }

  if (error) {
    return (
      <div className="flex flex-col gap-2">
        <p role="alert" className="text-sm text-[var(--color-nonveg)]">
          {error}
        </p>
        <div>
          <Button variant="secondary" size="sm" onClick={() => void load()}>
            Retry loading orders
          </Button>
        </div>
      </div>
    );
  }

  if (orders !== null && orders.length === 0) {
    return (
      <p className="text-sm text-[var(--text-muted)]">
        No orders yet. Ask Genie for something, or browse restaurants.
      </p>
    );
  }

  return (
    <div className="flex flex-col gap-3">
      <ul className="m-0 flex list-none flex-col gap-2 p-0">
        {orders?.map((order) => (
          <li
            key={order.order_id}
            className="rounded-[var(--radius-md)] border border-[var(--color-border)] p-3"
          >
            <p className="text-sm font-medium text-[var(--text)]">
              {order.restaurant_name ?? 'Restaurant'}
            </p>
            <p className="text-xs text-[var(--text-muted)]">
              {statusLabel(order.status)}, {formatInr(order.total_inr)}, ETA{' '}
              {formatEta(order.eta_minutes_remaining)}
            </p>
          </li>
        ))}
      </ul>
      <div>
        <Button variant="secondary" size="sm" onClick={onViewOrders}>
          View all orders
        </Button>
      </div>
    </div>
  );
}

export function ChatSidePanel({
  open,
  onClose,
  onViewOrders,
}: {
  open: boolean;
  onClose: () => void;
  onViewOrders: () => void;
}) {
  const [tab, setTab] = useState<TabId>('cart');
  // Below lg the panel is an off-screen sheet while closed; inert keeps its
  // controls out of the tab order. On desktop it is always live.
  const belowLg = useMediaQuery('(max-width: 1023px)');
  const panelHidden = belowLg && !open;

  // Escape closes the sheet below lg, matching the cart panel.
  useEffect(() => {
    if (!open || !belowLg) {
      return;
    }
    const onKeyDown = (event: globalThis.KeyboardEvent) => {
      if (event.key === 'Escape') {
        onClose();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [open, belowLg, onClose]);

  function onTabKeyDown(event: KeyboardEvent<HTMLButtonElement>, index: number): void {
    if (event.key !== 'ArrowRight' && event.key !== 'ArrowLeft') {
      return;
    }
    event.preventDefault();
    const step = event.key === 'ArrowRight' ? 1 : TABS.length - 1;
    const next = TABS[(index + step) % TABS.length];
    setTab(next.id);
    document.getElementById(`chat-panel-tab-${next.id}`)?.focus();
  }

  return (
    <aside
      className={cn(
        [
          'fixed bottom-0 left-0 right-0 z-20 flex max-h-[75vh] flex-col gap-3',
          'overflow-y-auto rounded-t-[var(--radius-xl)] p-4 pb-20',
          'border-t border-[var(--color-border-control)] bg-[var(--surface)]',
          'shadow-[var(--shadow-2)] transition-transform duration-200 ease-out',
        ].join(' '),
        [
          'md:bottom-0 md:left-auto md:right-0 md:top-14 md:w-[min(380px,92vw)]',
          'md:max-h-none md:rounded-t-none md:border-l md:border-t-0 md:pb-4',
        ].join(' '),
        [
          'lg:sticky lg:top-14 lg:max-h-[calc(100vh-3.5rem)] lg:w-auto',
          'lg:translate-x-0 lg:translate-y-0 lg:rounded-none lg:border-l',
          'lg:border-[var(--color-border)] lg:pb-4 lg:shadow-none',
        ].join(' '),
        open
          ? 'translate-y-0 md:translate-x-0'
          : 'translate-y-full md:translate-y-0 md:translate-x-full',
      )}
      aria-label="Cart and orders"
      aria-hidden={panelHidden}
      inert={panelHidden}
    >
      <div
        className={[
          'flex items-center justify-between gap-2 pb-3',
          'border-b border-[var(--color-border)]',
        ].join(' ')}
      >
        <div role="tablist" aria-label="Cart and orders" className="flex gap-1">
          {TABS.map((item, index) => {
            const selected = tab === item.id;
            return (
              <button
                key={item.id}
                id={`chat-panel-tab-${item.id}`}
                type="button"
                role="tab"
                aria-selected={selected}
                aria-controls={`chat-panel-panel-${item.id}`}
                tabIndex={selected ? 0 : -1}
                onClick={() => setTab(item.id)}
                onKeyDown={(event) => onTabKeyDown(event, index)}
                className={cn(
                  'min-h-11 rounded-[var(--radius-full)] px-4 text-sm font-medium',
                  'focus-visible:outline-2 focus-visible:outline-[var(--brand-strong)]',
                  selected
                    ? 'bg-[var(--color-action)] text-[var(--color-on-action)]'
                    : 'text-[var(--text-muted)] hover:text-[var(--text)]',
                )}
              >
                {item.label}
              </button>
            );
          })}
        </div>
        <Button variant="ghost" size="sm" className="lg:hidden" onClick={onClose}>
          Close
        </Button>
      </div>

      <div
        role="tabpanel"
        id={`chat-panel-panel-${tab}`}
        aria-labelledby={`chat-panel-tab-${tab}`}
        className="flex flex-col gap-3"
      >
        {tab === 'cart' ? (
          <CartPanelContent onViewOrders={onViewOrders} />
        ) : (
          <OrdersTab onViewOrders={onViewOrders} />
        )}
      </div>
    </aside>
  );
}
