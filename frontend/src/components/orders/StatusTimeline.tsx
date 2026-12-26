// Derived order tracking timeline for the redesign. The progression is derived
// from the single status value, so no backend change is needed: PLACED ->
// ACCEPTED -> PREPARING -> OUT_FOR_DELIVERY -> DELIVERED. Steps before the
// current one are done, the current one carries aria-current, and CANCELLED
// renders a distinct cancelled state instead of the progression. The state word
// always accompanies the color, so meaning is never color-only.

import type { OrderStatus } from '../../types';
import { cn } from '../primitives/utils';

const STEPS: { status: OrderStatus; label: string }[] = [
  { status: 'PLACED', label: 'Placed' },
  { status: 'ACCEPTED', label: 'Accepted' },
  { status: 'PREPARING', label: 'Preparing' },
  { status: 'OUT_FOR_DELIVERY', label: 'Out for delivery' },
  { status: 'DELIVERED', label: 'Delivered' },
];

export interface StatusTimelineProps {
  status: OrderStatus;
  etaMinutes?: number;
}

export function StatusTimeline({ status, etaMinutes }: StatusTimelineProps) {
  if (status === 'CANCELLED') {
    return (
      <p
        className={cn(
          'rounded-[var(--radius-md)] border border-[var(--color-allergen)]',
          'px-3 py-2 text-sm font-medium text-[var(--color-allergen)]',
        )}
      >
        Cancelled
      </p>
    );
  }
  const currentIndex = STEPS.findIndex((step) => step.status === status);
  return (
    <div className="flex flex-col gap-2">
      <ol aria-label="Order progress" className="m-0 flex list-none flex-wrap gap-3 p-0">
        {STEPS.map((step, index) => {
          const state =
            index < currentIndex ? 'done' : index === currentIndex ? 'current' : 'upcoming';
          return (
            <li
              key={step.status}
              data-state={state}
              aria-current={state === 'current' ? 'step' : undefined}
              className="flex items-center gap-2"
            >
              <span
                aria-hidden="true"
                className={cn(
                  'flex h-6 w-6 flex-shrink-0 items-center justify-center',
                  'rounded-full text-xs font-bold',
                  state === 'done' &&
                    'bg-[var(--color-accent)] text-[var(--color-on-accent)]',
                  state === 'current' &&
                    'bg-[var(--brand)] text-[var(--color-on-brand)]',
                  state === 'upcoming' &&
                    'border border-[var(--color-border-control)] text-[var(--text-muted)]',
                )}
              >
                {state === 'done' ? (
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
              <span
                className={cn(
                  'text-sm',
                  state === 'current' && 'font-bold',
                  state === 'upcoming' && 'text-[var(--text-muted)]',
                )}
              >
                {step.label}
                {state === 'current' ? ', Current' : ''}
                {state === 'done' ? ', Done' : ''}
              </span>
            </li>
          );
        })}
      </ol>
      {etaMinutes !== undefined && status !== 'DELIVERED' ? (
        <p className="text-xs tabular-nums text-[var(--text-muted)]">
          {etaMinutes} min remaining
        </p>
      ) : null}
    </div>
  );
}
