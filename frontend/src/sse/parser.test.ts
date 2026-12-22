import { describe, expect, it } from 'vitest';
import { createSseParser, type SseEvent, type SseParserError } from './parser';

function collect() {
  const events: SseEvent[] = [];
  const errors: SseParserError[] = [];
  const parser = createSseParser({
    onEvent: (event) => events.push(event),
    onError: (error) => errors.push(error),
  });
  return { events, errors, parser };
}

describe('SSE parser', () => {
  it('parses one complete event in a single chunk', () => {
    const { events, errors, parser } = collect();
    parser.feed('event: run.start\ndata: {"run_id":"r1"}\nid: 1\n\n');
    parser.flush();
    expect(errors).toHaveLength(0);
    expect(events).toHaveLength(1);
    expect(events[0].event).toBe('run.start');
    expect(events[0].data).toEqual({ run_id: 'r1' });
    expect(events[0].id).toBe('1');
  });

  it('reassembles events split across fragmented chunks', () => {
    const { events, parser } = collect();
    const wire =
      'event: message.delta\ndata: {"message_id":"m1","seq":1,"delta":"Hel"}\n\n' +
      'event: message.delta\ndata: {"message_id":"m1","seq":2,"delta":"lo"}\n\n';
    // Feed one character at a time, the harshest fragmentation.
    for (const char of wire) {
      parser.feed(char);
    }
    parser.flush();
    expect(events).toHaveLength(2);
    expect(events[0].data).toEqual({ message_id: 'm1', seq: 1, delta: 'Hel' });
    expect(events[1].data).toEqual({ message_id: 'm1', seq: 2, delta: 'lo' });
  });

  it('handles CRLF line endings', () => {
    const { events, parser } = collect();
    parser.feed('event: run.end\r\ndata: {"finish_reason":"answered"}\r\n\r\n');
    parser.flush();
    expect(events).toHaveLength(1);
    expect(events[0].event).toBe('run.end');
  });

  it('keeps the event name when a CRLF pair is split across chunks, byte by byte', () => {
    const { events, errors, parser } = collect();
    const wire = 'event: run.start\r\ndata: {"run_id":"r1"}\r\n\r\n';
    for (const char of wire) {
      parser.feed(char);
    }
    parser.flush();
    expect(errors).toHaveLength(0);
    expect(events).toHaveLength(1);
    expect(events[0].event).toBe('run.start');
    expect(events[0].data).toEqual({ run_id: 'r1' });
  });

  it('ignores ping comment lines and heartbeats between events', () => {
    const { events, errors, parser } = collect();
    parser.feed(': ping\n\nevent: usage\ndata: {"input_tokens":10}\n\n: ping\n\n');
    parser.flush();
    expect(errors).toHaveLength(0);
    expect(events).toHaveLength(1);
    expect(events[0].event).toBe('usage');
  });

  it('parses a multi-event stream delivered in one chunk, in order', () => {
    const { events, parser } = collect();
    parser.feed(
      'event: run.start\ndata: {"run_id":"r1"}\nid: 1\n\n' +
        'event: tool.start\ndata: {"tool_call_id":"t1","name":"search_restaurants"}\nid: 2\n\n' +
        'event: tool.end\ndata: {"tool_call_id":"t1","status":"ok"}\nid: 3\n\n' +
        'event: run.end\ndata: {"finish_reason":"answered"}\nid: 4\n\n',
    );
    parser.flush();
    expect(events.map((event) => event.event)).toEqual([
      'run.start',
      'tool.start',
      'tool.end',
      'run.end',
    ]);
    expect(events.map((event) => event.id)).toEqual(['1', '2', '3', '4']);
  });

  it('reports a malformed data line through onError and keeps parsing', () => {
    const { events, errors, parser } = collect();
    parser.feed('event: message.delta\ndata: {not valid json\n\n');
    parser.feed('event: run.end\ndata: {"finish_reason":"error"}\n\n');
    parser.flush();
    expect(errors).toHaveLength(1);
    expect(errors[0].raw).toBe('{not valid json');
    expect(events).toHaveLength(1);
    expect(events[0].event).toBe('run.end');
  });

  it('joins multiple data lines with a newline before parsing', () => {
    const { events, errors, parser } = collect();
    parser.feed('data: [1,\ndata: 2]\n\n');
    parser.flush();
    expect(errors).toHaveLength(0);
    expect(events[0].data).toEqual([1, 2]);
  });

  it('captures retry and carries the last id forward to events without one', () => {
    const { events, parser } = collect();
    parser.feed('retry: 3000\nid: 7\nevent: run.start\ndata: {"a":1}\n\n');
    parser.feed('event: message.delta\ndata: {"b":2}\n\n');
    parser.flush();
    expect(events[0].retry).toBe(3000);
    expect(events[0].id).toBe('7');
    expect(events[1].id).toBe('7');
    expect(events[1].retry).toBe(3000);
  });

  it('dispatches a trailing event that has no final blank line on flush', () => {
    const { events, parser } = collect();
    parser.feed('event: run.end\ndata: {"finish_reason":"answered"}\n');
    expect(events).toHaveLength(0);
    parser.flush();
    expect(events).toHaveLength(1);
  });

  it('defaults the event name to message when no event line is present', () => {
    const { events, parser } = collect();
    parser.feed('data: {"x":1}\n\n');
    parser.flush();
    expect(events[0].event).toBe('message');
  });

  it('strips a leading byte order mark', () => {
    const { events, errors, parser } = collect();
    const bom = String.fromCharCode(0xfeff);
    parser.feed(bom + 'event: run.start\ndata: {"a":1}\n\n');
    parser.flush();
    expect(errors).toHaveLength(0);
    expect(events[0].event).toBe('run.start');
  });
});
