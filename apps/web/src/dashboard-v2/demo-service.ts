// Isolated synthetic backend. The only browser dependency is the injected database.
import { z } from 'zod';
import {
  contract,
  commandSchema,
  receiptSchema,
  requestSchema,
  responseSchema,
  projectItem,
  type Channel,
  type Receipt,
  type Command,
  type Response,
  type State,
  type Transport,
} from '../../shared/dashboard-v2';
import type { Database } from './demo-db';
import { demoSchema, fresh, type Demo } from './storage';
import { dailyJobs } from './presentation';
import { apply, type Command as LocalCommand } from './registry';
import type { Job } from './types';

const documentSchema = z.strictObject({
  format: z.literal(3),
  generation: z.string().min(1),
  serial: z.number().int().nonnegative(),
  data: demoSchema,
  receipts: z.array(receiptSchema),
  pending: z.array(commandSchema),
});
export type Snapshot = z.infer<typeof documentSchema>;
export type Store = Database<Snapshot>;
export function validate(value: unknown): Snapshot {
  const snapshot = documentSchema.parse(value);
  const { jobs, receipts } = snapshot.data.registry;
  const unique = (list: string[]) => new Set(list).size === list.length;
  if (
    !unique(jobs.map((j) => j.id)) ||
    !unique(receipts.map((r) => r.operation)) ||
    !unique(snapshot.receipts.map((r) => r.operation)) ||
    !unique(snapshot.pending.map((c) => c.operation))
  )
    throw new Error('Dati duplicati nella demo');
  const byJob = new Map(jobs.map((j) => [j.id, j]));
  const events = new Map(receipts.map((r) => [r.operation, r]));
  const accepted = new Map(snapshot.receipts.map((r) => [r.operation, r]));
  for (const r of snapshot.receipts) {
    const job = byJob.get(r.id),
      event = events.get(r.operation);
    if (
      !job ||
      !event ||
      event.kind !== 'decide' ||
      event.id !== r.id ||
      event.channel !== r.channel ||
      event.revision !== r.revision ||
      event.status !== (r.decision === 'saved' ? 'saved' : 'sent') ||
      event.version > job.version ||
      personal({ ...job, version: event.version }).version !== r.version ||
      dateOf(job) !== r.day
    )
      throw new Error('Ricevuta incoerente');
  }
  for (const cmd of snapshot.pending) {
    const r = accepted.get(cmd.operation);
    if (
      !r ||
      r.id !== cmd.id ||
      r.revision !== cmd.revision ||
      r.action !== cmd.action ||
      r.day !== cmd.day ||
      r.version !== cmd.version + 1
    )
      throw new Error('Comando senza ricevuta coerente');
  }
  return snapshot;
}
export function seed(data: Demo = fresh()): Snapshot {
  return validate({ format: 3, generation: crypto.randomUUID(), serial: 0, data, receipts: [], pending: [] });
}
export function dateOf(j: Job) {
  return '2026-12-' + String(j.day).padStart(2, '0');
}
export function personal(j: Job): State {
  const decision =
    j.status === 'saved'
      ? 'saved'
      : j.status === 'sent'
        ? 'applied'
        : j.status === 'end'
          ? 'handled'
          : 'open';
  // Several fixtures already have a decision before the first local edit.
  const baseline = ['saved', 'sent', 'end'].includes(j.start) ? 1 : 0;
  return {
    id: j.id,
    revision: j.revision,
    version: j.version + baseline,
    decision,
    lifecycle: j.status === 'closed' ? 'closed' : j.status === 'changed' ? 'changed' : 'original',
  };
}
export function selection(data: Demo, day: string) {
  return dailyJobs(data.registry.jobs, Number(day.slice(-2))).filter((j) => dateOf(j) === day);
}
function row(j: Job) {
  return projectItem(
    { company: j.co, title: j.title, location: j.city },
    {
      score: j.fit,
      reason: j.why,
      salary: j.pay ? (j.est ? 'Stima ' : '') + j.pay + 'k €' : null,
      seniority: j.yrs ? j.yrs + ' anni' : null,
      screening: j.risk,
      growth: j.growth,
    },
    personal(j),
  );
}
type ErrorCode = Extract<Response, { kind: 'error' }>['code'];
const error = (code: ErrorCode): Response => ({ contract, kind: 'error', code });
function lookup(s: Snapshot, channel: Channel, operation: string): Response {
  const receipt = s.receipts.find((r) => r.operation === operation);
  if (!receipt) return error('not_found');
  if (receipt.channel !== channel) return error('forbidden');
  return { contract, kind: 'receipt', receipt, replayed: true };
}
function write(s: Snapshot, cmd: Command, channel: Channel): { next: Snapshot; result: Response } {
  const { day, operation, id, revision, version, action } = cmd;
  const reject = (code: ErrorCode) => ({ next: s, result: error(code) });
  const prior = lookup(s, channel, operation);
  if (prior.kind === 'receipt') {
    const r = prior.receipt;
    if (
      r.id !== id ||
      r.revision !== revision ||
      r.day !== day ||
      r.version !== version + 1 ||
      r.action !== action
    )
      return reject('operation_conflict');
    return { next: s, result: prior };
  }
  if (
    s.data.registry.receipts.some((r) => r.operation === operation) ||
    prior.kind !== 'error' ||
    prior.code !== 'not_found'
  )
    return reject('operation_conflict');
  const job = selection(s.data, day).find((j) => j.id === id);
  if (!job) return reject('not_found');
  const state = personal(job);
  if (state.lifecycle === 'closed') return reject('closed');
  if (state.lifecycle !== 'original' || revision !== job.revision) return reject('revision_conflict');
  if (version !== state.version) return reject('version_conflict');
  if (action === 'save' ? job.status !== 'open' : !['open', 'saved', 'todo'].includes(job.status))
    return reject('invalid_transition');
  const status = action === 'save' ? 'saved' : 'sent';
  const event = apply(s.data.registry, {
    operation,
    id,
    revision,
    channel,
    version: job.version,
    kind: 'decide',
    status,
  });
  if (event.result !== 'ok') return reject('invalid_transition');
  const receipt: Receipt = {
    operation,
    id,
    revision,
    day,
    version: version + 1,
    channel,
    action,
    decision: action === 'save' ? 'saved' : 'applied',
  };
  return {
    next: {
      ...s,
      serial: s.serial + 1,
      data: { ...s.data, registry: event.registry },
      receipts: [...s.receipts, receipt],
      pending: [...s.pending, cmd],
    },
    result: { contract, kind: 'receipt', receipt, replayed: false },
  };
}

// A reset invalidates all existing clients. The receipt and the unacknowledged
// command are committed with the event. A restart can only read it, never resend.
export function transport(db: Store, generation: string, channel: Channel): Transport {
  return async (input) => {
    const checked = requestSchema.safeParse(input);
    if (!checked.success) return error('invalid');
    const req = checked.data;
    if (req.kind === 'decide') {
      return db.update<Response>((s) =>
        s.generation === generation ? write(s, req, channel) : { next: s, result: error('version_conflict') },
      );
    }
    const s = await db.read();
    if (s.generation !== generation) return error('version_conflict');
    if (req.kind === 'receipt') return lookup(s, channel, req.operation);
    const jobs = selection(s.data, req.day);
    if (!jobs.length) return error('unavailable');
    if (req.kind === 'daily')
      return responseSchema.parse({
        contract,
        kind: 'daily',
        day: req.day,
        partial: req.day === '2026-12-19',
        items: jobs.map(row),
      });
    const job = jobs.find((j) => j.id === req.id);
    return job ? { contract, kind: 'state', day: req.day, state: personal(job) } : error('not_found');
  };
}

export function amend(db: Store, view: Snapshot, update: (s: Snapshot) => Demo) {
  return db.update((s) => {
    if (s.generation !== view.generation || s.serial !== view.serial) throw new Error('Vista superata');
    const next = { ...s, serial: s.serial + 1, data: update(s) };
    return { next, result: next };
  });
}
export function localChange(db: Store, view: Snapshot, cmd: LocalCommand) {
  const job = view.data.registry.jobs.find((j) => j.id === cmd.id);
  if (
    cmd.kind === 'decide' &&
    (cmd.status === 'saved' || cmd.status === 'sent') &&
    job &&
    selection(view.data, dateOf(job)).some((j) => j.id === cmd.id)
  )
    throw new Error('Usa il contratto delle decisioni');
  return amend(db, view, (s) => {
    const changed = apply(s.data.registry, cmd);
    if (changed.result !== 'ok') throw new Error('Modifica non applicata');
    return { ...s.data, registry: changed.registry };
  });
}
