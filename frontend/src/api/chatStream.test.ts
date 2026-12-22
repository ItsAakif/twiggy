import { afterEach, describe, expect, it, vi } from 'vitest';
import { ApiError, setToken } from './http';
import { streamChatTurn, toChatStreamEvent } from './chatStream';
import type { ChatStreamEvent } from '../types';

const USAGE = {
  input_tokens: 120,
  output_tokens: 40,
  total_tokens: 160,
  cost_usd: 0.0012,
  model: 'test-model',
  provider: 'test-provider',
};

function streamResponse(chunks: string[], status = 200): Response {
  const encoder = new TextEncoder();
  const stream = new ReadableStream<Uint8Array>({
    start(controller) {
      for (const chunk of chunks) {
        controller.enqueue(encoder.encode(chunk));
      }
      controller.close();
    },
  });
  return new Response(stream, {
    status,
    headers: { 'Content-Type': 'text/event-stream' },
  });
}

function jsonResponse(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { 'Content-Type': 'application/json' },
  });
}

afterEach(() => {
  vi.unstubAllGlobals();
  setToken(null);
});

describe('toChatStreamEvent', () => {
  it('maps known event names and drops unknown ones', () => {
    expect(toChatStreamEvent({ event: 'run.start', data: {}, id: '1', retry: null })).not.toBeNull();
    expect(toChatStreamEvent({ event: 'telemetry.ping', data: {}, id: null, retry: null })).toBeNull();
  });
});

describe('streamChatTurn', () => {
  it('sends the bearer header and maps a multi-event stream in order', async () => {
    setToken('jwt-1');
    const fetchMock = vi.fn().mockResolvedValue(
      streamResponse([
        'event: run.start\ndata: {"run_id":"r1","turn_id":"t1","session_id":"s1","resumed":false,"ts":"2026-12-22T10:00:00Z"}\nid: 1\n\n',
        'event: message.delta\ndata: {"message_id":"m1","seq":1,"delta":"Hello"}\nid: 2\n\n',
        'event: run.end\ndata: {"run_id":"r1","turn_id":"t1","finish_reason":"answered","usage":' +
          JSON.stringify(USAGE) +
          ',"tool_call_count":0,"latency_ms":42}\nid: 3\n\n',
      ]),
    );
    vi.stubGlobal('fetch', fetchMock);

    const events: ChatStreamEvent[] = [];
    await streamChatTurn({
      body: { message: 'hello', client_turn_id: 'c1' },
      onEvent: (event) => events.push(event),
    });

    const [url, init] = fetchMock.mock.calls[0] as [string, RequestInit];
    expect(url).toContain('/api/chat/turns');
    expect((init.headers as Record<string, string>)['Authorization']).toBe('Bearer jwt-1');
    expect(JSON.parse(init.body as string)).toEqual({ message: 'hello', client_turn_id: 'c1' });

    expect(events.map((event) => event.event)).toEqual(['run.start', 'message.delta', 'run.end']);
    expect(events[2].data).toMatchObject({ finish_reason: 'answered', usage: USAGE });
  });

  it('drops unknown events without disturbing the known ones', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(
        streamResponse([
          'event: telemetry.ping\ndata: {"x":1}\n\n',
          'event: usage\ndata: {"input_tokens":5,"output_tokens":2,"cost_usd":0.0001}\n\n',
        ]),
      ),
    );
    const events: ChatStreamEvent[] = [];
    await streamChatTurn({ body: { message: 'hi' }, onEvent: (event) => events.push(event) });
    expect(events.map((event) => event.event)).toEqual(['usage']);
  });

  it('keeps the event name when a CRLF pair is split across two chunks', async () => {
    // The \r ends chunk one and the \n opens chunk two: the parser must hold the
    // trailing \r instead of treating it as a complete line terminator.
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(
        streamResponse([
          'event: run.start\r',
          '\ndata: {"run_id":"r1","turn_id":"t1","session_id":"s1","resumed":false,"ts":"t"}\r\n\r\n',
        ]),
      ),
    );
    const events: ChatStreamEvent[] = [];
    await streamChatTurn({ body: { message: 'hi' }, onEvent: (event) => events.push(event) });
    expect(events).toHaveLength(1);
    expect(events[0].event).toBe('run.start');
  });

  it('reports a malformed data line through onParseError and keeps reading', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(
        streamResponse([
          'event: message.delta\ndata: {not json\n\n',
          'event: usage\ndata: {"input_tokens":5,"output_tokens":2,"cost_usd":0.0001}\n\n',
        ]),
      ),
    );
    const events: ChatStreamEvent[] = [];
    const parseErrors: string[] = [];
    await streamChatTurn({
      body: { message: 'hi' },
      onEvent: (event) => events.push(event),
      onParseError: (raw) => parseErrors.push(raw),
    });
    expect(parseErrors).toEqual(['{not json']);
    expect(events.map((event) => event.event)).toEqual(['usage']);
  });

  it('throws an ApiError from the error envelope when the stream does not open', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(
        jsonResponse(401, {
          error: { code: 'identity_invalid', message: 'missing or invalid token', details: {} },
        }),
      ),
    );
    const promise = streamChatTurn({ body: { message: 'hi' }, onEvent: () => {} });
    await expect(promise).rejects.toMatchObject({ code: 'identity_invalid', status: 401 });
    await promise.catch((error: unknown) => {
      expect(error).toBeInstanceOf(ApiError);
    });
  });
});
