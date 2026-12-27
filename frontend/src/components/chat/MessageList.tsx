// Message list for the flagship chat view: one bubble per message with the
// role avatar (mascot for the agent, thinking while the message is pending,
// happy once complete; an initial circle for the user), streaming dots while
// a reply is pending, and the slice-C suggestion chips under the latest agent
// message only. Chips derive from the final message.end text in the reducer
// and a user send clears them, so they can never sit under an older message.

import { Mascot } from '../brand';
import { FadeIn } from '../Motion';
import type { ChatMessage } from '../../state/chatReducer';
import { MessageBubble } from './MessageBubble';
import { StreamingDots } from './StreamingDots';
import { SuggestionChips } from './SuggestionChips';

export interface MessageListProps {
  messages: ChatMessage[];
  streaming: boolean;
  suggestions: string[];
  onPickSuggestion: (text: string) => void;
  userName?: string | null;
}

export function MessageList({
  messages,
  streaming,
  suggestions,
  onPickSuggestion,
  userName,
}: MessageListProps) {
  const lastGenieId =
    [...messages].reverse().find((message) => message.role === 'genie')?.id ?? null;
  const initial = (userName?.trim().charAt(0) || 'Y').toUpperCase();

  return (
    <>
      {messages.map((message) => {
        const isAgent = message.role === 'genie';
        const avatar = isAgent ? (
          <span
            className={[
              'flex h-9 w-9 shrink-0 items-center justify-center rounded-full',
              'border border-[var(--color-border)] bg-[var(--surface-muted)]',
            ].join(' ')}
          >
            <Mascot expression={message.pending ? 'thinking' : 'happy'} size={28} />
          </span>
        ) : (
          <span
            aria-hidden="true"
            className={[
              'flex h-9 w-9 shrink-0 items-center justify-center rounded-full',
              'bg-[var(--color-action)] text-sm font-bold text-[var(--color-on-action)]',
            ].join(' ')}
          >
            {initial}
          </span>
        );
        return (
          <FadeIn key={message.id}>
            <MessageBubble
              role={isAgent ? 'agent' : 'user'}
              text={message.content}
              avatar={avatar}
            >
              {isAgent ? <StreamingDots active={message.pending} /> : null}
              {message.id === lastGenieId && suggestions.length > 0 ? (
                <SuggestionChips
                  options={suggestions}
                  disabled={streaming}
                  onPick={onPickSuggestion}
                />
              ) : null}
            </MessageBubble>
          </FadeIn>
        );
      })}
    </>
  );
}
