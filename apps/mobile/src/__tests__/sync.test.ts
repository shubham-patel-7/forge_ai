import type { Schemas } from '@forge/api-client';

import { ApiError, NetworkError } from '@/api/client';
import { BATCH_SIZE, SyncEngine, backoffMs, type Outbox, type Rejection, type Remote, type Stored } from '@/sync/engine';
import type { CompleteBody, NewEntry, Op, StartBody } from '@/workout/model';

class MemoryOutbox implements Outbox {
  rows: Stored[] = [];
  rejections: Rejection[] = [];
  private seq = 0;
  async pending() {
    return [...this.rows];
  }
  async append(entries: NewEntry[]) {
    for (const entry of entries) this.rows.push({ seq: (this.seq += 1), entry });
  }
  async drop(seqs: number[]) {
    this.rows = this.rows.filter((r) => !seqs.includes(r.seq));
  }
  async addRejections(items: Rejection[]) {
    this.rejections.push(...items);
  }
}

/** A server that remembers each operation id and can lose requests or answers. */
class FakeServer implements Remote {
  seen = new Map<string, 'applied' | 'rejected'>();
  applied: string[] = [];
  started: string[] = [];
  completed: string[] = [];
  foods: string[] = [];
  calls = 0;
  /** Which calls fail, by call number: 'drop' loses the request, 'lose-answer' applies it then fails. */
  plan: Record<number, 'drop' | 'lose-answer' | 'busy'> = {};
  refuse = new Set<string>();

  private gate(kind: 'drop' | 'lose-answer' | 'busy' | undefined) {
    if (kind === 'drop') throw new NetworkError();
    if (kind === 'busy') throw new ApiError(503, 'unavailable', 'busy');
  }
  async start(body: StartBody) {
    this.gate(this.plan[(this.calls += 1)]);
    if (!this.started.includes(body.id)) this.started.push(body.id);
  }
  async sendOps(ops: Op[]) {
    const mode = this.plan[(this.calls += 1)];
    this.gate(mode);
    const results: Schemas['OpResult'][] = ops.map((op) => {
      if (this.seen.has(op.client_op_id)) return { client_op_id: op.client_op_id, result: 'duplicate' };
      if (this.refuse.has(op.client_op_id)) {
        this.seen.set(op.client_op_id, 'rejected');
        return { client_op_id: op.client_op_id, result: 'rejected', reason: 'Not allowed.' };
      }
      this.seen.set(op.client_op_id, 'applied');
      this.applied.push(op.client_op_id);
      return { client_op_id: op.client_op_id, result: 'applied' };
    });
    if (mode === 'lose-answer') throw new NetworkError();
    return results;
  }
  async complete(sessionId: string, _body: CompleteBody) {
    this.gate(this.plan[(this.calls += 1)]);
    if (!this.completed.includes(sessionId)) this.completed.push(sessionId);
  }
  async logFood(body: Schemas['FoodLogInput']) {
    const mode = this.plan[(this.calls += 1)];
    this.gate(mode);
    if (!this.foods.includes(body.client_op_id)) this.foods.push(body.client_op_id);
    if (mode === 'lose-answer') throw new NetworkError();
  }
}

const op = (n: number): Op =>
  ({ op: 'flag_exercise', client_op_id: `op-${n}`, client_updated_at: 't', exercise_session_id: 'e', skipped: true }) as unknown as Op;
const ops = (from: number, to: number): NewEntry => ({
  kind: 'ops',
  ops: Array.from({ length: to - from + 1 }, (_, i) => op(from + i)),
});
const start: NewEntry = { kind: 'start', body: { id: 's1' } as StartBody };
const done: NewEntry = { kind: 'complete', sessionId: 's1', body: {} as CompleteBody };
const setup = () => {
  const outbox = new MemoryOutbox();
  const server = new FakeServer();
  const engine = new SyncEngine(outbox, server, () => new Date('2026-12-06T10:00:00Z'), () => 0.5);
  return { outbox, server, engine };
};

describe('sending the queue', () => {
  it('sends start, changes and finish in the order they were made', async () => {
    const { outbox, server, engine } = setup();
    await outbox.append([start, ops(1, 3), ops(4, 5), done]);
    expect(await engine.flush()).toEqual({ state: 'idle' });
    expect(server.started).toEqual(['s1']);
    expect(server.applied).toEqual(['op-1', 'op-2', 'op-3', 'op-4', 'op-5']);
    expect(server.completed).toEqual(['s1']);
    expect(outbox.rows).toEqual([]);
  });

  it('groups neighbouring changes into batches of at most 200', async () => {
    const { outbox, server, engine } = setup();
    const spy = jest.spyOn(server, 'sendOps');
    await outbox.append([ops(1, 150), ops(151, 300), ops(301, 450)]);
    await engine.flush();
    expect(spy.mock.calls.map(([batch]) => batch.length)).toEqual([150, 150, 150]);
    expect(Math.max(...spy.mock.calls.map(([b]) => b.length))).toBeLessThanOrEqual(BATCH_SIZE);
    expect(server.applied).toHaveLength(450);
  });

  it('keeps the whole queue when the network is down, then sends it later', async () => {
    const { outbox, server, engine } = setup();
    await outbox.append([start, ops(1, 3), done]);
    server.plan = { 1: 'drop' };
    const first = await engine.flush();
    expect(first.state).toBe('retry');
    expect(outbox.rows).toHaveLength(3);
    expect(await engine.flush()).toEqual({ state: 'idle' });
    expect(server.applied).toEqual(['op-1', 'op-2', 'op-3']);
    expect(server.completed).toEqual(['s1']);
  });

  it('a lost answer means a resend, and the server counts each change once', async () => {
    const { outbox, server, engine } = setup();
    await outbox.append([ops(1, 3)]);
    server.plan = { 1: 'lose-answer' };
    expect((await engine.flush()).state).toBe('retry');
    expect(server.applied).toHaveLength(3);
    expect(outbox.rows).toHaveLength(1);
    expect(await engine.flush()).toEqual({ state: 'idle' });
    expect(server.applied).toEqual(['op-1', 'op-2', 'op-3']);
  });

  it('survives a restart: a new engine over the same queue finishes the job', async () => {
    const { outbox, server } = setup();
    await outbox.append([start, ops(1, 2), done]);
    server.plan = { 2: 'lose-answer' };
    await new SyncEngine(outbox, server).flush();
    await new SyncEngine(outbox, server).flush(); // the app was killed and reopened
    expect(server.applied).toEqual(['op-1', 'op-2']);
    expect(server.completed).toEqual(['s1']);
    expect(outbox.rows).toEqual([]);
  });

  it('overlapping flushes share one run', async () => {
    const { outbox, server, engine } = setup();
    await outbox.append([ops(1, 2)]);
    const spy = jest.spyOn(server, 'sendOps');
    await Promise.all([engine.flush(), engine.flush(), engine.flush()]);
    expect(spy).toHaveBeenCalledTimes(1);
  });
});

describe('food logs', () => {
  const food = (n: number): NewEntry => ({ kind: 'food', body: { client_op_id: `food-${n}` } as Schemas['FoodLogInput'] });

  it('travel in order with workout changes and land once, even when an answer is lost', async () => {
    const { outbox, server, engine } = setup();
    server.plan = { 1: 'drop', 3: 'lose-answer' };
    await outbox.append([food(1), ops(1, 2), food(2)]);
    expect((await engine.flush()).state).toBe('retry');
    expect(outbox.rows).toHaveLength(3);
    await engine.flush();
    expect((await engine.flush()).state).toBe('idle');
    expect(server.foods).toEqual(['food-1', 'food-2']);
    expect(server.applied).toEqual(['op-1', 'op-2']);
    expect(outbox.rows).toEqual([]);
  });
});

describe('refusals', () => {
  it('keeps going past a rejected change and records why', async () => {
    const { outbox, server, engine } = setup();
    server.refuse.add('op-2');
    await outbox.append([ops(1, 3), done]);
    expect(await engine.flush()).toEqual({ state: 'idle' });
    expect(server.applied).toEqual(['op-1', 'op-3']);
    expect(server.completed).toEqual(['s1']);
    expect(outbox.rejections).toEqual([{ at: '2026-12-06T10:00:00.000Z', what: 'flag exercise', reason: 'Not allowed.' }]);
  });

  it('a request the server refuses outright is recorded and dropped, not retried forever', async () => {
    const { outbox, server, engine } = setup();
    jest.spyOn(server, 'sendOps').mockRejectedValueOnce(new ApiError(422, 'validation_error', 'Bad data.'));
    await outbox.append([ops(1, 2), done]);
    expect(await engine.flush()).toEqual({ state: 'idle' });
    expect(outbox.rejections).toEqual([{ at: '2026-12-06T10:00:00.000Z', what: '2 change(s)', reason: 'Bad data.' }]);
    expect(server.completed).toEqual(['s1']);
  });

  it('an expired sign-in or a busy server waits; it is not a refusal', async () => {
    const { outbox, server, engine } = setup();
    jest.spyOn(server, 'start').mockRejectedValueOnce(new ApiError(401, 'unauthorized', 'Sign in again.'));
    await outbox.append([start]);
    expect((await engine.flush()).state).toBe('retry');
    expect(outbox.rejections).toEqual([]);
    expect(outbox.rows).toHaveLength(1);
  });
});

describe('backoff', () => {
  it('doubles up to a cap, with jitter between half and full', () => {
    expect([1, 2, 3, 4].map((n) => backoffMs(n, () => 1))).toEqual([2000, 4000, 8000, 16000]);
    expect(backoffMs(40, () => 1)).toBe(300_000);
    expect(backoffMs(1, () => 0)).toBe(1000);
    expect(backoffMs(0, () => 1)).toBe(2000);
  });

  it('retry delay grows while it keeps failing and resets after success', async () => {
    const { outbox, server, engine } = setup();
    await outbox.append([ops(1, 1)]);
    server.plan = { 1: 'drop', 2: 'drop', 3: 'drop' };
    const delays: number[] = [];
    for (let i = 0; i < 3; i += 1) {
      const r = await engine.flush();
      if (r.state === 'retry') delays.push(r.delayMs);
    }
    expect(delays[1]).toBeGreaterThan(delays[0] as number);
    expect(delays[2]).toBeGreaterThan(delays[1] as number);
    await engine.flush();
    await outbox.append([ops(2, 2)]);
    server.plan = { [server.calls + 1]: 'drop' };
    const again = await engine.flush();
    expect(again).toEqual({ state: 'retry', delayMs: delays[0] });
  });
});
