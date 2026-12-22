// Minimal SSE parser for the chat stream. EventSource cannot POST a body or set
// the Authorization header, so the chat client uses fetch plus a ReadableStream
// reader and feeds the text chunks through this parser.
//
// Supported wire format, per the frozen contract: "event: name" lines, "data:
// <single-line JSON>" lines, "id: <seq>", "retry: <ms>", ": ping" comment
// heartbeats, and a blank line between events. Data lines are JSON parsed here so
// a malformed line surfaces as an onError call instead of a thrown exception that
// would kill the stream reader.

export interface SseEvent {
  event: string;
  data: unknown;
  id: string | null;
  retry: number | null;
}

export interface SseParserError {
  message: string;
  raw: string;
}

export interface SseParserHandlers {
  onEvent: (event: SseEvent) => void;
  onError?: (error: SseParserError) => void;
}

export interface SseParser {
  feed: (chunk: string) => void;
  flush: () => void;
}

export function createSseParser(handlers: SseParserHandlers): SseParser {
  let buffer = '';
  let eventName = 'message';
  let dataLines: string[] = [];
  // id and retry persist across events per the SSE spec (last-event-id semantics).
  let lastId: string | null = null;
  let lastRetry: number | null = null;
  let sawFirstChunk = false;

  function resetBlock(): void {
    eventName = 'message';
    dataLines = [];
  }

  function dispatchBlock(): void {
    if (dataLines.length === 0) {
      resetBlock();
      return;
    }
    const raw = dataLines.join('\n');
    let data: unknown;
    try {
      data = JSON.parse(raw);
    } catch {
      handlers.onError?.({ message: 'data line is not valid JSON', raw });
      resetBlock();
      return;
    }
    handlers.onEvent({ event: eventName, data, id: lastId, retry: lastRetry });
    resetBlock();
  }

  function handleLine(line: string): void {
    if (line === '') {
      dispatchBlock();
      return;
    }
    if (line.startsWith(':')) {
      // Comment line, including the ": ping" heartbeat. Never dispatched.
      return;
    }
    const colon = line.indexOf(':');
    const field = colon === -1 ? line : line.slice(0, colon);
    let value = colon === -1 ? '' : line.slice(colon + 1);
    if (value.startsWith(' ')) {
      value = value.slice(1);
    }
    switch (field) {
      case 'event':
        eventName = value;
        break;
      case 'data':
        dataLines.push(value);
        break;
      case 'id':
        if (!value.includes('\0')) {
          lastId = value;
        }
        break;
      case 'retry':
        if (/^[0-9]+$/.test(value)) {
          lastRetry = Number(value);
        }
        break;
      default:
        // Unknown fields are ignored per the SSE spec.
        break;
    }
  }

  function drain(final: boolean): void {
    for (;;) {
      const match = /[\r\n]/.exec(buffer);
      if (match === null) {
        break;
      }
      // A \r sitting at the very end of the buffer may be the first half of a
      // CRLF pair split across two chunks. Treating it as a complete terminator
      // here would dispatch a spurious empty line when the next chunk opens with
      // \n and reset the event name mid-block, so hold it until more data arrives.
      if (!final && buffer[match.index] === '\r' && match.index === buffer.length - 1) {
        break;
      }
      const line = buffer.slice(0, match.index);
      const terminator =
        buffer[match.index] === '\r' && buffer[match.index + 1] === '\n' ? 2 : 1;
      buffer = buffer.slice(match.index + terminator);
      handleLine(line);
    }
    if (final && buffer.length > 0) {
      const line = buffer;
      buffer = '';
      handleLine(line);
    }
  }

  return {
    feed(chunk: string): void {
      let text = chunk;
      if (!sawFirstChunk) {
        sawFirstChunk = true;
        if (text.charCodeAt(0) === 0xfeff) {
          text = text.slice(1);
        }
      }
      buffer += text;
      drain(false);
    },
    flush(): void {
      drain(true);
      // A trailing event without a final blank line still counts.
      dispatchBlock();
    },
  };
}
