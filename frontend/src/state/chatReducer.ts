// Chat state machine. Pure reducer over the frozen SSE event union, so the
// streaming behavior is unit-testable without a browser. cart.updated events are
// intercepted by the view (they update the cart store), everything else lands here.

import type {
  ChatStreamEvent,
  ClarifyEvent,
  ConfirmRequestEvent,
  DishCard,
  FinishReason,
  OrderPlacedEvent,
  OrderStatusEvent,
  UsageEvent,
} from '../types';
import { detectChoiceOptions } from '../utils/choiceDetector';

export interface ChatMessage {
  id: string;
  role: 'user' | 'genie';
  content: string;
  pending: boolean;
  /** Suggestion cards attached to this answer, when the turn searched dishes. */
  dishes?: DishCard[];
}

function cardDishes(raw: unknown): DishCard[] | undefined {
  if (!Array.isArray(raw)) {
    return undefined;
  }
  const dishes = raw.filter(
    (dish): dish is DishCard =>
      typeof dish === 'object' &&
      dish !== null &&
      typeof (dish as DishCard).dish_id === 'string' &&
      typeof (dish as DishCard).name === 'string',
  );
  return dishes.length > 0 ? dishes.slice(0, 6) : undefined;
}

export interface ToolTraceEntry {
  toolCallId: string;
  name: string;
  status: 'running' | 'ok' | 'rejected' | 'error';
  summary: string | null;
  durationMs: number | null;
  errorCode: string | null;
  resultBrief: string | null;
  args: unknown;
}

export interface ConfirmState extends ConfirmRequestEvent {
  acknowledged: boolean;
}

export interface ChatState {
  sessionId: string | null;
  runId: string | null;
  messages: ChatMessage[];
  // Clickable option chips for the latest agent choice question. Derived only
  // from the final message.end text, never from streaming deltas, and cleared
  // the moment the user sends anything.
  suggestions: string[];
  trace: ToolTraceEntry[];
  clarify: ClarifyEvent | null;
  confirm: ConfirmState | null;
  placedOrder: OrderPlacedEvent | null;
  orderStatus: OrderStatusEvent | null;
  usage: UsageEvent | null;
  streamError: { code: string; message: string; retryable: boolean } | null;
  streaming: boolean;
  finishReason: FinishReason | null;
}

export const initialChatState: ChatState = {
  sessionId: null,
  runId: null,
  messages: [],
  suggestions: [],
  trace: [],
  clarify: null,
  confirm: null,
  placedOrder: null,
  orderStatus: null,
  usage: null,
  streamError: null,
  streaming: false,
  finishReason: null,
};

export type ChatAction =
  | { type: 'user-message'; id: string; content: string }
  | { type: 'stream-start' }
  | { type: 'stream-event'; event: ChatStreamEvent }
  | { type: 'stream-closed' }
  | { type: 'acknowledge-confirm' }
  | { type: 'stream-failed'; message: string }
  | { type: 'reset' };

export function chatReducer(state: ChatState, action: ChatAction): ChatState {
  switch (action.type) {
    case 'user-message':
      return {
        ...state,
        messages: [
          ...state.messages,
          { id: action.id, role: 'user', content: action.content, pending: false },
        ],
        // A user send retires the previous turn's chips immediately.
        suggestions: [],
      };
    case 'stream-start':
      return { ...state, streaming: true, streamError: null, finishReason: null };
    case 'stream-failed':
      return {
        ...state,
        streaming: false,
        finishReason: 'error',
        streamError: { code: 'stream_failed', message: action.message, retryable: true },
      };
    case 'stream-closed':
      // Dispatched after the reader loop ends, whatever the cause. run.end normally
      // lands first and already cleared streaming; if the stream ends without it
      // (server crash, proxy timeout, truncated body) the input must not stay
      // disabled forever, so close the turn as an error with a visible note.
      if (!state.streaming && state.finishReason !== null) {
        return state;
      }
      const closedEarly = state.finishReason === null;
      return {
        ...state,
        streaming: false,
        finishReason: state.finishReason ?? 'error',
        streamError:
          closedEarly && state.streamError === null
            ? {
                code: 'stream_closed_early',
                message: 'The reply stopped early. Retry your message.',
                retryable: true,
              }
            : state.streamError,
      };
    case 'acknowledge-confirm':
      return state.confirm
        ? { ...state, confirm: { ...state.confirm, acknowledged: true } }
        : state;
    case 'reset':
      return initialChatState;
    case 'stream-event':
      return reduceEvent(state, action.event);
  }
}

function reduceEvent(state: ChatState, event: ChatStreamEvent): ChatState {
  switch (event.event) {
    case 'run.start':
      // A new run resolves any parked clarify or confirm card from the last turn,
      // and the tool trace shows the current run only.
      return {
        ...state,
        streaming: true,
        sessionId: event.data.session_id,
        runId: event.data.run_id,
        finishReason: null,
        streamError: null,
        clarify: null,
        confirm: null,
        trace: [],
      };
    case 'message.delta': {
      const data = event.data;
      const exists = state.messages.some(
        (message) => message.id === data.message_id && message.role === 'genie',
      );
      if (!exists) {
        return {
          ...state,
          messages: [
            ...state.messages,
            { id: data.message_id, role: 'genie', content: data.delta, pending: true },
          ],
        };
      }
      return {
        ...state,
        messages: state.messages.map((message) =>
          message.id === data.message_id && message.role === 'genie'
            ? { ...message, content: message.content + data.delta, pending: true }
            : message,
        ),
      };
    }
    case 'message.end': {
      const data = event.data;
      const dishes = cardDishes(data.dishes);
      // Chips derive only from this final text; a non-choice answer clears any
      // previous suggestions because the detector returns an empty array.
      const suggestions = detectChoiceOptions(data.content);
      const exists = state.messages.some(
        (message) => message.id === data.message_id && message.role === 'genie',
      );
      if (!exists) {
        return {
          ...state,
          messages: [
            ...state.messages,
            {
              id: data.message_id,
              role: 'genie',
              content: data.content,
              pending: false,
              dishes,
            },
          ],
          suggestions,
        };
      }
      return {
        ...state,
        messages: state.messages.map((message) =>
          message.id === data.message_id && message.role === 'genie'
            ? {
                ...message,
                content: data.content,
                pending: false,
                dishes: dishes ?? message.dishes,
              }
            : message,
        ),
        suggestions,
      };
    }
    case 'tool.start': {
      const data = event.data;
      const exists = state.trace.some((entry) => entry.toolCallId === data.tool_call_id);
      if (exists) {
        return {
          ...state,
          trace: state.trace.map((entry) =>
            entry.toolCallId === data.tool_call_id
              ? { ...entry, status: 'running', args: data.args, name: data.name }
              : entry,
          ),
        };
      }
      return {
        ...state,
        trace: [
          ...state.trace,
          {
            toolCallId: data.tool_call_id,
            name: data.name,
            status: 'running',
            summary: null,
            durationMs: null,
            errorCode: null,
            resultBrief: null,
            args: data.args,
          },
        ],
      };
    }
    case 'tool.end': {
      const data = event.data;
      return {
        ...state,
        trace: state.trace.map((entry) =>
          entry.toolCallId === data.tool_call_id
            ? {
                ...entry,
                name: data.name,
                status: data.status,
                summary: data.summary,
                durationMs: data.duration_ms,
                errorCode: data.error_code ?? null,
                resultBrief: data.result_brief ?? null,
              }
            : entry,
        ),
      };
    }
    case 'clarify':
      return { ...state, clarify: event.data };
    case 'confirm.request':
      return { ...state, confirm: { ...event.data, acknowledged: false } };
    case 'order.placed':
      // A new placed order starts a fresh tracking slot; any previous frame belongs
      // to the earlier order and must not sit in the slot for the new card.
      return { ...state, placedOrder: event.data, confirm: null, orderStatus: null };
    case 'order.status': {
      const data = event.data;
      // The chat shows a single placed-order card, so a frame for a different order
      // must not overwrite the tracked one (the orders view covers the rest). The
      // card keeps its own order_id match as a second guard. Before any order.placed
      // in this session, catch-up frames are stored as-is.
      if (state.placedOrder && data.order_id !== state.placedOrder.order_id) {
        return state;
      }
      return { ...state, orderStatus: data };
    }
    case 'usage':
      return { ...state, usage: event.data };
    case 'error':
      return {
        ...state,
        streamError: {
          code: event.data.code,
          message: event.data.message,
          retryable: event.data.retryable,
        },
      };
    case 'run.end':
      return {
        ...state,
        streaming: false,
        runId: event.data.run_id,
        finishReason: event.data.finish_reason,
      };
    case 'cart.updated':
      // Handled by the view, which forwards the cart into the cart store.
      return state;
  }
}
