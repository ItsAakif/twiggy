// Persistent cart panel restyled on the redesign primitives: a sticky column
// on desktop, a bottom sheet on mobile (a right drawer on tablet), line items
// with quantity steppers, the itemized bill through the shared BillRows, and
// the REST checkout (preview mints a confirmation, place consumes it). Any
// cart edit clears the preview because the server binds the confirmation to
// the cart hash. Above the confirmation threshold the place button stays
// behind a distinct second confirmation state, mirroring the chat flow.
//
// The panel body is exported as CartPanelContent so the chat side panel can
// render the same cart content inside its Cart tab. CartPanel itself keeps
// the responsive sheet or column frame, the header and the close behavior.

import { useEffect, useState } from 'react';
import { ordersApi } from '../api/endpoints';
import { toApiError } from '../api/http';
import { useCart } from '../state/cart';
import type { ConfirmationView, OrderView } from '../types';
import { formatClock, vegTypeLabel, warningText } from '../utils/format';
import { billRows, formatInr } from '../utils/money';
import { useMediaQuery } from '../utils/useMediaQuery';
import { BillRows } from './BillRows';
import { Illustration } from './Illustration';
import { QuantityStepper } from './menu/QuantityStepper';
import { Badge, Button, Card } from './primitives';
import { cn } from './primitives/utils';

export function CartPanelContent({ onViewOrders }: { onViewOrders: () => void }) {
  const { cart, loading, error, refresh, setQuantity, removeItem, clear } = useCart();
  const [preview, setPreview] = useState<ConfirmationView | null>(null);
  const [acknowledged, setAcknowledged] = useState(false);
  const [placing, setPlacing] = useState(false);
  const [placedOrder, setPlacedOrder] = useState<OrderView | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [busyLine, setBusyLine] = useState<string | null>(null);

  const cartVersion = cart?.version ?? 0;
  // A cart change invalidates the minted confirmation server-side (hash change),
  // so the local preview must not outlive the cart it was minted from.
  useEffect(() => {
    setPreview(null);
    setAcknowledged(false);
  }, [cartVersion]);

  async function onReview(): Promise<void> {
    setActionError(null);
    try {
      const next = await ordersApi.preview();
      setPreview(next);
      setAcknowledged(false);
    } catch (cause) {
      setActionError(toApiError(cause).message);
    }
  }

  async function onPlace(): Promise<void> {
    if (!preview) {
      return;
    }
    setPlacing(true);
    setActionError(null);
    try {
      const order = await ordersApi.place(preview.confirmation_id);
      setPlacedOrder(order);
      setPreview(null);
      await refresh();
    } catch (cause) {
      setActionError(toApiError(cause).message);
    } finally {
      setPlacing(false);
    }
  }

  async function onLineAction(dishId: string, action: () => Promise<unknown>): Promise<void> {
    setBusyLine(dishId);
    setActionError(null);
    try {
      await action();
    } catch (cause) {
      setActionError(toApiError(cause).message);
    } finally {
      setBusyLine(null);
    }
  }

  const isEmpty = !cart || cart.is_empty;
  const needsSecondAck = preview !== null && preview.over_2000 && !acknowledged;

  return (
    <>
      {loading && !cart ? (
        <p className="text-sm text-[var(--text-muted)]">Loading cart...</p>
      ) : null}

      {error ? (
        <div className="flex flex-col gap-2">
          <p role="alert" className="text-sm text-[var(--color-nonveg)]">
            {error.message}
          </p>
          <div>
            <Button variant="secondary" size="sm" onClick={() => void refresh()}>
              Retry loading cart
            </Button>
          </div>
        </div>
      ) : null}

      {actionError ? (
        <p role="alert" className="text-sm text-[var(--color-nonveg)]">
          {actionError}
        </p>
      ) : null}

      {placedOrder ? (
        <Card className="flex flex-col gap-2 p-4" aria-label="Order placed">
          <Illustration
            name="success"
            className="h-24 w-auto self-center"
            title="Order placed illustration"
          />
          <h3 className="text-base font-semibold text-[var(--text)]">Order placed</h3>
          <p className="text-sm text-[var(--text-muted)]">
            Order {placedOrder.order_id.slice(0, 8)} at{' '}
            {placedOrder.restaurant_name ?? 'the restaurant'},{' '}
            {formatInr(placedOrder.total_inr)}.
          </p>
          <p className="text-xs text-[var(--text-muted)]">
            All amounts in {placedOrder.currency}.
          </p>
          <div className="flex flex-wrap gap-2">
            <Button variant="secondary" size="sm" onClick={onViewOrders}>
              View orders
            </Button>
            <Button variant="ghost" size="sm" onClick={() => setPlacedOrder(null)}>
              Dismiss
            </Button>
          </div>
        </Card>
      ) : null}

      {cart && !isEmpty ? (
        <>
          <p className="text-sm text-[var(--text-muted)]">
            {cart.restaurant_name ?? 'Restaurant'}
            {cart.item_count === 1 ? ', 1 item' : `, ${cart.item_count} items`}
          </p>

          <ul className="flex flex-col">
            {cart.items.map((line) => (
              <li
                key={line.dish_id}
                className={[
                  'flex flex-wrap items-center justify-between gap-2 py-2',
                  'border-b border-[var(--color-border)]',
                ].join(' ')}
              >
                <div className="flex min-w-0 flex-col gap-1">
                  <span className="flex items-center gap-2">
                    <Badge
                      tone={
                        line.veg_type === 'nonveg'
                          ? 'nonveg'
                          : line.veg_type === 'egg'
                            ? 'warn'
                            : 'veg'
                      }
                    >
                      {vegTypeLabel(line.veg_type)}
                    </Badge>
                    <span className="truncate text-sm font-medium text-[var(--text)]">
                      {line.name}
                    </span>
                  </span>
                  <span className="text-xs tabular-nums text-[var(--text-muted)]">
                    {formatInr(line.unit_price_inr)} each, {formatInr(line.line_total_inr)}{' '}
                    total
                  </span>
                </div>
                <div
                  className="flex items-center gap-2"
                  role="group"
                  aria-label={`Quantity of ${line.name}`}
                >
                  <fieldset disabled={busyLine === line.dish_id} className="contents">
                    <QuantityStepper
                      value={line.quantity}
                      min={0}
                      itemName={line.name}
                      onChange={(next) => {
                        if (busyLine !== null) {
                          return;
                        }
                        void onLineAction(line.dish_id, () =>
                          next <= 0
                            ? removeItem(line.dish_id)
                            : setQuantity(line.dish_id, next),
                        );
                      }}
                    />
                  </fieldset>
                  <Button
                    variant="ghost"
                    size="sm"
                    className="text-[var(--color-nonveg)]"
                    aria-label={`Remove ${line.name} from cart`}
                    disabled={busyLine === line.dish_id}
                    onClick={() =>
                      void onLineAction(line.dish_id, () => removeItem(line.dish_id))
                    }
                  >
                    Remove
                  </Button>
                </div>
              </li>
            ))}
          </ul>

          {cart.warnings.map((warning, index) => (
            <p key={index} className="text-sm text-[var(--color-allergen)]">
              {warningText(warning)}
            </p>
          ))}

          <BillRows rows={billRows(cart)} currency={cart.currency} />

          {preview ? (
            <Card className="flex flex-col gap-3 p-4" aria-label="Order preview">
              <h3 className="text-base font-semibold text-[var(--text)]">Order preview</h3>
              <BillRows rows={billRows(preview)} currency={preview.currency} />
              <p className="text-xs text-[var(--text-muted)]">
                Confirm by {formatClock(preview.expires_at)}. Editing the cart starts a new
                preview.
              </p>
              {preview.warnings.map((warning, index) => (
                <p key={index} className="text-sm text-[var(--color-allergen)]">
                  {warningText(warning)}
                </p>
              ))}
              {needsSecondAck ? (
                <div
                  className={[
                    'flex flex-col gap-2 rounded-[var(--radius-md)] p-3',
                    'bg-[var(--color-surface-brand-tint)]',
                  ].join(' ')}
                >
                  <p className="text-sm text-[var(--text)]">
                    This order is {formatInr(preview.total_inr)}, above the{' '}
                    {formatInr(preview.budget_threshold_inr)} confirmation limit. Confirm
                    the amount again before placing it.
                  </p>
                  <div>
                    <Button
                      variant="secondary"
                      size="sm"
                      onClick={() => setAcknowledged(true)}
                    >
                      Confirm amount, {formatInr(preview.total_inr)}
                    </Button>
                  </div>
                </div>
              ) : (
                <div className="flex flex-wrap gap-2">
                  <Button
                    variant="primary"
                    disabled={placing}
                    onClick={() => void onPlace()}
                  >
                    {placing
                      ? 'Placing order...'
                      : `Place order, ${formatInr(preview.total_inr)}`}
                  </Button>
                  <Button
                    variant="secondary"
                    disabled={placing}
                    onClick={() => setPreview(null)}
                  >
                    Back to cart
                  </Button>
                </div>
              )}
            </Card>
          ) : (
            <div className="flex flex-wrap gap-2">
              <Button variant="primary" onClick={() => void onReview()}>
                Review order
              </Button>
              <Button
                variant="secondary"
                onClick={() => void onLineAction('all', () => clear())}
                disabled={busyLine !== null}
              >
                Clear cart
              </Button>
            </div>
          )}
        </>
      ) : cart && !loading && !error ? (
        <div className="flex flex-col items-center gap-3 py-6 text-center">
          <Illustration
            name="empty-cart"
            className="h-36 w-auto"
            title="Empty cart illustration"
          />
          <p className="text-sm text-[var(--text-muted)]">
            Your cart is empty. Ask Genie for something, or browse restaurants.
          </p>
        </div>
      ) : null}
    </>
  );
}

export function CartPanel({
  open,
  onClose,
  onViewOrders,
}: {
  open: boolean;
  onClose: () => void;
  onViewOrders: () => void;
}) {
  // Below lg the panel is an off-screen drawer or sheet while closed; inert
  // keeps its controls out of the tab order. On desktop it is always live.
  const belowLg = useMediaQuery('(max-width: 1023px)');
  const panelHidden = belowLg && !open;

  // Escape closes the sheet below lg, matching the hand-rolled filter sheet.
  useEffect(() => {
    if (!open || !belowLg) {
      return;
    }
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        onClose();
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [open, belowLg, onClose]);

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
      aria-label="Cart"
      aria-hidden={panelHidden}
      inert={panelHidden}
    >
      <div
        className={[
          'flex items-center justify-between gap-2 pb-3',
          'border-b border-[var(--color-border)]',
        ].join(' ')}
      >
        <h2 className="text-lg font-semibold text-[var(--text)]">Your cart</h2>
        <Button variant="ghost" size="sm" className="lg:hidden" onClick={onClose}>
          Close cart
        </Button>
      </div>

      <CartPanelContent onViewOrders={onViewOrders} />
    </aside>
  );
}
