import { describe, expect, it } from 'vitest';
import type { ChatStreamEvent, ConfirmRequestEvent, FinishReason } from '../types';
import { chatReducer, initialChatState, type ChatState } from './chatReducer';

const USAGE = {
  input_tokens: 120,
  output_tokens: 40,
  total_tokens: 160,
  cost_usd: 0.0012,
  model: 'test-model',
  provider: 'test-provider',
};

function runEnd(finishReason: FinishReason, overrides: Record<string, unknown> = {}): ChatStreamEvent {
  return {
    event: 'run.end',
    data: {
      run_id: 'r1',
      turn_id: 't1',
      finish_reason: finishReason,
      usage: USAGE,
      tool_call_count: 0,
      latency_ms: 120,
      ...overrides,
    },
  };
}

function runStart(sessionId = 's1', runId = 'r1'): ChatStreamEvent {
  return {
    event: 'run.start',
    data: { run_id: runId, turn_id: 't1', session_id: sessionId, resumed: false, ts: '2026-12-22T10:00:00Z' },
  };
}

function reduceAll(events: ChatStreamEvent[]): ChatState {
  return events.reduce(
    (state, event) => chatReducer(state, { type: 'stream-event', event }),
    initialChatState,
  );
}

function confirmEvent(overrides: Partial<ConfirmRequestEvent> = {}): ChatStreamEvent {
  return {
    event: 'confirm.request',
    data: {
      confirmation_id: 'c1',
      items: [
        {
          dish_id: 'D0001',
          name: 'Mysore Masala Dosa',
          veg_type: 'veg',
          jain_friendly: false,
          allergens: [],
          quantity: 2,
          unit_price_inr: 343,
          line_total_inr: 686,
        },
      ],
      item_count: 2,
      subtotal_inr: 686,
      delivery_fee_inr: 0,
      total_inr: 686,
      currency: 'INR',
      eta_minutes: 30,
      over_2000: false,
      requires_ack: false,
      expires_at: '2026-12-22T10:05:00Z',
      restaurant_id: 'R001',
      restaurant_name: 'Meghana Foods',
      warnings: [],
      ...overrides,
    },
  };
}

describe('chatReducer stream ordering', () => {
  it('accumulates deltas into one genie message and closes it on message.end', () => {
    const state = reduceAll([
      runStart(),
      { event: 'message.delta', data: { message_id: 'm1', seq: 1, delta: 'Here are ' } },
      { event: 'message.delta', data: { message_id: 'm1', seq: 2, delta: 'options.' } },
      { event: 'message.end', data: { message_id: 'm1', content: 'Here are options.', finish_reason: 'stop' } },
      runEnd('answered'),
    ]);
    expect(state.messages).toHaveLength(1);
    expect(state.messages[0]).toMatchObject({
      role: 'genie',
      content: 'Here are options.',
      pending: false,
    });
    expect(state.streaming).toBe(false);
    expect(state.finishReason).toBe('answered');
    expect(state.sessionId).toBe('s1');
  });

  it('tracks a tool call from start to end with status and duration', () => {
    const state = reduceAll([
      { event: 'tool.start', data: { tool_call_id: 'tc1', name: 'search_restaurants', args: { q: 'dosa' }, started_at: '2026-12-22T10:00:00Z' } },
      { event: 'tool.end', data: { tool_call_id: 'tc1', name: 'search_restaurants', status: 'ok', duration_ms: 1200, summary: 'Searched 24 restaurants' } },
    ]);
    expect(state.trace).toHaveLength(1);
    expect(state.trace[0]).toMatchObject({
      toolCallId: 'tc1',
      status: 'ok',
      durationMs: 1200,
      summary: 'Searched 24 restaurants',
    });
  });

  it('clears the tool trace when a new run starts', () => {
    const withTrace = reduceAll([
      runStart(),
      { event: 'tool.start', data: { tool_call_id: 'tc1', name: 'search_restaurants', args: {}, started_at: '2026-12-22T10:00:00Z' } },
      { event: 'tool.end', data: { tool_call_id: 'tc1', name: 'search_restaurants', status: 'ok', duration_ms: 900, summary: 'Searched 24 restaurants' } },
      runEnd('answered'),
    ]);
    expect(withTrace.trace).toHaveLength(1);
    const nextRun = chatReducer(withTrace, { type: 'stream-event', event: runStart('s1', 'r2') });
    expect(nextRun.trace).toHaveLength(0);
  });

  it('holds the confirm card until order.placed, then clears it', () => {
    const before = reduceAll([confirmEvent(), runEnd('awaiting_confirmation')]);
    expect(before.confirm?.confirmation_id).toBe('c1');
    expect(before.confirm?.acknowledged).toBe(false);
    expect(before.finishReason).toBe('awaiting_confirmation');
    expect(before.streaming).toBe(false);

    const after = reduceAll([
      confirmEvent(),
      {
        event: 'order.placed',
        data: {
          order_id: 'o1',
          status: 'PLACED',
          total_inr: 686,
          currency: 'INR',
          eta_minutes: 30,
          estimated_delivery_at: '2026-12-22T10:35:00Z',
          restaurant_name: 'Meghana Foods',
          tracking_url: null,
        },
      },
      runEnd('order_placed'),
    ]);
    expect(after.confirm).toBeNull();
    expect(after.placedOrder?.order_id).toBe('o1');
    expect(after.finishReason).toBe('order_placed');
  });

  it('requires the distinct second acknowledgement when requires_ack is set', () => {
    const state = reduceAll([
      confirmEvent({ over_2000: true, requires_ack: true, total_inr: 3430, subtotal_inr: 3430 }),
    ]);
    expect(state.confirm?.acknowledged).toBe(false);
    const acknowledged = chatReducer(state, { type: 'acknowledge-confirm' });
    expect(acknowledged.confirm?.acknowledged).toBe(true);
  });

  it('keeps the session id across a resumed run and clears parked cards on run.start', () => {
    const parked = reduceAll([runStart(), confirmEvent(), runEnd('awaiting_confirmation')]);
    const resumed = chatReducer(parked, {
      type: 'stream-event',
      event: {
        event: 'run.start',
        data: { run_id: 'r2', turn_id: 't2', session_id: 's1', resumed: true, ts: '2026-12-22T10:01:00Z' },
      },
    });
    expect(resumed.sessionId).toBe('s1');
    expect(resumed.confirm).toBeNull();
    expect(resumed.streaming).toBe(true);
  });

  it('records a stream error event without killing the session', () => {
    const state = reduceAll([
      { event: 'error', data: { code: 'llm_error', message: 'The model call failed.', retryable: true } },
    ]);
    expect(state.streamError).toMatchObject({ code: 'llm_error', retryable: true });
  });

  it('appends the user message and marks the stream active on stream-start', () => {
    const withMessage = chatReducer(initialChatState, {
      type: 'user-message',
      id: 'u1',
      content: 'something spicy under 300',
    });
    const streaming = chatReducer(withMessage, { type: 'stream-start' });
    expect(streaming.messages[0]).toMatchObject({ role: 'user', content: 'something spicy under 300' });
    expect(streaming.streaming).toBe(true);
  });
});

describe('chatReducer stream-closed', () => {
  it('clears streaming and flags an early close when the stream ends without run.end', () => {
    const midStream = reduceAll([
      runStart(),
      { event: 'message.delta', data: { message_id: 'm1', seq: 1, delta: 'Partial' } },
    ]);
    expect(midStream.streaming).toBe(true);
    const closed = chatReducer(midStream, { type: 'stream-closed' });
    expect(closed.streaming).toBe(false);
    expect(closed.finishReason).toBe('error');
    expect(closed.streamError).toMatchObject({
      code: 'stream_closed_early',
      message: 'The reply stopped early. Retry your message.',
    });
  });

  it('leaves the finish reason untouched when run.end already landed', () => {
    const finished = reduceAll([runStart(), runEnd('answered')]);
    const closed = chatReducer(finished, { type: 'stream-closed' });
    expect(closed.finishReason).toBe('answered');
    expect(closed.streamError).toBeNull();
    expect(closed.streaming).toBe(false);
  });

  it('does not overwrite a stream-failed error with the early-close note', () => {
    const failed = chatReducer(initialChatState, { type: 'stream-failed', message: 'Could not reach Genie.' });
    const closed = chatReducer(failed, { type: 'stream-closed' });
    expect(closed.streamError?.message).toBe('Could not reach Genie.');
    expect(closed.finishReason).toBe('error');
  });
});

describe('chatReducer order.status (live tracking)', () => {
  const statusFrame = (overrides: Record<string, unknown> = {}): ChatStreamEvent => ({
    event: 'order.status',
    data: {
      order_id: 'o1',
      status: 'ACCEPTED',
      at: '2026-12-22T10:02:00Z',
      eta_minutes_remaining: 28,
      is_terminal: false,
      ...overrides,
    },
  });

  it('stores the live status and replaces it on each new frame', () => {
    const first = reduceAll([statusFrame()]);
    expect(first.orderStatus).toMatchObject({
      order_id: 'o1',
      status: 'ACCEPTED',
      eta_minutes_remaining: 28,
      is_terminal: false,
    });
    const second = chatReducer(first, {
      type: 'stream-event',
      event: statusFrame({ status: 'OUT_FOR_DELIVERY', eta_minutes_remaining: 12 }),
    });
    expect(second.orderStatus).toMatchObject({ status: 'OUT_FOR_DELIVERY', eta_minutes_remaining: 12 });
  });

  it('keeps the live status across run.start and run.end so catch-up and post-run frames still render', () => {
    // Catch-up frames arrive between run.start and the first delta; live change
    // frames arrive after run.end while the watch window is open.
    const afterCatchUp = reduceAll([runStart(), statusFrame({ status: 'PREPARING' })]);
    expect(afterCatchUp.orderStatus?.status).toBe('PREPARING');
    const afterRunEnd = chatReducer(afterCatchUp, { type: 'stream-event', event: runEnd('answered') });
    expect(afterRunEnd.orderStatus?.status).toBe('PREPARING');
    const nextRun = chatReducer(afterRunEnd, { type: 'stream-event', event: runStart('s1', 'r2') });
    expect(nextRun.orderStatus?.status).toBe('PREPARING');
  });

  it('records terminal frames with is_terminal so the card can drop the ETA', () => {
    const state = reduceAll([statusFrame({ status: 'DELIVERED', is_terminal: true, eta_minutes_remaining: 0 })]);
    expect(state.orderStatus).toMatchObject({ status: 'DELIVERED', is_terminal: true });
  });

  const orderPlaced = (orderId: string): ChatStreamEvent => ({
    event: 'order.placed',
    data: {
      order_id: orderId,
      status: 'PLACED',
      total_inr: 686,
      currency: 'INR',
      eta_minutes: 30,
      estimated_delivery_at: '2026-12-22T10:35:00Z',
      restaurant_name: 'Meghana Foods',
      tracking_url: null,
    },
  });

  it('ignores frames for a different order once a placed order exists', () => {
    const tracking = reduceAll([orderPlaced('o1'), statusFrame({ status: 'ACCEPTED' })]);
    expect(tracking.orderStatus).toMatchObject({ order_id: 'o1', status: 'ACCEPTED' });
    const foreign = chatReducer(tracking, {
      type: 'stream-event',
      event: statusFrame({ order_id: 'o999', status: 'DELIVERED', is_terminal: true }),
    });
    // The foreign frame must not overwrite the tracked order's status.
    expect(foreign.orderStatus).toMatchObject({ order_id: 'o1', status: 'ACCEPTED' });
  });

  it('ignores a foreign frame even when no frame for the placed order has arrived yet', () => {
    const placed = reduceAll([orderPlaced('o1')]);
    const foreign = chatReducer(placed, {
      type: 'stream-event',
      event: statusFrame({ order_id: 'o999' }),
    });
    expect(foreign.orderStatus).toBeNull();
  });

  it('clears the tracking slot when a new order is placed', () => {
    const tracking = reduceAll([orderPlaced('o1'), statusFrame({ status: 'OUT_FOR_DELIVERY' })]);
    expect(tracking.orderStatus).not.toBeNull();
    const replugged = chatReducer(tracking, { type: 'stream-event', event: orderPlaced('o2') });
    expect(replugged.placedOrder?.order_id).toBe('o2');
    expect(replugged.orderStatus).toBeNull();
    // Frames for the old order are now foreign and ignored; the new order's own
    // frames are stored.
    const oldFrame = chatReducer(replugged, {
      type: 'stream-event',
      event: statusFrame({ order_id: 'o1', status: 'DELIVERED', is_terminal: true }),
    });
    expect(oldFrame.orderStatus).toBeNull();
    const newFrame = chatReducer(oldFrame, {
      type: 'stream-event',
      event: statusFrame({ order_id: 'o2', status: 'ACCEPTED' }),
    });
    expect(newFrame.orderStatus).toMatchObject({ order_id: 'o2', status: 'ACCEPTED' });
  });
});

describe('chatReducer suggestion chips', () => {
  function messageEnd(messageId: string, content: string): ChatStreamEvent {
    return {
      event: 'message.end',
      data: { message_id: messageId, content, finish_reason: 'stop' },
    };
  }

  function messageDelta(messageId: string, seq: number, delta: string): ChatStreamEvent {
    return { event: 'message.delta', data: { message_id: messageId, seq, delta } };
  }

  it('derives suggestions from the final message.end text only', () => {
    const streaming = reduceAll([
      runStart(),
      messageDelta('m1', 1, 'Pick one: poha, '),
      messageDelta('m1', 2, 'idli or upma?'),
    ]);
    // Streaming deltas never set suggestions, so partial text cannot flicker
    // chips into view while the reply is still being written.
    expect(streaming.suggestions).toEqual([]);
    const ended = chatReducer(streaming, {
      type: 'stream-event',
      event: messageEnd('m1', 'Pick one: poha, idli or upma?'),
    });
    expect(ended.suggestions).toEqual(['poha', 'idli', 'upma']);
  });

  it('clears suggestions when the next final text is not a choice question', () => {
    const state = reduceAll([runStart(), messageEnd('m1', 'Kya loge, poha ya idli?')]);
    expect(state.suggestions).toEqual(['poha', 'idli']);
    const next = chatReducer(state, {
      type: 'stream-event',
      event: messageEnd('m2', 'Your order is on the way.'),
    });
    expect(next.suggestions).toEqual([]);
  });

  it('clears suggestions on any user send', () => {
    const state = reduceAll([runStart(), messageEnd('m1', 'Kya loge, poha ya idli?')]);
    expect(state.suggestions).toEqual(['poha', 'idli']);
    const sent = chatReducer(state, { type: 'user-message', id: 'u1', content: 'poha' });
    expect(sent.suggestions).toEqual([]);
  });

  it('starts empty and resets to empty', () => {
    expect(initialChatState.suggestions).toEqual([]);
    const state = reduceAll([runStart(), messageEnd('m1', 'poha or idli?')]);
    expect(state.suggestions).toEqual(['poha', 'idli']);
    expect(chatReducer(state, { type: 'reset' }).suggestions).toEqual([]);
  });
});

describe('chatReducer dish suggestion cards', () => {
  function card(id: string) {
    return {
      dish_id: id,
      name: `Dish ${id}`,
      restaurant_name: 'Test Kitchen',
      price_inr: 200,
      veg_type: 'veg',
      spice_level: 2,
    };
  }

  function endWithDishes(messageId: string, dishes: unknown): ChatStreamEvent {
    return {
      event: 'message.end',
      data: { message_id: messageId, content: 'Try these.', finish_reason: 'stop', dishes },
    } as ChatStreamEvent;
  }

  it('attaches the cards to the answer, capped at six', () => {
    const dishes = Array.from({ length: 8 }, (_, index) => card(`D${index}`));
    const state = reduceAll([runStart(), endWithDishes('m1', dishes)]);
    expect(state.messages).toHaveLength(1);
    expect(state.messages[0].dishes).toHaveLength(6);
    expect(state.messages[0].dishes?.[0]).toMatchObject({ dish_id: 'D0', price_inr: 200 });
  });

  it('attaches cards to the message the deltas opened', () => {
    const state = reduceAll([
      runStart(),
      { event: 'message.delta', data: { message_id: 'm1', seq: 1, delta: 'Try ' } },
      endWithDishes('m1', [card('D1')]),
    ]);
    expect(state.messages).toHaveLength(1);
    expect(state.messages[0].pending).toBe(false);
    expect(state.messages[0].dishes).toHaveLength(1);
  });

  it('leaves dishes undefined when the answer carries none', () => {
    const state = reduceAll([
      runStart(),
      {
        event: 'message.end',
        data: { message_id: 'm1', content: 'Hello.', finish_reason: 'stop' },
      },
    ]);
    expect(state.messages[0].dishes).toBeUndefined();
    const empty = reduceAll([runStart(), endWithDishes('m1', [])]);
    expect(empty.messages[0].dishes).toBeUndefined();
  });

  it('drops malformed cards and ignores a non-array field', () => {
    const malformed = [null, 'junk', { name: 'No id' }, { dish_id: 'D2' }, card('D3')];
    const state = reduceAll([runStart(), endWithDishes('m1', malformed)]);
    expect(state.messages[0].dishes).toHaveLength(1);
    expect(state.messages[0].dishes?.[0].dish_id).toBe('D3');
    const nonArray = reduceAll([runStart(), endWithDishes('m1', 'nope')]);
    expect(nonArray.messages[0].dishes).toBeUndefined();
  });
});

