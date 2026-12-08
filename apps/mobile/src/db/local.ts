import * as SQLite from 'expo-sqlite';

import type { Outbox, Rejection, Stored } from '@/sync/engine';
import type { LocalSession, NewEntry } from '@/workout/model';

/**
 * The phone's own copy of the workout and the queue of changes not yet sent. A session and the
 * queue entries it produced are written in one transaction, so a kill can never leave one
 * without the other. Everything is scoped to the signed-in user.
 */

const SCHEMA = `
CREATE TABLE IF NOT EXISTS sessions (
  id TEXT NOT NULL, user_id TEXT NOT NULL, json TEXT NOT NULL, updated_at INTEGER NOT NULL,
  PRIMARY KEY (user_id, id)
);
CREATE TABLE IF NOT EXISTS outbox (
  seq INTEGER PRIMARY KEY AUTOINCREMENT, user_id TEXT NOT NULL, entry TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS rejections (
  id INTEGER PRIMARY KEY AUTOINCREMENT, user_id TEXT NOT NULL, at TEXT NOT NULL, what TEXT NOT NULL, reason TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS kv (
  user_id TEXT NOT NULL, key TEXT NOT NULL, value TEXT NOT NULL, PRIMARY KEY (user_id, key)
);`;

const KEEP_SESSIONS = 20;

export class LocalStore implements Outbox {
  private constructor(
    private readonly db: SQLite.SQLiteDatabase,
    readonly userId: string,
  ) {}

  static async open(userId: string): Promise<LocalStore> {
    const db = await SQLite.openDatabaseAsync('forge-local.db');
    await db.execAsync('PRAGMA journal_mode = WAL;');
    await db.execAsync(SCHEMA);
    return new LocalStore(db, userId);
  }

  /** Saves the session and queues its changes together, or neither. */
  async commit(session: LocalSession, entries: NewEntry[]): Promise<void> {
    await this.db.withTransactionAsync(async () => {
      await this.putSession(session);
      await this.append(entries);
    });
  }

  async putSession(session: LocalSession): Promise<void> {
    await this.db.runAsync(
      'INSERT OR REPLACE INTO sessions (id, user_id, json, updated_at) VALUES (?, ?, ?, ?)',
      session.id,
      this.userId,
      JSON.stringify(session),
      Date.now(),
    );
    await this.db.runAsync(
      `DELETE FROM sessions WHERE user_id = ? AND id NOT IN
         (SELECT id FROM sessions WHERE user_id = ? ORDER BY updated_at DESC LIMIT ?)`,
      this.userId,
      this.userId,
      KEEP_SESSIONS,
    );
  }

  async session(id: string): Promise<LocalSession | null> {
    const row = await this.db.getFirstAsync<{ json: string }>(
      'SELECT json FROM sessions WHERE user_id = ? AND id = ?',
      this.userId,
      id,
    );
    return row ? (JSON.parse(row.json) as LocalSession) : null;
  }

  /** The workout in progress, or the one just finished while its summary is still showing. */
  async latest(): Promise<LocalSession | null> {
    const row = await this.db.getFirstAsync<{ json: string }>(
      'SELECT json FROM sessions WHERE user_id = ? ORDER BY updated_at DESC LIMIT 1',
      this.userId,
    );
    return row ? (JSON.parse(row.json) as LocalSession) : null;
  }

  // --- Outbox ---

  async pending(): Promise<Stored[]> {
    const rows = await this.db.getAllAsync<{ seq: number; entry: string }>(
      'SELECT seq, entry FROM outbox WHERE user_id = ? ORDER BY seq',
      this.userId,
    );
    return rows.map((r) => ({ seq: r.seq, entry: JSON.parse(r.entry) as NewEntry }));
  }

  async append(entries: NewEntry[]): Promise<void> {
    for (const entry of entries) {
      await this.db.runAsync('INSERT INTO outbox (user_id, entry) VALUES (?, ?)', this.userId, JSON.stringify(entry));
    }
  }

  async drop(seqs: number[]): Promise<void> {
    await this.db.withTransactionAsync(async () => {
      for (const seq of seqs) await this.db.runAsync('DELETE FROM outbox WHERE seq = ? AND user_id = ?', seq, this.userId);
    });
  }

  async pendingCount(): Promise<number> {
    const row = await this.db.getFirstAsync<{ n: number }>('SELECT COUNT(*) AS n FROM outbox WHERE user_id = ?', this.userId);
    return row?.n ?? 0;
  }

  // --- Refusals the person should hear about ---

  async addRejections(items: Rejection[]): Promise<void> {
    for (const r of items) {
      await this.db.runAsync(
        'INSERT INTO rejections (user_id, at, what, reason) VALUES (?, ?, ?, ?)',
        this.userId,
        r.at,
        r.what,
        r.reason,
      );
    }
  }

  rejections(): Promise<Rejection[]> {
    return this.db.getAllAsync<Rejection>(
      'SELECT at, what, reason FROM rejections WHERE user_id = ? ORDER BY id',
      this.userId,
    );
  }

  async dismissRejections(): Promise<void> {
    await this.db.runAsync('DELETE FROM rejections WHERE user_id = ?', this.userId);
  }

  // --- Small cached copies (today's plan, last performance) ---

  async getJson<T>(key: string): Promise<T | null> {
    const row = await this.db.getFirstAsync<{ value: string }>(
      'SELECT value FROM kv WHERE user_id = ? AND key = ?',
      this.userId,
      key,
    );
    return row ? (JSON.parse(row.value) as T) : null;
  }

  async setJson(key: string, value: unknown): Promise<void> {
    await this.db.runAsync(
      'INSERT OR REPLACE INTO kv (user_id, key, value) VALUES (?, ?, ?)',
      this.userId,
      key,
      JSON.stringify(value),
    );
  }
}
