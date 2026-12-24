// Chat stream pieces: message bubbles with the asymmetric radius motif, the tool
// call trace (G1), the clarify question chips, the confirmation card with the full
// bill and the over-2000 second confirmation, and the order placed card.

import { useState } from 'react';
import type {
  ClarifyEvent,
  OrderPlacedEvent,
  OrderStatusEvent,
} from '../../types';
import type { ChatMessage, ConfirmState, ToolTraceEntry } from '../../state/chatReducer';
import { formatClock, formatDayTime, formatEta, statusLabel, warningText } from '../../utils/format';
import { billRows, formatInr } from '../../utils/money';
import { BillRows } from '../BillRows';
import { Button, ErrorText } from '../ui';

export function MessageBubble({ message }: { message: ChatMessage }) {
  return (
    <div className={`chat-row chat-row-${message.role}`}>
      <div className={`bubble bubble-${message.role}`}>
        <p className="bubble-text chat-text">{message.content}</p>
        {message.pending ? (
          <p className="hint">
            <span className="streaming-cursor" aria-hidden="true" /> Genie is writing...
          </p>
        ) : null}
      </div>
    </div>
  );
}

function statusWord(status: ToolTraceEntry['status']): string {
  switch (status) {
    case 'ok':
      return 'done';
    case 'rejected':
      return 'rejected';
    case 'error':
      return 'failed';
    case 'running':
      return 'running';
  }
}

export function ToolTracePanel({ entries }: { entries: ToolTraceEntry[] }) {
  const [expandedId, setExpandedId] = useState<string | null>(null);
  if (entries.length === 0) {
    return null;
  }
  return (
    <section className="tool-trace-panel" aria-label="Tool call trace">
      <h3 className="label-sm muted">Tool calls</h3>
      <ul className="trace-list">
        {entries.map((entry) => {
          const expanded = expandedId === entry.toolCallId;
          const word = statusWord(entry.status);
          const seconds =
            entry.durationMs !== null ? `${(entry.durationMs / 1000).toFixed(1)}s` : null;
          return (
            <li key={entry.toolCallId}>
              <button
                type="button"
                className="trace-row"
                aria-expanded={expanded}
                onClick={() => setExpandedId(expanded ? null : entry.toolCallId)}
              >
                <span>
                  {entry.summary ?? entry.name}
                  {seconds ? ` in ${seconds}` : ''}
                </span>
                <span className={`trace-status trace-status-${entry.status}`}>
                  {seconds ? `${seconds}, ` : ''}
                  {word}
                </span>
              </button>
              {expanded ? (
                <div className="trace-detail">
                  <p className="mono-sm">Tool: {entry.name}</p>
                  {entry.args !== undefined ? (
                    <pre className="mono-sm">{JSON.stringify(entry.args, null, 2)}</pre>
                  ) : null}
                  {entry.resultBrief ? <p className="mono-sm">{entry.resultBrief}</p> : null}
                  {entry.errorCode ? (
                    <p className="mono-sm">Error code: {entry.errorCode}</p>
                  ) : null}
                </div>
              ) : null}
            </li>
          );
        })}
      </ul>
    </section>
  );
}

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
    <section className="clarify-card" aria-label="Clarifying question">
      <p className="body-md">{clarify.question}</p>
      <div className="chip-row">
        {clarify.options.map((option) => (
          <Button
            key={option.id}
            variant="secondary"
            className="chip"
            disabled={disabled}
            onClick={() => onChoose(option.value)}
          >
            {option.label}
          </Button>
        ))}
      </div>
      {clarify.allow_free_text ? (
        <p className="hint">Or type your own answer in the message box below.</p>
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

  return (
    <section className="confirm-card" aria-label="Order confirmation">
      <h3 className="headline-sm">Confirm your order</h3>
      {confirm.restaurant_name ? (
        <p className="body-sm muted">{confirm.restaurant_name}</p>
      ) : null}
      <BillRows rows={rows} currency={confirm.currency} />
      <p className="hint">
        ETA {formatEta(confirm.eta_minutes)}. This confirmation expires at{' '}
        {formatClock(confirm.expires_at)}.
      </p>
      {confirm.warnings.map((warning, index) => (
        <p key={index} className="warning-text">
          {warningText(warning)}
        </p>
      ))}
      {needsSecondAck ? (
        <div className="confirm-warning">
          <p className="body-md">
            <span className="confirm-warning-icon" aria-hidden="true">
              <svg width="16" height="16" viewBox="0 0 16 16">
                <path
                  d="M8 1.5 L15 14 L1 14 Z"
                  fill="none"
                  stroke="currentColor"
                  strokeWidth="1.5"
                  strokeLinejoin="round"
                />
                <path d="M8 6 L8 9.5" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" />
                <circle cx="8" cy="11.8" r="0.9" fill="currentColor" />
              </svg>
            </span>{' '}
            This order is {formatInr(confirm.total_inr)}, above your confirmation limit.
            Confirm the amount again before placing it.
          </p>
          <div>
            <Button variant="secondary" disabled={disabled} onClick={onAcknowledge}>
              Confirm amount, {formatInr(confirm.total_inr)}
            </Button>
          </div>
        </div>
      ) : (
        <div className="button-row">
          <Button variant="primary" disabled={disabled} onClick={() => onSend('yes')}>
            Place order, {formatInr(confirm.total_inr)}
          </Button>
          <Button variant="secondary" disabled={disabled} onClick={() => onSend('no')}>
            Cancel checkout
          </Button>
        </div>
      )}
      <p className="hint">Or type an edit below, like make it two.</p>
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
    <section className="order-placed-card" aria-label="Order placed">
      <h3 className="headline-sm">
        <span className="order-placed-icon" aria-hidden="true">
          <svg width="18" height="18" viewBox="0 0 18 18">
            <circle cx="9" cy="9" r="8" fill="none" stroke="currentColor" strokeWidth="1.5" />
            <path
              d="M5.5 9.2 L8 11.5 L12.5 6.5"
              fill="none"
              stroke="currentColor"
              strokeWidth="1.8"
              strokeLinecap="round"
              strokeLinejoin="round"
            />
          </svg>
        </span>{' '}
        Order placed
      </h3>
      <p className="body-md">{order.restaurant_name}</p>
      <dl className="bill-rows">
        <div className="bill-row">
          <dt className="bill-label">Total</dt>
          <dd className="bill-value tnum">{formatInr(order.total_inr)}</dd>
        </div>
        {!showLiveTracking ? (
          <div className="bill-row">
            <dt className="bill-label">Status</dt>
            <dd className="bill-value">{statusLabel(order.status)}</dd>
          </div>
        ) : null}
        <div className="bill-row">
          <dt className="bill-label">ETA</dt>
          <dd className="bill-value tnum">{formatEta(order.eta_minutes)}</dd>
        </div>
        <div className="bill-row">
          <dt className="bill-label">Arriving by</dt>
          <dd className="bill-value">{formatDayTime(order.estimated_delivery_at)}</dd>
        </div>
      </dl>
      {/* The live region stays mounted from the moment the card appears so the
          first frame is announced reliably; only its content is conditional. */}
      <p className="hint" aria-live="polite">
        {showLiveTracking && liveStatus ? (
          <>
            Live tracking: <strong>{statusLabel(liveStatus.status)}</strong>
            {liveStatus.is_terminal ? null : (
              <span className="tnum">, {formatEta(liveStatus.eta_minutes_remaining)} remaining</span>
            )}
          </>
        ) : null}
      </p>
      <p className="hint">All amounts in {order.currency}.</p>
      {order.tracking_url ? (
        // Only http(s) URLs become links; anything else renders as plain text so
        // a crafted tracking_url can never smuggle a javascript: href into the DOM.
        /^https?:\/\//.test(order.tracking_url) ? (
          <p>
            <a className="link" href={order.tracking_url}>
              Track order
            </a>
          </p>
        ) : (
          <p className="hint">Tracking reference: {order.tracking_url}</p>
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
  return <ErrorText message={message} />;
}

export function ChatInput({
  disabled,
  hint,
  onSend,
}: {
  disabled: boolean;
  hint: string;
  onSend: (text: string) => void;
}) {
  const [text, setText] = useState('');

  function submit(): void {
    const value = text.trim();
    if (!value || disabled) {
      return;
    }
    onSend(value);
    setText('');
  }

  return (
    <form
      className="chat-input"
      onSubmit={(event) => {
        event.preventDefault();
        submit();
      }}
    >
      <label className="visually-hidden" htmlFor="chat-message">
        Message Genie
      </label>
      <input
        id="chat-message"
        className="input chat-input-field"
        value={text}
        onChange={(event) => setText(event.target.value)}
        placeholder={hint}
        disabled={disabled}
        autoComplete="off"
      />
      <Button type="submit" variant="primary" disabled={disabled || text.trim() === ''}>
        Send message
      </Button>
    </form>
  );
}
