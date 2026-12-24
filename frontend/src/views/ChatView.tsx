// The Genie chat view (G1). Pure consumer of the ChatProvider: streaming deltas
// rendered incrementally, the tool trace, clarify chips, the confirmation card
// with the full bill, the over-limit second confirmation, and run.end driving
// whether the input is enabled. All session state lives in the provider, so
// switching views and coming back keeps the conversation and the server session.

import { useEffect, useRef } from 'react';
import {
  ChatInput,
  ClarifyCard,
  ConfirmCard,
  MessageBubble,
  OrderPlacedCard,
  StreamErrorNote,
  ToolTracePanel,
} from '../components/chat/chatParts';
import { StateText } from '../components/ui';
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
  }, [state.messages, state.trace, state.clarify, state.confirm, state.placedOrder, state.orderStatus]);

  const streaming = state.streaming;

  return (
    <section className="chat-view" aria-label="Chat with Genie">
      <div className="chat-stream" ref={scrollRef}>
        {state.messages.length === 0 && !streaming ? (
          <StateText>
            Ask Genie for something, for example something spicy under ₹300 with no
            peanuts, vegetarian.
          </StateText>
        ) : null}

        {state.messages.map((message) => (
          <MessageBubble key={message.id} message={message} />
        ))}

        <ToolTracePanel entries={state.trace} />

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
          <p className="hint">Waiting for your confirmation above.</p>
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
