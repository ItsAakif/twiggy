// The Genie chat view, the flagship experience: a time-of-day greeting hero
// with the mascot, suggestion cards and quick chips when the conversation is
// empty; the message list with avatars, the tool-trace timeline, clarify
// chips, the confirmation card with the full bill, the over-limit second
// confirmation, and the order placed card once a conversation is running; and
// the anchored input bar at the bottom of the column. A New chat button
// resets the transcript client-side through the provider's existing resetChat,
// so the next send starts a fresh server session. Pure consumer of the
// ChatProvider: all session state lives there, so switching views and coming
// back keeps the conversation and the server session. Every hero card, chip
// and button sends through the same send function, byte-identical to typing
// the text. Legacy chat classes are dropped: unlayered app.css rules would
// beat the Tailwind utilities.

import { useEffect, useRef, useState } from 'react';
import {
  ClarifyCard,
  ConfirmCard,
  OrderPlacedCard,
  StreamErrorNote,
} from '../components/chat/chatParts';
import { ChatInput } from '../components/chat/ChatInput';
import { GreetingHero } from '../components/chat/GreetingHero';
import { MessageList } from '../components/chat/MessageList';
import { buildSuggestions } from '../components/chat/suggestions';
import { Button } from '../components/primitives';
import { useAuth } from '../state/auth';
import { takePendingAsk } from '../utils/pendingAsk';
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
      return 'Ask Genie to order...';
  }
}

export function ChatView({ onViewOrders }: { onViewOrders: () => void }) {
  const { state, send, acknowledgeConfirm, resetChat } = useChat();
  const { profile } = useAuth();
  const [draft, setDraft] = useState('');
  const scrollRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    // A landing-page request card clicked earlier hands its exact words over
    // here; they land in the composer, ready to send.
    const pending = takePendingAsk();
    if (pending) {
      setDraft(pending);
    }
  }, []);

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
  const isEmpty = state.messages.length === 0 && !streaming;
  const suggestions = buildSuggestions(
    profile?.diet ?? null,
    profile?.default_budget_inr ?? null,
  );

  return (
    <section
      aria-label="Chat with Genie"
      className={[
        'flex w-full flex-col gap-3',
        // Full-screen chat: the column fills the viewport so the input anchors
        // at the bottom edge. Mobile subtracts the 56px topbar and the app-main
        // padding (136px bottom clears the cart bar and bottom nav); from md up
        // the sidebar layout has no topbar, so only the app-main padding is
        // subtracted (16px per side at md, 24px per side at lg).
        'h-[calc(100dvh-13rem)] md:h-[calc(100dvh-2rem)]',
        'lg:h-[calc(100dvh-3rem)]',
      ].join(' ')}
    >
      {isEmpty ? null : (
        <div className="flex">
          <Button
            variant="ghost"
            size="sm"
            className="ml-auto"
            disabled={streaming}
            onClick={resetChat}
          >
            New chat
          </Button>
        </div>
      )}

      <div
        ref={scrollRef}
        className="flex min-h-[240px] flex-1 flex-col gap-3 overflow-y-auto p-1"
      >
        {isEmpty ? (
          <GreetingHero
            profileName={profile?.display_name ?? null}
            suggestions={suggestions}
            onSuggestion={(text) => void send(text)}
          />
        ) : null}

        <MessageList
          messages={state.messages}
          streaming={streaming}
          suggestions={state.suggestions}
          onPickSuggestion={(text) => void send(text)}
          userName={profile?.display_name ?? null}
          trace={state.trace}
        />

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
        value={draft}
        onChange={setDraft}
        onSend={(text) => {
          void send(text);
          setDraft('');
        }}
        disabled={streaming}
        placeholder={inputHint(streaming, state.finishReason)}
      />
    </section>
  );
}
