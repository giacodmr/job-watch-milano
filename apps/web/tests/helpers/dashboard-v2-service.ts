// Test double for one synthetic owner. No HTTP, credentials or production migrations.
import type { DatabaseSync } from 'node:sqlite';
import {
  contract,
  projectItem,
  receiptSchema,
  requestSchema,
  responseSchema,
  stateSchema,
  type Channel,
  type Command,
  type Receipt,
  type Request,
  type Response,
  type Row,
  type Transport,
} from '../../shared/dashboard-v2';

type Failure = Extract<Response, { kind: 'error' }>;
function failure(code: Failure['code']): Failure {
  return { contract, kind: 'error', code };
}

function decode(value: unknown): unknown {
  if (typeof value !== 'string') return undefined;
  try {
    return JSON.parse(value);
  } catch {
    return undefined;
  }
}

// A LEFT JOIN distinguishes a frozen empty edition from an unavailable edition.
// Personal state spans all revisions. Equal timestamps never determine precedence.
const snapshot = `
  SELECT d.partial, d.selected, p.frozen,
    (SELECT count(*) FROM jw_selection WHERE day=d.day) AS actual,
    s.id, s.revision, s.info, s.assessment,
    CASE WHEN live.fp IS NULL THEN 'closed'
         WHEN live.revision IS NOT s.revision THEN 'changed'
         ELSE 'original' END AS lifecycle,
    count(e.event) AS version,
    CASE WHEN max(e.action NOT IN ('saved','applied')) THEN 'handled'
         WHEN max(e.action='applied') THEN 'applied'
         WHEN count(e.event)>0 THEN 'saved' ELSE 'open' END AS decision
  FROM jw_day d LEFT JOIN jw_progress p USING(day)
  LEFT JOIN jw_selection s ON s.day=d.day AND (:target IS NULL OR s.id=:target)
  LEFT JOIN jw_item live ON live.id=s.id
  LEFT JOIN jw_decision e ON e.id=s.id
  WHERE d.day=:day AND d.sealed IS NOT NULL
  GROUP BY s.id
  ORDER BY CASE WHEN json_valid(s.assessment) THEN s.assessment->>'$.score' END DESC, s.id`;

function read(db: DatabaseSync, day: string, target: string | null): Response {
  const rows = db.prepare(snapshot).all({ day, target });
  const edition = rows[0];
  if (!edition || edition.frozen !== 1) return failure('unavailable');
  if (edition.selected !== edition.actual || (edition.partial !== 0 && edition.partial !== 1))
    return failure('inconsistent');
  const items: Row[] = [];
  for (const row of rows) {
    if (row.id === null) continue;
    const { id, revision, version, lifecycle, decision } = row;
    const state = stateSchema.safeParse({ id, revision, version, lifecycle, decision });
    if (!state.success) return failure('inconsistent');
    if (target !== null) return { contract, kind: 'state', day, state: state.data };
    const item = projectItem(decode(row.info), decode(row.assessment), state.data);
    if (!item) return failure('inconsistent');
    items.push(item);
  }
  if (target !== null) return failure('not_found');
  if (items.length !== edition.selected) return failure('inconsistent');
  return { contract, kind: 'daily', day, partial: edition.partial === 1, items };
}

function decide(db: DatabaseSync, channel: Channel, command: Command): Response {
  const { operation, day, id, revision, version, action } = command;
  if (db.prepare('SELECT 1 FROM jw_decision WHERE event=?').get(operation))
    return failure('operation_conflict');
  const current = read(db, day, id);
  if (current.kind !== 'state') return current;
  const state = current.state;
  // jw_save alone can accept a stale revision already present in jw_personal.
  if (state.lifecycle === 'closed') return failure('closed');
  if (state.lifecycle !== 'original' || state.revision !== revision) return failure('revision_conflict');
  if (state.version !== version) return failure('version_conflict');
  if (state.decision !== 'open' && !(state.decision === 'saved' && action === 'record_application'))
    return failure('invalid_transition');

  const decision = action === 'save' ? 'saved' : 'applied';
  db.prepare('INSERT INTO jw_save(event,id,revision,action) VALUES (?,?,?,?)').run(
    operation,
    id,
    revision,
    decision,
  );
  // INSTEAD OF triggers do not return a useful changes count.
  const after = read(db, day, id);
  if (after.kind !== 'state' || after.state.version !== version + 1 || after.state.decision !== decision)
    return failure('inconsistent');
  const receipt: Receipt = { operation, day, id, revision, version: version + 1, action, channel, decision };
  const stored = db
    .prepare('INSERT INTO main.dashboard_receipts(operation,channel,day,version) VALUES (?,?,?,?)')
    .run(operation, channel, day, receipt.version);
  if (stored.changes !== 1) return failure('inconsistent');
  return { contract, kind: 'receipt', receipt, replayed: false };
}

function dispatch(db: DatabaseSync, channel: Channel, input: Request): Response {
  if (input.kind === 'daily') return read(db, input.day, null);
  if (input.kind === 'state') return read(db, input.day, input.id);

  // Check replay before current versions, even if the listing has since closed.
  const prior = db
    .prepare(
      `
      SELECT r.operation, r.channel, r.day, r.version, d.id, d.revision, d.action AS decision,
        CASE d.action WHEN 'saved' THEN 'save' WHEN 'applied' THEN 'record_application' END AS action
      FROM main.dashboard_receipts r LEFT JOIN jw_decision d ON d.event=r.operation
      WHERE r.operation=?`,
    )
    .get(input.operation);
  if (!prior) return input.kind === 'receipt' ? failure('not_found') : decide(db, channel, input);
  if (prior.channel !== channel)
    return failure(input.kind === 'receipt' ? 'forbidden' : 'operation_conflict');
  const parsed = receiptSchema.safeParse(prior);
  if (!parsed.success) return failure('inconsistent');
  if (input.kind === 'decide') {
    // The strict v1 schema has already checked explicit confirmation when required.
    const { day, id, revision, version, action } = parsed.data;
    if (
      input.day !== day ||
      input.id !== id ||
      input.revision !== revision ||
      input.version + 1 !== version ||
      input.action !== action
    )
      return failure('operation_conflict');
  }
  return { contract, kind: 'receipt', receipt: parsed.data, replayed: true };
}

export function service(
  db: DatabaseSync,
  channel: Channel,
  access: 'read' | 'write' | 'none' = 'write',
): Transport {
  if (db.location() !== null) throw new Error('Synthetic in-memory database required');
  // Part of the same SQLite image and transaction as the event. Keep only the
  // metadata not already present in jw_decision. No second copy of the payload.
  db.exec(`CREATE TABLE IF NOT EXISTS main.dashboard_receipts(
    operation TEXT PRIMARY KEY NOT NULL REFERENCES jw_decision(event),
    channel TEXT NOT NULL CHECK (channel IN ('chat','dashboard')),
    day TEXT NOT NULL REFERENCES jw_day(day),
    version INTEGER NOT NULL CHECK (version > 0)
  )`);
  return async (input) => {
    if ((channel !== 'chat' && channel !== 'dashboard') || (access !== 'read' && access !== 'write'))
      return failure('forbidden');
    const parsed = requestSchema.safeParse(input);
    if (!parsed.success) return failure('invalid');
    const write = parsed.data.kind === 'decide';
    if (write && access !== 'write') return failure('forbidden');

    if (write) db.exec('BEGIN IMMEDIATE');
    try {
      const result = responseSchema.safeParse(dispatch(db, channel, parsed.data));
      const response = result.success ? result.data : failure('inconsistent');
      if (write) db.exec(response.kind === 'receipt' ? 'COMMIT' : 'ROLLBACK');
      return response;
    } catch (error) {
      if (write && db.isTransaction) db.exec('ROLLBACK');
      throw error;
    }
  };
}
