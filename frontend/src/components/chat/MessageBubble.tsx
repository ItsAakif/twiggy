// Presentational chat bubble for the redesign. Alignment carries the role: user
// bubbles sit right on the strong brand fill with white text (AA pair from the
// tokens), agent bubbles sit left on the surface with a hairline border. The
// optional avatar renders beside the bubble (mascot for the agent, initial for
// the user). The text is always a React text child; children render under it
// (streaming dots, suggestion chips). No legacy bubble classes: unlayered
// app.css rules would beat the utilities.

import type { ReactNode } from 'react';
import { cn } from '../primitives/utils';

export interface MessageBubbleProps {
  role: 'user' | 'agent';
  text: string;
  avatar?: ReactNode;
  children?: ReactNode;
}

export function MessageBubble({ role, text, avatar, children }: MessageBubbleProps) {
  const isUser = role === 'user';
  return (
    <div className={cn('flex items-end gap-2', isUser ? 'justify-end' : 'justify-start')}>
      {isUser ? null : avatar}
      <div
        className={cn(
          'max-w-[85%] rounded-[var(--radius-xl)] px-4 py-3 shadow-[var(--shadow-1)]',
          isUser
            ? 'bg-[var(--brand-strong)] text-[var(--color-on-action)]'
            : 'border border-[var(--color-border)] bg-[var(--surface)] text-[var(--text)]',
        )}
      >
        <p className="whitespace-pre-wrap text-sm leading-relaxed">{text}</p>
        {children}
      </div>
      {isUser ? avatar : null}
    </div>
  );
}
