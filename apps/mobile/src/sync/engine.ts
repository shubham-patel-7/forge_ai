import type { Schemas } from '@forge/api-client';

import { ApiError, NetworkError } from '@/api/client';
import type { CompleteBody, NewEntry, Op, StartBody } from '@/workout/model';

/**
 * Sends the queue to the server, in order, and never loses or doubles a change (ADR 0003).
 * The queue is only trimmed after the server has answered, so a kill mid-send replays the
 * same client_op_ids and the server answers `duplicate`. Storage and network are injected.
 */

export interface Stored {
  seq: number;
  entry: NewEntry;
}

export interface Rejection {
  at: string;
  what: string;
  reason: string;
}

export interface Outbox {
  pending(): Promise<Stored[]>;
  append(entries: NewEntry[]): Promise<void>;
  drop(seqs: number[]): Promise<void>;
  addRejections(items: Rejection[]): Promise<void>;
}

export interface Remote {
  start(body: StartBody): Promise<void>;
  sendOps(ops: Op[]): Promise<Schemas['OpResult'][]>;
  complete(sessionId: string, body: CompleteBody): Promise<void>;
  logFood(body: Schemas['FoodLogInput']): Promise<void>;
}

export type FlushResult =
  | { state: 'idle' }
  /** Nothing more can be sent right now; try again after `delayMs`. */
  | { state: 'retry'; delayMs: number };

export const BATCH_SIZE = 200;
const BASE_MS = 2_000;
const CAP_MS = 5 * 60_000;

/** Exponential backoff with jitter, so a thousand phones do not retry in step. */
export function backoffMs(failures: number, random: () => number = Math.random): number {
  const ceiling = Math.min(CAP_MS, BASE_MS * 2 ** Math.max(0, failures - 1));
  return Math.round(ceiling * (0.5 + random() / 2));
}

/** Network trouble, an overloaded server or an expired sign-in: try again later, change nothing. */
function isTransient(error: unknown): boolean {
  if (error instanceof NetworkError) return true;
  if (error instanceof ApiError) return error.status >= 500 || [401, 408, 425, 429].includes(error.status);
  return false;
}

const describe = (op: Op) => op.op.replace('_', ' ');

export class SyncEngine {
  private failures = 0;
  private running: Promise<FlushResult> | null = null;

  constructor(
    private readonly outbox: Outbox,
    private readonly remote: Remote,
    private readonly now: () => Date = () => new Date(),
    private readonly random: () => number = Math.random,
  ) {}

  /** Safe to call from anywhere, any number of times: overlapping calls share one run. */
  flush(): Promise<FlushResult> {
    this.running ??= this.run().finally(() => {
      this.running = null;
    });
    return this.running;
  }

  private async run(): Promise<FlushResult> {
    for (;;) {
      const queue = await this.outbox.pending();
      const head = queue[0];
      if (!head) {
        this.failures = 0;
        return { state: 'idle' };
      }
      try {
        await this.sendNext(queue);
        this.failures = 0;
      } catch (error) {
        if (!isTransient(error)) throw error;
        this.failures += 1;
        return { state: 'retry', delayMs: backoffMs(this.failures, this.random) };
      }
    }
  }

  private async sendNext(queue: Stored[]): Promise<void> {
    const head = queue[0] as Stored;
    const entry = head.entry;
    if (entry.kind === 'start') return this.single(head, 'start workout', () => this.remote.start(entry.body));
    if (entry.kind === 'food') return this.single(head, `log ${entry.body.meal_slot}`, () => this.remote.logFood(entry.body));
    if (entry.kind === 'complete') {
      return this.single(head, 'finish workout', () => this.remote.complete(entry.sessionId, entry.body));
    }
    // Neighbouring set changes travel together, still in the order they were made.
    const taken: Stored[] = [];
    const ops: Op[] = [];
    for (const item of queue) {
      if (item.entry.kind !== 'ops') break;
      if (ops.length + item.entry.ops.length > BATCH_SIZE && ops.length > 0) break;
      taken.push(item);
      ops.push(...item.entry.ops);
    }
    try {
      const results = await this.remote.sendOps(ops);
      const byId = new Map(results.map((r) => [r.client_op_id, r]));
      const refused: Rejection[] = [];
      for (const op of ops) {
        const result = byId.get(op.client_op_id);
        if (result?.result === 'rejected') {
          refused.push({ at: this.now().toISOString(), what: describe(op), reason: result.reason ?? 'Not accepted.' });
        }
      }
      if (refused.length) await this.outbox.addRejections(refused);
      await this.outbox.drop(taken.map((t) => t.seq));
    } catch (error) {
      if (isTransient(error)) throw error;
      // A refusal of the whole request never changes on retry; keep the queue moving.
      await this.outbox.addRejections([
        { at: this.now().toISOString(), what: `${ops.length} change(s)`, reason: reasonOf(error) },
      ]);
      await this.outbox.drop(taken.map((t) => t.seq));
    }
  }

  private async single(item: Stored, what: string, send: () => Promise<void>): Promise<void> {
    try {
      await send();
    } catch (error) {
      if (isTransient(error)) throw error;
      await this.outbox.addRejections([{ at: this.now().toISOString(), what, reason: reasonOf(error) }]);
    }
    await this.outbox.drop([item.seq]);
  }
}

function reasonOf(error: unknown): string {
  return error instanceof ApiError ? error.message : 'Not accepted.';
}
