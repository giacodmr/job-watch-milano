import { Icon, Logo } from './ui';
import { labels, type Job, type Screen } from './types';
import { agenda } from './presentation';

export function Mini({ job, onClick, info }: { job: Job; onClick: () => void; info?: string }) {
  return (
    <button className="mini" onClick={onClick}>
      <Logo name={job.co} />
      <span className="grow">
        <b>{job.title}</b>
        <small>
          {job.co} · {info || job.crm.stage || labels[job.status]}
        </small>
      </span>
      <Icon name="right" />
    </button>
  );
}

export function AgendaList({
  jobs,
  open,
  limit,
  soon = false,
}: Pick<Screen, 'jobs' | 'open'> & { limit?: number; soon?: boolean }) {
  const entries = agenda(jobs).slice(0, limit);
  if (!entries.length)
    return soon ? null : (
      <div className="empty">
        <b>Agenda libera</b>
        <p>Aggiungi un’attività dalla scheda di una candidatura.</p>
      </div>
    );
  return (
    <>
      {entries.map(({ job, event: e }) => (
        <button
          key={job.id + e.id}
          className={soon ? 'soon' : 'event'}
          onClick={() => open({ kind: 'crm', id: job.id })}
        >
          <span className={'datebox' + (e.date === '2026-12-19' ? ' today' : '')}>
            <strong>{Number(e.date.slice(-2))}</strong>
            <span>{new Date(e.date + 'T12:00:00').toLocaleDateString('it-IT', { month: 'short' })}</span>
          </span>
          <span className="grow">
            <b>{e.title}</b>
            <small>
              {job.co} · {e.time}
            </small>
          </span>
          <Icon name="right" />
        </button>
      ))}
    </>
  );
}
