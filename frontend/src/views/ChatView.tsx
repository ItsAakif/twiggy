// The Genie chat view (G1), restyled on the redesign primitives. Pure consumer
// of the ChatProvider: streaming deltas rendered incrementally, the tool trace,
// clarify chips, the confirmation card with the full bill, the over-limit second
// confirmation, suggestion chips under the latest agent choice question, and
// run.end driving whether the input is enabled. All session state lives in the
// provider, so switching views and coming back keeps the conversation and the
// server session. Legacy chat classes are dropped: unlayered app.css rules
// would beat the Tailwind utilities.

import { useEffect, useRef } from 'react';
import {
  ChatInput,
  ClarifyCard,
  ConfirmCard,
  OrderPlacedCard,
  StreamErrorNote,
} from '../components/chat/chatParts';
import { MessageBubble } from '../components/chat/MessageBubble';
import { StreamingDots } from '../components/chat/StreamingDots';
import { SuggestionChips } from '../components/chat/SuggestionChips';
import { TracePanel } from '../components/chat/TracePanel';
import { FadeIn } from '../components/Motion';
import { useChat } from '../state/chat';

function inputHint(streaming: boolean, finishReason: string | null): string {
  if (streaming) {
    return 'Genie is working...';
  }
  switch (finishReason) {
    case 'awaiting_confirmation':
      return 'Reply yes, no, or an edit';
    case 'clarify':
      return 'Answer above, or type your own';
    case 'order_placed':
      return 'Ask Genie for anything else';
    case 'refused':
      return 'Ask for something else';
    case 'max_turns':
    case 'error':
      return 'Try your request again';
    default:
      return 'Ask Genie for something to eat';
  }
}

export function ChatView({ onViewOrders }: { onViewOrders: () => void }) {
  const { state, send, acknowledgeConfirm } = useChat();
  const scrollRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const element = scrollRef.current;
    if (element) {
      element.scrollTop = element.scrollHeight;
    }
  }, [
    state.messages,
    state.trace,
    state.clarify,
    state.confirm,
    state.placedOrder,
    state.orderStatus,
    state.suggestions,
  ]);

  const streaming = state.streaming;
  // Chips belong to the latest agent message only; a user send clears them in
  // the reducer, so they can never sit under an older message.
  const lastGenieId =
    [...state.messages].reverse().find((message) => message.role === 'genie')?.id ?? null;

  return (
    <section
      aria-label="Chat with Genie"
      className="mx-auto flex max-w-[720px] flex-col gap-3"
    >
      <div
        ref={scrollRef}
        className="flex max-h-[calc(100vh-300px)] min-h-[240px] flex-col gap-3 overflow-y-auto p-1"
      >
        {state.messages.length === 0 && !streaming ? (
          <p
            className={
              "rounded-[var(--radius-card)] border border-[var(--color-border)] " +
              "bg-[var(--surface)] p-4 text-sm text-[var(--text-muted)]"
            }
          >
            Ask Genie for something, for example something spicy under ₹300 with no
            peanuts, vegetarian.
          </p>
        ) : null}

        {state.messages.map((message) => {
          const isAgent = message.role === 'genie';
          return (
            <FadeIn key={message.id}>
              <MessageBubble role={isAgent ? 'agent' : 'user'} text={message.content}>
                {isAgent ? <StreamingDots active={message.pending} /> : null}
                {message.id === lastGenieId && state.suggestions.length > 0 ? (
                  <SuggestionChips
                    options={state.suggestions}
                    disabled={streaming}
                    onPick={(option) => void send(option)}
                  />
                ) : null}
              </MessageBubble>
            </FadeIn>
          );
        })}

        <TracePanel events={state.trace} />

        {state.clarify ? (
          <ClarifyCard
            clarify={state.clarify}
            disabled={streaming}
            onChoose={(value) => void send(value)}
          />
        ) : null}

        {state.confirm ? (
          <ConfirmCard
            confirm={state.confirm}
            disabled={streaming}
            onSend={(text) => void send(text)}
            onAcknowledge={acknowledgeConfirm}
          />
        ) : null}

        {state.placedOrder ? (
          <OrderPlacedCard
            order={state.placedOrder}
            liveStatus={state.orderStatus}
            onViewOrders={onViewOrders}
          />
        ) : null}

        {state.streamError ? <StreamErrorNote message={state.streamError.message} /> : null}

        {state.finishReason === 'awaiting_confirmation' && state.confirm ? (
          <p className="text-xs text-[var(--text-muted)]">
            Waiting for your confirmation above.
          </p>
        ) : null}
      </div>

      <ChatInput
        disabled={streaming}
        hint={inputHint(streaming, state.finishReason)}
        onSend={(text) => void send(text)}
      />
    </section>
  );
}
