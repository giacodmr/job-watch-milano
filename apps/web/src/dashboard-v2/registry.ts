import { labels, type CrmData, type Job, type Status } from './types';

// Synthetic only. Both clients use the same record, independent of Daily ordering.
interface Reference {
  operation: string;
  channel: 'dashboard' | 'chat';
  id: string;
  revision: string;
  version: number;
}
export type Command = Reference &
  (
    | { kind: 'decide'; status: Status }
    | { kind: 'edit'; data: CrmData; status: 'sent' | 'todo' | 'end' }
    | { kind: 'add'; job: Job }
  );
type Receipt = Reference & { kind: Command['kind']; status: Status };
export type Registry = { jobs: Job[]; receipts: Receipt[] };
type Result = { registry: Registry; result: 'ok' | 'duplicate' | 'conflict' | 'invalid' };

export function createRegistry(jobs: Job[]): Registry {
  const unique = new Map<string, Job>();
  for (const job of jobs) {
    const seen = unique.get(job.id);
    if (seen) {
      // Revision identifiers are opaque. The caller must supply the current revision.
      if (seen.revision !== job.revision || seen.version !== job.version || seen.status !== job.status)
        throw new Error('Versioni incompatibili per la stessa posizione demo');
      continue;
    }
    const copy = structuredClone(job);
    if (copy.status === 'changed') copy.fit = null;
    unique.set(copy.id, copy);
  }
  return { jobs: [...unique.values()], receipts: [] };
}

const allowed: Partial<Record<Status, Status[]>> = {
  open: ['saved', 'todo', 'skip', 'sent'],
  saved: ['open', 'todo', 'skip', 'sent'],
  skip: ['open'],
  todo: ['open', 'skip', 'sent'],
};

function decide(job: Job, status: Status): Job | undefined {
  if (!allowed[job.status]?.includes(status) || (job.external && status !== 'sent')) return;
  const entry = '19 dic · ' + (status === 'sent' ? 'Candidatura inviata' : labels[status]);
  const crm = {
    ...job.crm,
    stage: status === 'sent' || status === 'todo' ? labels[status] : '',
    date: status === 'sent' ? '2026-12-19' : '',
    log: [...job.crm.log, entry],
  };
  return { ...job, status, crm, history: [...job.history, entry] };
}

function matchesStage(status: Status, crm: CrmData) {
  if (status === 'todo') return crm.stage === labels.todo && !crm.date && !crm.outcome;
  if (!crm.date) return false;
  if (status === 'end') return crm.stage === labels.end && !!crm.outcome;
  return (
    status === 'sent' &&
    !crm.outcome &&
    ['Inviata', 'Primo contatto', 'Prova', 'Colloquio', 'Offerta'].includes(crm.stage)
  );
}

function edit(job: Job, command: Extract<Command, { kind: 'edit' }>): Job | undefined {
  const { status, data } = command;
  // Registering a submission requires its own confirmed decision.
  const permitted =
    job.status === 'todo'
      ? status === 'todo'
      : (job.status === 'sent' || job.status === 'end') && (status === 'sent' || status === 'end');
  if (!permitted || !matchesStage(status, data) || data.date !== job.crm.date) return;
  if (job.crm.log.some((entry, index) => data.log[index] !== entry)) return;
  const crm = structuredClone(data);
  if (status === 'end') crm.activities = [];
  const history = job.crm.stage === crm.stage ? job.history : [...job.history, '19 dic · ' + crm.stage];
  return { ...job, status, crm, history };
}

// Reloading through the storage schema may change object key order. Preserve
// the order of history and agenda entries, not the order of their fields.
function sameCrm(a: CrmData, b: CrmData) {
  return (
    a.name === b.name &&
    a.contact === b.contact &&
    a.stage === b.stage &&
    a.date === b.date &&
    a.outcome === b.outcome &&
    a.note === b.note &&
    a.log.length === b.log.length &&
    a.log.every((value, i) => value === b.log[i]) &&
    a.activities.length === b.activities.length &&
    a.activities.every(({ id, date, time, title }, i) => {
      const event = b.activities[i];
      return event && event.id === id && event.date === date && event.time === time && event.title === title;
    })
  );
}

export function apply(registry: Registry, command: Command): Result {
  const { operation, channel, id, revision, version, kind } = command;
  const status = command.kind === 'add' ? command.job.status : command.status;
  const invalid = { registry, result: 'invalid' } as const;
  const conflict = { registry, result: 'conflict' } as const;
  if (!operation.trim() || !id.trim() || !revision.trim() || !Number.isSafeInteger(version) || version < 0)
    return invalid;

  // Consult receipts before comparing versions. A retry of a successful decision
  // necessarily has an older version. Never copy contact details or notes into receipts.
  const current = registry.jobs.find((job) => job.id === id);
  const prior = registry.receipts.find((row) => row.operation === operation);
  if (prior) {
    if (
      prior.id !== id ||
      prior.revision !== revision ||
      prior.version !== version + 1 ||
      prior.kind !== kind ||
      prior.status !== status ||
      prior.channel !== channel
    )
      return conflict;
    // For the last write, compare against the resulting record instead of
    // retaining a second copy of the CRM data in every receipt.
    if (current?.version === prior.version && command.kind !== 'decide') {
      if (
        command.kind === 'add' &&
        (current.title !== command.job.title ||
          current.co !== command.job.co ||
          current.city !== command.job.city)
      )
        return conflict;
      const data = command.kind === 'edit' ? command.data : command.job.crm;
      const expected = status === 'end' ? { ...data, activities: [] } : data;
      if (!sameCrm(current.crm, expected)) return conflict;
    }
    return { registry, result: 'duplicate' };
  }

  let next: Job | undefined;
  if (command.kind === 'add') {
    if (current) return conflict;
    const job = command.job;
    if (
      !job.external ||
      job.id !== id ||
      job.revision !== revision ||
      version !== 0 ||
      job.version !== 0 ||
      !job.co.trim() ||
      !job.title.trim() ||
      (status !== 'sent' && status !== 'todo') ||
      !matchesStage(status, job.crm)
    )
      return invalid;
    next = structuredClone(job);
  } else {
    if (!current) return invalid;
    if (current.revision !== revision || current.version !== version) return conflict;
    next = command.kind === 'decide' ? decide(current, command.status) : edit(current, command);
  }
  if (!next) return invalid;

  const updated = { ...next, version: version + 1 };
  const jobs = current
    ? registry.jobs.map((job) => (job.id === id ? updated : job))
    : [...registry.jobs, updated];
  const receipt = { operation, channel, id, revision, version: updated.version, kind, status };
  return { registry: { jobs, receipts: [...registry.receipts, receipt] }, result: 'ok' };
}
