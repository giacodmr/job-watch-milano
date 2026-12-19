import type { Channel, Command, Transport } from '../../shared/dashboard-v2';
import { client } from './decision-client';
import { memoryDatabase, openDatabase } from './demo-db';
import {
  amend,
  dateOf,
  personal,
  localChange,
  seed,
  selection,
  transport,
  validate,
  type Snapshot,
  type Store,
} from './demo-service';
import { fresh, load, type Demo } from './storage';
import type { Command as UiCommand } from './registry';
import type { Job } from './types';

export type View = Snapshot & { editions: Record<number, Job[]> };
export type Undo = { before: Job; operation: string; generation: string };
type Result = 'confirmed' | 'superseded' | 'rejected' | 'unknown';

export function session(
  db: Store,
  channel: Channel = 'dashboard',
  decorate: (t: Transport) => Transport = (t) => t,
) {
  const api = (s: Snapshot) => client(decorate(transport(db, s.generation, channel)), channel);

  async function read(): Promise<View> {
    // Resolve the Daily through the same contract as the command client.
    // Use a single committed snapshot for all three dates and the CRM.
    const s = await db.read();
    const snapshot: Store = {
      read: async () => s,
      close() {},
      update() {
        throw new Error('Sola lettura');
      },
    };
    const reader = client(transport(snapshot, s.generation, channel), channel);
    const editions: Record<number, Job[]> = {};
    for (const n of [19, 18, 17]) {
      const daily = await reader.daily('2026-12-' + n);
      editions[n] = daily.items.map((row) => {
        const job = s.data.registry.jobs.find((j) => j.id === row.id && j.revision === row.revision);
        if (!job) throw new Error('Edizione non coerente');
        return { ...job, title: row.title, co: row.company, fit: row.assessment?.fit ?? null };
      });
    }
    return { ...s, editions };
  }
  async function acknowledge(s: Snapshot, cmd: Command) {
    await db.update((current) => {
      if (current.generation !== s.generation) throw new Error('Sessione superata');
      const pending = current.pending.filter((c) => c.operation !== cmd.operation);
      return {
        next: pending.length === current.pending.length ? current : { ...current, pending },
        result: undefined,
      };
    });
  }
  async function recover() {
    const s = await db.read();
    const results: Result[] = [];
    for (const cmd of s.pending) {
      if (!s.receipts.some((r) => r.operation === cmd.operation && r.channel === channel)) continue;
      const result = await api(s).recover(cmd);
      if (result.kind === 'confirmed' || result.kind === 'superseded') await acknowledge(s, cmd);
      results.push(result.kind);
    }
    return results;
  }
  async function execute(s: Snapshot, cmd: UiCommand, confirmed = false): Promise<Result> {
    if (cmd.channel !== channel) return 'rejected';
    if (cmd.kind === 'decide' && cmd.status === 'sent' && !confirmed) return 'rejected';
    const job = s.data.registry.jobs.find((j) => j.id === cmd.id);
    if (cmd.kind !== 'add' && (!job || job.version !== cmd.version || job.revision !== cmd.revision))
      return 'rejected';
    if (
      cmd.kind === 'decide' &&
      (cmd.status === 'saved' || cmd.status === 'sent') &&
      job &&
      selection(s.data, dateOf(job)).some((j) => j.id === job.id)
    ) {
      const c = api(s);
      const daily = await c.daily(dateOf(job));
      const index = daily.items.findIndex((r) => r.id === job.id && r.revision === job.revision);
      const expected = personal(job).version;
      if (index < 0 || daily.items[index]?.version !== expected) return 'rejected';
      const command = c.prepare(
        daily,
        index + 1,
        cmd.operation,
        cmd.status === 'saved' ? 'save' : 'record_application',
        confirmed,
      );
      let result = await c.submit(command);
      if (result.kind === 'unknown') result = await c.recover(command);
      if (result.kind === 'confirmed' || result.kind === 'superseded') await acknowledge(s, command);
      return result.kind;
    }
    await localChange(db, s, cmd);
    return 'confirmed';
  }
  function undo(s: Snapshot, token: Undo) {
    return amend(db, s, (current) => {
      const { before, operation, generation } = token;
      const registry = current.data.registry;
      const job = registry.jobs.find((j) => j.id === before.id);
      if (
        current.generation !== generation ||
        !job ||
        job.version !== before.version + 1 ||
        !registry.receipts.some(
          (r) =>
            r.operation === operation && r.id === job.id && r.kind === 'decide' && r.version === job.version,
        )
      )
        throw new Error('Scelta superata');
      // Demo-only compensation. Do not remove receipts, rewind a version or restore unrelated records.
      const restored = {
        ...before,
        version: job.version + 1,
        history: [...job.history, '19 dic · Modifica annullata'],
      };
      return {
        ...current.data,
        registry: { ...registry, jobs: registry.jobs.map((j) => (j.id === job.id ? restored : j)) },
      };
    });
  }
  return {
    read,
    recover,
    execute,
    undo,
    close: () => db.close(),
    preferences: (s: Snapshot, patch: Partial<Pick<Demo, 'order' | 'compact' | 'read'>>) =>
      amend(db, s, (current) => ({ ...current.data, ...patch })),
    reset: (view: Snapshot) =>
      db.update((s) => {
        if (s.generation !== view.generation || s.serial !== view.serial) throw new Error('Vista superata');
        return { next: seed(), result: undefined };
      }),
  };
}

export async function connect() {
  let db: Store;
  let local = true;
  try {
    db = await openDatabase(() => {
      const previous = load();
      if (!previous.local) throw new Error('Archivio precedente non leggibile');
      return seed(previous.data);
    }, validate);
  } catch {
    db = memoryDatabase(() => seed(fresh()), validate);
    local = false;
  }
  const backend = session(db);
  try {
    const recovery = await backend.recover();
    return { backend, local, recovery, initial: await backend.read() };
  } catch (e) {
    backend.close();
    throw e;
  }
}
export type Connection = Awaited<ReturnType<typeof connect>>;
