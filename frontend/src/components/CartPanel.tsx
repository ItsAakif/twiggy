// Persistent cart panel: quantity editing, line removal, the full itemized bill,
// and the REST checkout (preview mints a confirmation, place consumes it). Any
// cart edit clears the preview because the server binds the confirmation to the
// cart hash. Above the confirmation threshold the place button stays behind a
// distinct second confirmation state, mirroring the chat flow.

import { useEffect, useState } from 'react';
import { ordersApi } from '../api/endpoints';
import { toApiError } from '../api/http';
import { useCart } from '../state/cart';
import type { ConfirmationView, OrderView } from '../types';
import { formatClock, warningText } from '../utils/format';
import { billRows, formatInr } from '../utils/money';
import { useMediaQuery } from '../utils/useMediaQuery';
import { BillRows } from './BillRows';
import { DietMarker } from './markers';
import { Button, ErrorText, StateText } from './ui';

export function CartPanel({
  open,
  onClose,
  onViewOrders,
}: {
  open: boolean;
  onClose: () => void;
  onViewOrders: () => void;
}) {
  const { cart, loading, error, refresh, setQuantity, removeItem, clear } = useCart();
  const [preview, setPreview] = useState<ConfirmationView | null>(null);
  const [acknowledged, setAcknowledged] = useState(false);
  const [placing, setPlacing] = useState(false);
  const [placedOrder, setPlacedOrder] = useState<OrderView | null>(null);
  const [actionError, setActionError] = useState<string | null>(null);
  const [busyLine, setBusyLine] = useState<string | null>(null);
  // Below lg the panel is an off-screen drawer or sheet while closed; inert keeps
  // its controls out of the tab order. On desktop it is always live.
  const belowLg = useMediaQuery('(max-width: 1023px)');
  const panelHidden = belowLg && !open;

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
    <aside
      className={`cart-panel ${open ? 'cart-open' : ''}`.trim()}
      aria-label="Cart"
      aria-hidden={panelHidden}
      inert={panelHidden}
    >
      <div className="row space-between">
        <h2 className="headline-sm">Your cart</h2>
        <button type="button" className="btn btn-secondary btn-small cart-close" onClick={onClose}>
          Close cart
        </button>
      </div>

      {loading && !cart ? <StateText>Loading cart...</StateText> : null}

      {error ? (
        <div className="stack">
          <ErrorText message={error.message} />
          <div>
            <Button variant="secondary" onClick={() => void refresh()}>
              Retry loading cart
            </Button>
          </div>
        </div>
      ) : null}

      {actionError ? <ErrorText message={actionError} /> : null}

      {placedOrder ? (
        <section className="order-placed-card" aria-label="Order placed">
          <h3 className="headline-sm">Order placed</h3>
          <p className="body-sm muted">
            Order {placedOrder.order_id.slice(0, 8)} at {placedOrder.restaurant_name ?? 'the restaurant'},{' '}
            {formatInr(placedOrder.total_inr)}.
          </p>
          <p className="hint">All amounts in {placedOrder.currency}.</p>
          <div className="button-row">
            <Button variant="secondary" onClick={onViewOrders}>
              View orders
            </Button>
            <Button variant="secondary" onClick={() => setPlacedOrder(null)}>
              Dismiss
            </Button>
          </div>
        </section>
      ) : null}

      {cart && !isEmpty ? (
        <>
          <p className="body-sm muted">
            {cart.restaurant_name ?? 'Restaurant'}
            {cart.item_count === 1 ? ', 1 item' : `, ${cart.item_count} items`}
          </p>

          <ul className="trace-list">
            {cart.items.map((line) => (
              <li key={line.dish_id} className="cart-line">
                <div className="cart-line-info">
                  <span className="dish-name-row">
                    <DietMarker vegType={line.veg_type} />
                    <span className="title-md">{line.name}</span>
                  </span>
                  <span className="hint tnum">
                    {formatInr(line.unit_price_inr)} each, {formatInr(line.line_total_inr)} total
                  </span>
                </div>
                <div className="quantity-stepper">
                  <button
                    type="button"
                    className="stepper-button"
                    aria-label={`Decrease quantity of ${line.name}`}
                    disabled={busyLine === line.dish_id}
                    onClick={() =>
                      void onLineAction(line.dish_id, () =>
                        line.quantity <= 1
                          ? removeItem(line.dish_id)
                          : setQuantity(line.dish_id, line.quantity - 1),
                      )
                    }
                  >
                    -
                  </button>
                  <span className="quantity-value tnum" aria-label={`Quantity ${line.quantity}`}>
                    {line.quantity}
                  </span>
                  <button
                    type="button"
                    className="stepper-button"
                    aria-label={`Increase quantity of ${line.name}`}
                    disabled={busyLine === line.dish_id}
                    onClick={() =>
                      void onLineAction(line.dish_id, () =>
                        setQuantity(line.dish_id, line.quantity + 1),
                      )
                    }
                  >
                    +
                  </button>
                  <button
                    type="button"
                    className="btn btn-danger btn-small"
                    aria-label={`Remove ${line.name} from cart`}
                    disabled={busyLine === line.dish_id}
                    onClick={() => void onLineAction(line.dish_id, () => removeItem(line.dish_id))}
                  >
                    Remove
                  </button>
                </div>
              </li>
            ))}
          </ul>

          {cart.warnings.map((warning, index) => (
            <p key={index} className="warning-text">
              {warningText(warning)}
            </p>
          ))}

          <BillRows rows={billRows(cart)} currency={cart.currency} />

          {preview ? (
            <section className="confirm-card" aria-label="Order preview">
              <h3 className="headline-sm">Order preview</h3>
              <BillRows rows={billRows(preview)} currency={preview.currency} />
              <p className="hint">
                Confirm by {formatClock(preview.expires_at)}. Editing the cart starts a new
                preview.
              </p>
              {preview.warnings.map((warning, index) => (
                <p key={index} className="warning-text">
                  {warningText(warning)}
                </p>
              ))}
              {needsSecondAck ? (
                <div className="confirm-warning">
                  <p className="body-md">
                    This order is {formatInr(preview.total_inr)}, above the{' '}
                    {formatInr(preview.budget_threshold_inr)} confirmation limit. Confirm the
                    amount again before placing it.
                  </p>
                  <div>
                    <Button variant="secondary" onClick={() => setAcknowledged(true)}>
                      Confirm amount, {formatInr(preview.total_inr)}
                    </Button>
                  </div>
                </div>
              ) : (
                <div className="button-row">
                  <Button variant="primary" disabled={placing} onClick={() => void onPlace()}>
                    {placing ? 'Placing order...' : `Place order, ${formatInr(preview.total_inr)}`}
                  </Button>
                  <Button variant="secondary" disabled={placing} onClick={() => setPreview(null)}>
                    Back to cart
                  </Button>
                </div>
              )}
            </section>
          ) : (
            <div className="button-row">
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
      ) : (
        <StateText>Your cart is empty. Ask Genie for something, or browse restaurants.</StateText>
      )}
    </aside>
  );
}
