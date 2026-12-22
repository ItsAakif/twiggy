// Chat session state, lifted above the view switch so switching views never
// unmounts the conversation: the transcript, the server session_id and any parked
// clarify or confirm card live here, and ChatView is a pure consumer. Mounted
// inside CartProvider because cart.updated events push straight into the cart store.

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useReducer,
  useRef,
  type ReactNode,
} from 'react';
import { streamChatTurn } from '../api/chatStream';
import { toApiError } from '../api/http';
import { useAuth } from './auth';
import { useCart } from './cart';
import { chatReducer, initialChatState, type ChatState } from './chatReducer';

interface ChatContextValue {
  state: ChatState;
  send: (text: string) => Promise<void>;
  acknowledgeConfirm: () => void;
  resetChat: () => void;
}

const ChatContext = createContext<ChatContextValue | null>(null);

interface LastAttempt {
  text: string;
  clientTurnId: string;
  completed: boolean;
}

export function ChatProvider({ children }: { children: ReactNode }) {
  const [state, dispatch] = useReducer(chatReducer, initialChatState);
  const { status } = useAuth();
  const { setCart } = useCart();
  const sessionIdRef = useRef<string | null>(null);
  sessionIdRef.current = state.sessionId;
  const lastAttemptRef = useRef<LastAttempt | null>(null);

  // A logout ends the server session as well, so the local transcript goes with it.
  useEffect(() => {
    if (status === 'anonymous') {
      dispatch({ type: 'reset' });
      lastAttemptRef.current = null;
    }
  }, [status]);

  const send = useCallback(
    async (text: string) => {
      const trimmed = text.trim();
      if (!trimmed) {
        return;
      }
      // The client_turn_id is the contract's dedupe key: a retry of the same text
      // after a turn that never completed reuses it, a genuinely new message gets
      // a fresh id. The bubble id is separate so a retry never duplicates a key.
      const last = lastAttemptRef.current;
      const isRetry = last !== null && last.text === trimmed && !last.completed;
      const clientTurnId = isRetry ? last.clientTurnId : crypto.randomUUID();
      lastAttemptRef.current = { text: trimmed, clientTurnId, completed: false };

      dispatch({ type: 'user-message', id: crypto.randomUUID(), content: trimmed });
      dispatch({ type: 'stream-start' });
      try {
        await streamChatTurn({
          body: {
            session_id: sessionIdRef.current ?? undefined,
            message: trimmed,
            client_turn_id: clientTurnId,
          },
          onEvent: (event) => {
            if (event.event === 'cart.updated') {
              setCart(event.data.cart);
              return;
            }
            if (
              event.event === 'run.end' &&
              lastAttemptRef.current?.clientTurnId === clientTurnId
            ) {
              lastAttemptRef.current.completed = true;
            }
            dispatch({ type: 'stream-event', event });
          },
        });
      } catch (cause) {
        if (cause instanceof DOMException && cause.name === 'AbortError') {
          return;
        }
        dispatch({ type: 'stream-failed', message: toApiError(cause).message });
      } finally {
        // Whatever ended the reader loop, the turn is over: run.end normally lands
        // first, and this clears streaming when it did not.
        dispatch({ type: 'stream-closed' });
      }
    },
    [setCart],
  );

  const acknowledgeConfirm = useCallback(() => {
    dispatch({ type: 'acknowledge-confirm' });
  }, []);

  const resetChat = useCallback(() => {
    dispatch({ type: 'reset' });
    lastAttemptRef.current = null;
  }, []);

  const value = useMemo<ChatContextValue>(
    () => ({ state, send, acknowledgeConfirm, resetChat }),
    [state, send, acknowledgeConfirm, resetChat],
  );

  return <ChatContext.Provider value={value}>{children}</ChatContext.Provider>;
}

export function useChat(): ChatContextValue {
  const context = useContext(ChatContext);
  if (!context) {
    throw new Error('useChat must be used inside ChatProvider');
  }
  return context;
}
