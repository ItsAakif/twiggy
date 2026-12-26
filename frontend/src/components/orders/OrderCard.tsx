// Single order card for the redesign: status badge, the derived tracking
// timeline, the two-step cancel action and the on-demand status refresh.
// Behavior mirrors the legacy card: cancelling is destructive, so the first
// click arms and the second acts; the refresh re-reads the order because the
// simulator computes status from elapsed time on read.

import { useState } from 'react';
import type { OrderStatus, OrderView } from '../../types';
import { formatDayTime, shortId, statusLabel } from '../../utils/format';
import { formatInr } from '../../utils/money';
import { Badge, Button } from '../primitives';
import { cn } from '../primitives/utils';
import { StatusTimeline } from './StatusTimeline';

const CARD_CLASS = cn(
  'mb-3 flex flex-col gap-3 rounded-[var(--radius-card)] border',
  'border-[var(--color-border)] bg-[var(--surface)] p-4 shadow-[var(--shadow-card)]',
);

const DANGER_CLASS = 'border-[var(--color-nonveg)] text-[var(--color-nonveg)]';

function badgeTone(status: string): 'info' | 'success' | 'warn' {
  if (status === 'DELIVERED') {
    return 'success';
  }
  if (status === 'CANCELLED') {
    return 'warn';
  }
  return 'info';
}

export interface OrderCardProps {
  order: OrderView;
  busy: boolean;
  onCancel: (order: OrderView) => Promise<void>;
  onRefresh: (order: OrderView) => Promise<void>;
}

export function OrderCard({ order, busy, onCancel, onRefresh }: OrderCardProps) {
  const [cancelArmed, setCancelArmed] = useState(false);
  // The API vocabulary is frozen to OrderStatus; the view type keeps string.
  const status = order.status as OrderStatus;
  const cancelled = status === 'CANCELLED';
  const active = !order.is_terminal && !cancelled;

  return (
    <article className={CARD_CLASS}>
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <h2 className="text-base font-bold">Order {shortId(order.order_id)}</h2>
          <p className="text-sm text-[var(--text-muted)]">
            {order.restaurant_name ?? order.restaurant_id}, placed{' '}
            {formatDayTime(order.placed_at)}
          </p>
        </div>
        <Badge tone={badgeTone(order.status)}>{statusLabel(order.status)}</Badge>
      </div>

      <p className="text-sm">
        {order.item_count} {order.item_count === 1 ? 'item' : 'items'}, total{' '}
        <span className="font-semibold tabular-nums">{formatInr(order.total_inr)}</span>
      </p>
      <p className="text-xs text-[var(--text-muted)]">
        All amounts in {order.currency}.
      </p>
      <p className="text-sm text-[var(--text-muted)]">
        {order.items.map((item) => `${item.name} x ${item.quantity}`).join(', ')}
      </p>

      {cancelled ? (
        <p className="text-sm font-medium text-[var(--color-allergen)]">
          Cancelled{order.cancelled_at ? ` at ${formatDayTime(order.cancelled_at)}` : ''}.
        </p>
      ) : (
        <StatusTimeline
          status={status}
          etaMinutes={order.is_terminal ? undefined : order.eta_minutes_remaining}
        />
      )}

      {active ? (
        <p className="text-xs text-[var(--text-muted)]">
          Arriving by {formatDayTime(order.promised_by)}.
        </p>
      ) : null}

      <div className="flex flex-wrap gap-2">
        {active ? (
          <Button
            variant="secondary"
            size="sm"
            disabled={busy}
            onClick={() => void onRefresh(order)}
          >
            Refresh status
          </Button>
        ) : null}
        {order.cancellable && !cancelArmed ? (
          <Button
            variant="secondary"
            size="sm"
            className={DANGER_CLASS}
            disabled={busy}
            onClick={() => setCancelArmed(true)}
          >
            Cancel order
          </Button>
        ) : null}
        {order.cancellable && cancelArmed ? (
          <>
            <Button
              variant="secondary"
              size="sm"
              className={DANGER_CLASS}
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
              size="sm"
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
