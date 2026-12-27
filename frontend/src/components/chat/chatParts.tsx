// Chat stream pieces for the redesign: the clarify question chips, the
// confirmation card with the full bill and the over-limit second confirmation,
// the order placed card with live tracking, and the stream error note. Message
// bubbles, the streaming indicator, the tool trace, the message list and the
// chat input live in their own components (MessageBubble, StreamingDots,
// TraceTimeline, MessageList, ChatInput). Every prop, callback, conditional and
// text here is behavior-pinned by chatParts.test.tsx; styling changes must
// keep those pins green or update them deliberately in the same increment.

import type { ClarifyEvent, OrderPlacedEvent, OrderStatusEvent } from '../../types';
import type { ConfirmState } from '../../state/chatReducer';
import {
  formatClock,
  formatDayTime,
  formatEta,
  statusLabel,
  warningText,
} from '../../utils/format';
import { billRows, formatInr } from '../../utils/money';
import { BillRows } from '../BillRows';
import { Mascot } from '../brand';
import { Badge, Button } from '../primitives';
import { cn } from '../primitives/utils';

const CARD_CLASS = cn(
  'flex flex-col gap-3 rounded-[var(--radius-card)] border',
  'border-[var(--color-border)] bg-[var(--surface)] p-4 shadow-[var(--shadow-card)]',
);

const HINT_CLASS = 'text-xs text-[var(--text-muted)]';

export function ClarifyCard({
  clarify,
  disabled,
  onChoose,
}: {
  clarify: ClarifyEvent;
  disabled: boolean;
  onChoose: (value: string) => void;
}) {
  return (
    <section aria-label="Clarifying question" className={CARD_CLASS}>
      <p className="text-sm">{clarify.question}</p>
      <div className="flex flex-wrap gap-2">
        {clarify.options.map((option) => (
          <Button
            key={option.id}
            variant="secondary"
            size="sm"
            className="rounded-[var(--radius-full)]"
            disabled={disabled}
            onClick={() => onChoose(option.value)}
          >
            {option.label}
          </Button>
        ))}
      </div>
      {clarify.allow_free_text ? (
        <p className={HINT_CLASS}>Or type your own answer in the message box below.</p>
      ) : null}
    </section>
  );
}

export function ConfirmCard({
  confirm,
  disabled,
  onSend,
  onAcknowledge,
}: {
  confirm: ConfirmState;
  disabled: boolean;
  onSend: (text: string) => void;
  onAcknowledge: () => void;
}) {
  // The SSE payload uses the canonical *_inr vocabulary, so the confirm event
  // feeds the bill component directly with no adapter. The gate keys off
  // requires_ack, the field whose name means gate; the agent sets it exactly
  // when the total is over the confirmation limit.
  const rows = billRows(confirm);
  const needsSecondAck = confirm.requires_ack && !confirm.acknowledged;
  // Check badges derive only from fields the confirm event already carries:
  // the diet badge from the item veg types, the budget badge from over_2000
  // (the field name defines the 2000 threshold; no threshold field exists in
  // the frozen event). Nothing is invented.
  const hasNonveg = confirm.items.some((item) => item.veg_type === 'nonveg');
  const hasEgg = confirm.items.some((item) => item.veg_type === 'egg');
  const dietBadge = hasNonveg
    ? { tone: 'nonveg' as const, label: 'Non-veg' }
    : hasEgg
      ? { tone: 'warn' as const, label: 'Veg + egg' }
      : { tone: 'veg' as const, label: 'Veg' };

  return (
    <section aria-label="Order confirmation" className={CARD_CLASS}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-base font-bold">
          {confirm.restaurant_name ?? 'Confirm your order'}
        </h3>
        <Badge tone="info">ETA {formatEta(confirm.eta_minutes)}</Badge>
      </div>
      {confirm.items.length > 0 ? (
        <div className="flex flex-wrap gap-2">
          <Badge tone={dietBadge.tone}>{dietBadge.label}</Badge>
          <Badge tone={confirm.over_2000 ? 'warn' : 'success'}>
            {confirm.over_2000
              ? `Over ${formatInr(2000)}`
              : `Within ${formatInr(2000)}`}
          </Badge>
        </div>
      ) : null}
      <BillRows rows={rows} currency={confirm.currency} />
      <p className={HINT_CLASS}>
        This confirmation expires at {formatClock(confirm.expires_at)}.
      </p>
      {confirm.warnings.map((warning, index) => (
        <p key={index} className="text-sm text-[var(--color-allergen)]">
          {warningText(warning)}
        </p>
      ))}
      {needsSecondAck ? (
        <div
          className={cn(
            'flex flex-col gap-2 rounded-[var(--radius-md)] border p-3',
            'border-[var(--color-allergen)] bg-[var(--surface-muted)]',
          )}
        >
          <p className="text-sm">
            <span
              className="mr-1 inline-flex text-[var(--color-allergen)]"
              aria-hidden="true"
            >
              <svg width="16" height="16" viewBox="0 0 16 16">
                <path
                  d="M8 1.5 L15 14 L1 14 Z"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="1.5"
                  strokeLinejoin="round"
                />
                <path
                  d="M8 6 L8 9.5"
                  stroke="currentColor"
                  strokeWidth="1.5"
                  strokeLinecap="round"
                />
                <circle cx="8" cy="11.8" r="0.9" fill="currentColor" />
              </svg>
            </span>{' '}
            This order is {formatInr(confirm.total_inr)}, above your confirmation
            limit. Confirm the amount again before placing it.
          </p>
          <div>
            <Button variant="secondary" disabled={disabled} onClick={onAcknowledge}>
              Confirm amount, {formatInr(confirm.total_inr)}
            </Button>
          </div>
        </div>
      ) : (
        <div className="flex flex-wrap gap-2">
          {/* Only the bare "yes" places the order; the change button sends an
              edit message, which the backend routes to a re-preview and never
              to a placement. */}
          <Button variant="primary" disabled={disabled} onClick={() => onSend('yes')}>
            Yes, place order
          </Button>
          <Button
            variant="secondary"
            disabled={disabled}
            onClick={() => onSend('change something')}
          >
            Change something
          </Button>
        </div>
      )}
      <p className={HINT_CLASS}>Or type an edit below, like make it two.</p>
    </section>
  );
}

export function OrderPlacedCard({
  order,
  liveStatus,
  onViewOrders,
}: {
  order: OrderPlacedEvent;
  liveStatus?: OrderStatusEvent | null;
  onViewOrders: () => void;
}) {
  // Live tracking renders only for the order this card belongs to. Catch-up or
  // stray order.status frames for an earlier order are ignored here; the orders
  // view covers those. The status word is always present, so the line is never
  // color-only, and terminal states drop the ETA. Once a matching live frame
  // exists, the static Status row hides so the card never shows two disagreeing
  // statuses (for example "Placed" next to "Cancelled").
  const showLiveTracking = liveStatus != null && liveStatus.order_id === order.order_id;
  return (
    <section
      aria-label="Order placed"
      className={cn(CARD_CLASS, 'border-[var(--color-accent)]')}
    >
      <div className="flex items-center gap-3">
        <Mascot expression="celebrating" size={64} title="Genie celebrating" />
        <h3 className="flex items-center gap-2 text-base font-bold">
          <span className="inline-flex text-[var(--color-accent)]" aria-hidden="true">
            <svg width="18" height="18" viewBox="0 0 18 18">
              <circle
                cx="9"
                cy="9"
                r="8"
                fill="none"
                stroke="currentColor"
                strokeWidth="1.5"
              />
              <path
                d="M5.5 9.2 L8 11.5 L12.5 6.5"
                fill="none"
                stroke="currentColor"
                strokeWidth="1.8"
                strokeLinecap="round"
                strokeLinejoin="round"
              />
            </svg>
          </span>
          Order placed
        </h3>
      </div>
      <p className="text-sm">{order.restaurant_name}</p>
      <dl className="m-0 flex flex-col gap-1">
        <div className="flex justify-between gap-2">
          <dt className="text-sm text-[var(--text-muted)]">Total</dt>
          <dd className="m-0 text-sm font-medium tabular-nums">
            {formatInr(order.total_inr)}
          </dd>
        </div>
        {!showLiveTracking ? (
          <div className="flex justify-between gap-2">
            <dt className="text-sm text-[var(--text-muted)]">Status</dt>
            <dd className="m-0 text-sm font-medium">{statusLabel(order.status)}</dd>
          </div>
        ) : null}
        <div className="flex justify-between gap-2">
          <dt className="text-sm text-[var(--text-muted)]">ETA</dt>
          <dd className="m-0 text-sm font-medium tabular-nums">
            {formatEta(order.eta_minutes)}
          </dd>
        </div>
        <div className="flex justify-between gap-2">
          <dt className="text-sm text-[var(--text-muted)]">Arriving by</dt>
          <dd className="m-0 text-sm font-medium">
            {formatDayTime(order.estimated_delivery_at)}
          </dd>
        </div>
      </dl>
      {/* The live region stays mounted from the moment the card appears so the
          first frame is announced reliably; only its content is conditional. */}
      <p className={HINT_CLASS} aria-live="polite">
        {showLiveTracking && liveStatus ? (
          <>
            Live tracking: <strong>{statusLabel(liveStatus.status)}</strong>
            {liveStatus.is_terminal ? null : (
              <span className="tabular-nums">
                , {formatEta(liveStatus.eta_minutes_remaining)} remaining
              </span>
            )}
          </>
        ) : null}
      </p>
      <p className={HINT_CLASS}>All amounts in {order.currency}.</p>
      {order.tracking_url ? (
        // Only http(s) URLs become links; anything else renders as plain text so
        // a crafted tracking_url can never smuggle a javascript: href into the DOM.
        /^https?:\/\//.test(order.tracking_url) ? (
          <p className="m-0">
            <a
              className="text-[var(--brand-strong)] underline"
              href={order.tracking_url}
            >
              Track order
            </a>
          </p>
        ) : (
          <p className={HINT_CLASS}>Tracking reference: {order.tracking_url}</p>
        )
      ) : null}
      <div>
        <Button variant="secondary" onClick={onViewOrders}>
          View orders
        </Button>
      </div>
    </section>
  );
}

export function StreamErrorNote({ message }: { message: string }) {
  return (
    <p
      role="alert"
      className={cn(
        'rounded-[var(--radius-md)] border border-[var(--color-nonveg)]',
        'px-3 py-2 text-sm text-[var(--color-nonveg)]',
      )}
    >
      {message}
    </p>
  );
}
