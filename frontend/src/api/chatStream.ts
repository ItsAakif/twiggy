// Chat stream client. POST /api/chat/turns answers text/event-stream, and
// EventSource cannot set the Authorization header or send a body, so this uses
// fetch with a ReadableStream reader and the hand-written SSE parser.

import { API_BASE, ApiError, getToken, throwIfNotOk } from './http';
import { createSseParser, type SseEvent } from '../sse/parser';
import type {
  CartUpdatedEvent,
  ChatStreamEvent,
  ClarifyEvent,
  ConfirmRequestEvent,
  MessageDeltaEvent,
  MessageEndEvent,
  OrderPlacedEvent,
  OrderStatusEvent,
  RunEndEvent,
  RunStartEvent,
  StreamErrorEvent,
  ToolEndEvent,
  ToolStartEvent,
  UsageEvent,
} from '../types';

export interface ChatTurnBody {
  session_id?: string;
  message: string;
  client_turn_id?: string;
}

// Maps a raw parser event onto the frozen contract union. Unknown event names are
// dropped so a newer server cannot crash an older client.
export function toChatStreamEvent(raw: SseEvent): ChatStreamEvent | null {
  switch (raw.event) {
    case 'run.start':
      return { event: 'run.start', data: raw.data as RunStartEvent };
    case 'message.delta':
      return { event: 'message.delta', data: raw.data as MessageDeltaEvent };
    case 'message.end':
      return { event: 'message.end', data: raw.data as MessageEndEvent };
    case 'tool.start':
      return { event: 'tool.start', data: raw.data as ToolStartEvent };
    case 'tool.end':
      return { event: 'tool.end', data: raw.data as ToolEndEvent };
    case 'cart.updated':
      return { event: 'cart.updated', data: raw.data as CartUpdatedEvent };
    case 'clarify':
      return { event: 'clarify', data: raw.data as ClarifyEvent };
    case 'confirm.request':
      return { event: 'confirm.request', data: raw.data as ConfirmRequestEvent };
    case 'order.placed':
      return { event: 'order.placed', data: raw.data as OrderPlacedEvent };
    case 'order.status':
      return { event: 'order.status', data: raw.data as OrderStatusEvent };
    case 'usage':
      return { event: 'usage', data: raw.data as UsageEvent };
    case 'error':
      return { event: 'error', data: raw.data as StreamErrorEvent };
    case 'run.end':
      return { event: 'run.end', data: raw.data as RunEndEvent };
    default:
      return null;
  }
}

export interface StreamChatOptions {
  body: ChatTurnBody;
  signal?: AbortSignal;
  onEvent: (event: ChatStreamEvent) => void;
  onParseError?: (raw: string) => void;
}

export async function streamChatTurn(options: StreamChatOptions): Promise<void> {
  const token = getToken();
  const headers: Record<string, string> = {
    'Content-Type': 'application/json',
    Accept: 'text/event-stream',
  };
  if (token) {
    headers['Authorization'] = `Bearer ${token}`;
  }

  let response: Response;
  try {
    response = await fetch(`${API_BASE}/api/chat/turns`, {
      method: 'POST',
      headers,
      body: JSON.stringify(options.body),
      signal: options.signal,
    });
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') {
      throw error;
    }
    throw new ApiError(
      'network_error',
      'Could not reach Genie. Check the connection and retry.',
      0,
    );
  }

  // Errors before the stream opens arrive as HTTP status plus the JSON envelope.
  await throwIfNotOk(response);

  if (!response.body) {
    throw new ApiError(
      'stream_error',
      'The stream came back empty. Retry the message.',
      response.status,
    );
  }

  const parser = createSseParser({
    onEvent: (raw) => {
      const event = toChatStreamEvent(raw);
      if (event) {
        options.onEvent(event);
      }
    },
    onError: (error) => options.onParseError?.(error.raw),
  });

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  for (;;) {
    const { done, value } = await reader.read();
    if (done) {
      break;
    }
    parser.feed(decoder.decode(value, { stream: true }));
  }
  parser.feed(decoder.decode());
  parser.flush();
}
