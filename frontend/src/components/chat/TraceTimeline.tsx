// Tool-trace timeline for the flagship chat view: a vertical stepper with one
// step per tool call, a per-tool inline SVG icon, a status dot paired with the
// status word (state is never color-only), and expandable entries that show
// the existing brief text, args and error code. Data comes only from the
// existing trace events in the chat state; no backend data is needed. The
// section keeps the aria-label "Tool call trace" and the status words that
// the ChatView tests pin. Replaces the older TracePanel list.

import { useState } from 'react';
import type { ToolTraceEntry } from '../../state/chatReducer';
import { cn } from '../primitives/utils';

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

const STATUS_TEXT: Record<ToolTraceEntry['status'], string> = {
  ok: 'text-[var(--color-accent)]',
  rejected: 'text-[var(--color-allergen)]',
  error: 'text-[var(--color-nonveg)]',
  running: 'text-[var(--text-muted)]',
};

const STATUS_DOT: Record<ToolTraceEntry['status'], string> = {
  ok: 'bg-[var(--color-accent)]',
  rejected: 'bg-[var(--color-allergen)]',
  error: 'bg-[var(--color-nonveg)]',
  running: 'bg-[var(--text-muted)]',
};

type ToolIconKind =
  | 'search'
  | 'menu'
  | 'cart'
  | 'preview'
  | 'place'
  | 'track'
  | 'cancel'
  | 'generic';

function iconKindForTool(name: string): ToolIconKind {
  if (name.includes('search')) return 'search';
  if (name.includes('menu')) return 'menu';
  if (name.includes('cart')) return 'cart';
  if (name.includes('preview')) return 'preview';
  if (name.includes('place')) return 'place';
  if (name.includes('track')) return 'track';
  if (name.includes('cancel')) return 'cancel';
  return 'generic';
}

function ToolIcon({ kind }: { kind: ToolIconKind }) {
  const common = {
    width: 16,
    height: 16,
    viewBox: '0 0 16 16',
    fill: 'none',
    stroke: 'currentColor',
    strokeWidth: 1.5,
    strokeLinecap: 'round' as const,
    strokeLinejoin: 'round' as const,
  };
  switch (kind) {
    case 'search':
      return (
        <svg {...common}>
          <circle cx="7" cy="7" r="4.5" />
          <path d="M10.5 10.5 L14 14" />
        </svg>
      );
    case 'menu':
      return (
        <svg {...common}>
          <path d="M2.5 4 L13.5 4" />
          <path d="M2.5 8 L13.5 8" />
          <path d="M2.5 12 L9.5 12" />
        </svg>
      );
    case 'cart':
      return (
        <svg {...common}>
          <path d="M1.5 2 L3.5 2 L5 10.5 L12.5 10.5 L14 4.5 L4 4.5" />
          <circle cx="6" cy="13" r="1" />
          <circle cx="11.5" cy="13" r="1" />
        </svg>
      );
    case 'preview':
      return (
        <svg {...common}>
          <path d="M4 1.5 L12 1.5 L12 14.5 L4 14.5 Z" />
          <path d="M6 5 L10 5" />
          <path d="M6 8 L10 8" />
          <path d="M6 11 L8.5 11" />
        </svg>
      );
    case 'place':
      return (
        <svg {...common}>
          <circle cx="8" cy="8" r="6.5" />
          <path d="M5 8.2 L7.2 10.4 L11 6" />
        </svg>
      );
    case 'track':
      return (
        <svg {...common}>
          <path d="M8 14.5 C 8 14.5 13 9.8 13 6.2 A 5 5 0 0 0 3 6.2 C 3 9.8 8 14.5 8 14.5 Z" />
          <circle cx="8" cy="6" r="1.8" />
        </svg>
      );
    case 'cancel':
      return (
        <svg {...common}>
          <circle cx="8" cy="8" r="6.5" />
          <path d="M5.5 5.5 L10.5 10.5" />
          <path d="M10.5 5.5 L5.5 10.5" />
        </svg>
      );
    case 'generic':
      return (
        <svg {...common}>
          <circle cx="8" cy="8" r="2.5" />
        </svg>
      );
  }
}

export function TraceTimeline({ events }: { events: ToolTraceEntry[] }) {
  const [expandedId, setExpandedId] = useState<string | null>(null);
  if (events.length === 0) {
    return null;
  }
  return (
    <section aria-label="Tool call trace" className="flex flex-col gap-2">
      <h3 className="text-xs font-semibold uppercase tracking-wide text-[var(--text-muted)]">
        Genie at work
      </h3>
      <ol className="m-0 flex list-none flex-col p-0">
        {events.map((entry, index) => {
          const expanded = expandedId === entry.toolCallId;
          const seconds =
            entry.durationMs !== null ? `${(entry.durationMs / 1000).toFixed(1)}s` : null;
          return (
            <li key={entry.toolCallId} className="flex gap-3">
              <div className="flex flex-col items-center">
                <span
                  aria-hidden="true"
                  className={cn(
                    'flex h-8 w-8 shrink-0 items-center justify-center rounded-full',
                    'border border-[var(--color-border)] bg-[var(--surface-muted)]',
                    'text-[var(--brand-strong)]',
                  )}
                >
                  <ToolIcon kind={iconKindForTool(entry.name)} />
                </span>
                {index < events.length - 1 ? (
                  <span
                    aria-hidden="true"
                    className="my-1 w-px flex-1 bg-[var(--color-border)]"
                  />
                ) : null}
              </div>
              <div className="min-w-0 flex-1 pb-3">
                <button
                  type="button"
                  aria-expanded={expanded}
                  onClick={() =>
                    setExpandedId(expanded ? null : entry.toolCallId)
                  }
                  className={cn(
                    'flex min-h-11 w-full items-center justify-between gap-2',
                    'rounded-[var(--radius-md)] px-2 py-1 text-left text-xs',
                    'font-semibold text-[var(--text)]',
                    'focus-visible:outline-2 focus-visible:outline-[var(--brand-strong)]',
                  )}
                >
                  <span className="flex min-w-0 items-center gap-2">
                    <span
                      aria-hidden="true"
                      className={cn(
                        'h-2 w-2 shrink-0 rounded-full',
                        STATUS_DOT[entry.status],
                      )}
                    />
                    <span className="truncate">{entry.summary ?? entry.name}</span>
                  </span>
                  <span
                    className={cn(
                      'whitespace-nowrap font-bold',
                      STATUS_TEXT[entry.status],
                    )}
                  >
                    {statusWord(entry.status)}
                  </span>
                </button>
                {expanded ? (
                  <div
                    className={cn(
                      'mt-1 rounded-[var(--radius-md)] border',
                      'border-[var(--color-border)] px-3 py-2',
                    )}
                  >
                    <p className="font-mono text-xs">Tool: {entry.name}</p>
                    {seconds ? (
                      <p className="font-mono text-xs">Duration: {seconds}</p>
                    ) : null}
                    {entry.args !== undefined ? (
                      <pre className="whitespace-pre-wrap font-mono text-xs">
                        {JSON.stringify(entry.args, null, 2)}
                      </pre>
                    ) : null}
                    {entry.resultBrief ? (
                      <p className="font-mono text-xs">{entry.resultBrief}</p>
                    ) : null}
                    {entry.errorCode ? (
                      <p className="font-mono text-xs">Error code: {entry.errorCode}</p>
                    ) : null}
                  </div>
                ) : null}
              </div>
            </li>
          );
        })}
      </ol>
    </section>
  );
}
