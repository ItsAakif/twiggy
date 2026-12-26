// Tool trace panel for the redesign. Same data shape and expand interaction as
// the legacy panel: one row per tool call, click to expand the args and result
// brief. The status word always accompanies the color, so state is never
// color-only.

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

export function TracePanel({ events }: { events: ToolTraceEntry[] }) {
  const [expandedId, setExpandedId] = useState<string | null>(null);
  if (events.length === 0) {
    return null;
  }
  return (
    <section aria-label="Tool call trace" className="flex flex-col gap-2">
      <h3 className="text-xs font-semibold uppercase tracking-wide text-[var(--text-muted)]">
        Tool calls
      </h3>
      <ul className="m-0 flex list-none flex-col gap-2 p-0">
        {events.map((entry) => {
          const expanded = expandedId === entry.toolCallId;
          const seconds =
            entry.durationMs !== null ? `${(entry.durationMs / 1000).toFixed(1)}s` : null;
          return (
            <li key={entry.toolCallId}>
              <button
                type="button"
                aria-expanded={expanded}
                onClick={() => setExpandedId(expanded ? null : entry.toolCallId)}
                className={cn(
                  'flex min-h-11 w-full items-center justify-between gap-2',
                  'rounded-[var(--radius-md)] border border-[var(--color-border-control)]',
                  'bg-[var(--surface-muted)] px-3 py-2 text-left text-xs',
                  'font-semibold text-[var(--text-muted)]',
                )}
              >
                <span>
                  {entry.summary ?? entry.name}
                  {seconds ? ` in ${seconds}` : ''}
                </span>
                <span
                  className={cn('whitespace-nowrap font-bold', STATUS_TEXT[entry.status])}
                >
                  {seconds ? `${seconds}, ` : ''}
                  {statusWord(entry.status)}
                </span>
              </button>
              {expanded ? (
                <div
                  className={cn(
                    'rounded-b-[var(--radius-md)] border border-t-0',
                    'border-[var(--color-border)] px-3 py-2',
                  )}
                >
                  <p className="font-mono text-xs">Tool: {entry.name}</p>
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
            </li>
          );
        })}
      </ul>
    </section>
  );
}
