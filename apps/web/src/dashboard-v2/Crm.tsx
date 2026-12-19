import { useRef, useEffect, useState, type FormEvent, type ReactNode } from 'react';
import { Drawer, Icon, Logo } from './ui';
import { agenda } from './presentation';
import type { Activity, CrmData, Job, Screen } from './types';
import './crm.css';

const today = '2026-12-19';
const intent = 'Da candidare';
const activeStages = ['Inviata', 'Primo contatto', 'Prova', 'Colloquio', 'Offerta'];
const stages = [...activeStages, 'Conclusa'];
const outcomes = ['Offerta accettata', 'Rifiuto ricevuto', 'Ritirata', 'Offerta rifiutata', 'Altro'];
const tabs = { sent: 'In corso', todo: intent, end: 'Concluse', all: 'Tutte' };
type Tab = keyof typeof tabs;
const phaseOptions = { sent: activeStages, todo: [intent], end: ['Conclusa'], all: [intent, ...stages] };
const orders = { next: 'Prossima attività', sent: 'Invii più recenti', co: 'Azienda A–Z' };
const defaults = { phase: '', origin: '', sort: 'next' };

function stamp(date: string, full = false) {
  if (!date) return '—';
  return new Date(date + 'T12:00:00').toLocaleDateString('it-IT', {
    day: 'numeric',
    month: full ? 'long' : 'short',
    ...(full || date.slice(0, 4) !== today.slice(0, 4) ? { year: 'numeric' } : {}),
  });
}

function value(data: FormData, key: string) {
  return String(data.get(key) ?? '').trim();
}

function contacts(data: FormData) {
  return { name: value(data, 'recruiter'), note: value(data, 'note'), contact: value(data, 'contact') };
}

function Contacts({ crm }: { crm?: CrmData }) {
  return (
    <>
      <label htmlFor="cx-recruiter">Recruiter</label>
      <input
        id="cx-recruiter"
        name="recruiter"
        maxLength={100}
        defaultValue={crm?.name}
        placeholder="Nome e cognome…"
      />
      <label htmlFor="cx-contact">Contatto</label>
      <input
        id="cx-contact"
        name="contact"
        maxLength={150}
        defaultValue={crm?.contact}
        placeholder="Email o telefono…"
      />
      <label htmlFor="cx-note">Note personali</label>
      <textarea
        id="cx-note"
        name="note"
        maxLength={1600}
        defaultValue={crm?.note}
        placeholder="Appunti sul processo o sul colloquio…"
      />
      <p className="hint">
        <small>Usa solo dati di prova. Le informazioni restano in questa demo.</small>
      </p>
    </>
  );
}

function FormDrawer({
  title,
  back,
  action,
  onSubmit,
  children,
  extra,
}: {
  title: string;
  back: () => void;
  action: string;
  children: ReactNode;
  extra?: ReactNode;
  onSubmit: (data: FormData) => void;
}) {
  const dirty = useRef(false);
  useEffect(() => {
    function warn(e: BeforeUnloadEvent) {
      if (dirty.current) {
        e.preventDefault();
        e.returnValue = true;
      }
    }
    window.addEventListener('beforeunload', warn);
    return () => window.removeEventListener('beforeunload', warn);
  }, []);
  function dismiss() {
    if (!dirty.current || window.confirm('Vuoi abbandonare le modifiche non salvate?')) back();
  }
  function submit(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    onSubmit(new FormData(e.currentTarget));
  }
  return (
    <Drawer
      title={title}
      onClose={dismiss}
      footer={
        <>
          <button className="btn" onClick={dismiss}>
            Annulla
          </button>
          {extra}
          <button className="btn black" type="submit" form="cx-form">
            {action}
          </button>
        </>
      }
    >
      <form
        className="cx-form"
        id="cx-form"
        onChange={() => {
          dirty.current = true;
        }}
        autoComplete="off"
        onSubmit={submit}
      >
        {children}
      </form>
    </Drawer>
  );
}

function NewApplication({ add, close }: { add: Screen['add']; close: () => void }) {
  const [stage, setStage] = useState(intent);
  const sent = stage !== intent;
  function save(data: FormData) {
    const date = sent ? value(data, 'date') : '';
    const log = [stamp(date || today) + ' · ' + (sent ? 'Candidatura inviata' : intent)];
    if (sent && stage !== 'Inviata') log.push(stamp(today) + ' · ' + stage);
    close();
    add(
      value(data, 'title'),
      value(data, 'co'),
      value(data, 'city'),
      { ...contacts(data), stage, date, outcome: '', activities: [], log },
      sent ? 'sent' : 'todo',
    );
  }
  return (
    <FormDrawer title="Nuova candidatura" back={close} action="Aggiungi" onSubmit={save}>
      <h2>Aggiungi una posizione esterna</h2>
      <p>Registra un ruolo trovato fuori da Job Watch.</p>
      <label htmlFor="cx-co">Azienda</label>
      <input id="cx-co" name="co" maxLength={100} required pattern=".*\S.*" placeholder="Nome azienda…" />
      <label htmlFor="cx-title">Posizione</label>
      <input id="cx-title" name="title" maxLength={140} required pattern=".*\S.*" placeholder="Ruolo…" />
      <label htmlFor="cx-city">Sede facoltativa</label>
      <input id="cx-city" name="city" maxLength={100} placeholder="Città o remoto…" />
      <label htmlFor="cx-stage">Situazione</label>
      <select id="cx-stage" name="stage" value={stage} onChange={(e) => setStage(e.target.value)}>
        {[intent, ...activeStages].map((s) => (
          <option key={s}>{s}</option>
        ))}
      </select>
      {sent && (
        <>
          <label htmlFor="cx-date">Data di invio</label>
          <input id="cx-date" name="date" type="date" required max={today} defaultValue={today} />
          <label className="cx-check">
            <input type="checkbox" name="confirmed" required />
            Confermo di aver già inviato la candidatura.
          </label>
        </>
      )}
      <Contacts />
    </FormDrawer>
  );
}

function timeline(job: Job) {
  return agenda([job]).map(({ event }) => event);
}

function phase(job: Job) {
  return job.status === 'todo' ? intent : job.status === 'end' ? 'Conclusa' : job.crm.stage;
}

function Row({ job, open, next }: { job: Job; open: Screen['open']; next: Activity | undefined }) {
  const { status, crm } = job;
  const latest = crm.log.at(-1) || phase(job);
  const divider = latest.indexOf(' · ');
  return (
    <button className="cx-row" onClick={() => open({ kind: 'crm', id: job.id })}>
      <span className="cx-who flex">
        <Logo name={job.co} />
        <span className="grow">
          <b>{job.title}</b>
          <small>{[job.co, job.city].filter(Boolean).join(' · ')}</small>
        </span>
      </span>
      <span className={'cx-state cx-' + status}>{crm.outcome || phase(job)}</span>
      <span className="cx-last">
        {divider < 0 ? (
          latest
        ) : (
          <>
            {latest.slice(divider + 3)}
            <small>{latest.slice(0, divider)}</small>
          </>
        )}
      </span>
      <span className="cx-next">
        {next ? (
          <>
            {next.title}
            <small>
              {next.date === today ? 'Oggi' : stamp(next.date)} · {next.time}
            </small>
          </>
        ) : (
          <span className="muted">{status === 'end' ? '—' : 'Da definire'}</span>
        )}
      </span>
      <span className="cx-date">
        {status === 'todo' ? '—' : stamp(crm.date)} <small>{job.external ? 'Esterna' : 'Job Watch'}</small>
      </span>
      <Icon name="right" />
    </button>
  );
}

export function Crm({ jobs, filter, go, open, add }: Screen) {
  const [tab, setTab] = useState<Tab>(Object.hasOwn(tabs, filter) ? (filter as Tab) : 'sent');
  const [query, setQuery] = useState('');
  const [filters, setFilters] = useState(defaults);
  const [modal, setModal] = useState<'new' | 'filter' | null>(null);
  const { phase: stage, origin, sort } = filters;
  const n = [stage, origin].filter(Boolean).length;
  const text = query.toLocaleLowerCase('it-IT').trim();
  const applications = jobs.filter((j) => ['sent', 'todo', 'end'].includes(j.status));
  const visible = applications.filter(
    (j) =>
      (tab === 'all' || j.status === tab) &&
      (!origin || (j.external ? 'manual' : 'jw') === origin) &&
      (!stage || phase(j) === stage) &&
      [j.co, j.title, j.city, j.crm.name].join(' ').toLocaleLowerCase('it-IT').includes(text),
  );
  const upcoming = new Map<string, Activity>();
  for (const { job, event } of agenda(visible)) {
    if (!upcoming.has(job.id)) upcoming.set(job.id, event);
  }
  function nextKey(j: Job) {
    const next = upcoming.get(j.id);
    return next ? next.date + next.time : '9999';
  }
  visible.sort((a, b) => {
    if (sort === 'co') return a.co.localeCompare(b.co, 'it');
    const sent = b.crm.date.localeCompare(a.crm.date);
    return sort === 'sent' ? sent : nextKey(a).localeCompare(nextKey(b)) || sent;
  });

  function clear() {
    setQuery('');
    setFilters(defaults);
    setModal(null);
  }
  function apply(data: FormData) {
    setFilters({ phase: value(data, 'phase'), origin: value(data, 'origin'), sort: value(data, 'sort') });
    setModal(null);
  }
  return (
    <section className="cx-page">
      <div className="between cx-head">
        <div className="grow">
          <h1>Candidature</h1>
          <p className="muted">Segui le selezioni e organizza i prossimi passi.</p>
        </div>
        <div className="flex">
          <button className="btn" onClick={() => open({ kind: 'agenda' })}>
            <Icon name="cal" />
            Agenda
          </button>
          <button className="btn black" onClick={() => setModal('new')}>
            <Icon name="plus" />
            Nuova candidatura
          </button>
        </div>
      </div>
      <section className="panel" aria-label="Le tue candidature">
        <div className="tabs">
          {(Object.keys(tabs) as Tab[]).map((key) => (
            <button
              key={key}
              aria-pressed={tab === key}
              onClick={() => {
                setTab(key);
                setFilters({ ...filters, phase: '' });
              }}
            >
              {tabs[key]}{' '}
              <span className="num">
                {applications.filter((j) => key === 'all' || j.status === key).length}
              </span>
            </button>
          ))}
        </div>
        <div className="cx-tools between">
          <div className="cx-search">
            <Icon name="search" />
            <input
              type="search"
              aria-label="Cerca nelle candidature"
              placeholder="Ruolo, azienda o recruiter…"
              name="search"
              autoComplete="off"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
            />
          </div>
          <button className="btn" onClick={() => setModal('filter')}>
            <Icon name="filter" />
            Filtri{n ? ' (' + n + ')' : ''}
            {sort !== 'next' ? ' · Ordine' : ''}
          </button>
        </div>
        <div className="cx-row cx-header" aria-hidden="true">
          <span>Posizione</span>
          <span>Fase</span>
          <span>Ultimo evento</span>
          <span>Prossima attività</span>
          <span>Data invio</span>
        </div>
        {visible.map((j) => (
          <Row key={j.id} job={j} next={upcoming.get(j.id)} open={open} />
        ))}
        {!visible.length && (
          <div className="empty">
            {text || n ? (
              <>
                <h3>Nessun risultato</h3>
                <p>Prova a rimuovere i filtri.</p>
                <button className="btn" onClick={clear}>
                  Azzera filtri
                </button>
              </>
            ) : (
              <>
                <h3>Nessuna candidatura in questa vista</h3>
                <p>
                  {tab === 'end'
                    ? 'Qui ritroverai i processi conclusi e il loro esito.'
                    : 'Segna una posizione come da candidare o registrane una esterna.'}
                </p>
                <button className="btn" onClick={() => go('offers')}>
                  Esplora opportunità
                </button>
              </>
            )}
          </div>
        )}
        <div className="foot between">
          <span role="status">
            {visible.length} {visible.length === 1 ? 'posizione' : 'posizioni'}
          </span>
          {(text || n) && visible.length > 0 ? (
            <button className="link" onClick={clear}>
              Azzera filtri
            </button>
          ) : (
            <span>Ordine · {orders[sort as keyof typeof orders]}</span>
          )}
        </div>
      </section>
      {modal === 'new' && <NewApplication close={() => setModal(null)} add={add} />}
      {modal === 'filter' && (
        <FormDrawer
          title="Filtri e ordinamento"
          back={() => setModal(null)}
          action="Applica filtri"
          onSubmit={apply}
          extra={
            <button className="btn" onClick={clear}>
              Azzera
            </button>
          }
        >
          <label htmlFor="cx-sort">Ordina per</label>
          <select id="cx-sort" name="sort" defaultValue={sort}>
            {Object.entries(orders).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </select>
          <label htmlFor="cx-phase">Fase</label>
          <select id="cx-phase" name="phase" defaultValue={stage}>
            <option value="">Tutte</option>
            {phaseOptions[tab].map((s) => (
              <option key={s}>{s}</option>
            ))}
          </select>
          <label htmlFor="cx-origin">Origine</label>
          <select id="cx-origin" name="origin" defaultValue={origin}>
            <option value="">Tutte</option>
            <option value="manual">Esterna</option>
            <option value="jw">Job Watch</option>
          </select>
        </FormDrawer>
      )}
    </section>
  );
}

function Data({ label, text }: { label: string; text: string }) {
  return (
    <div className="between data">
      <span className="muted">{label}</span>
      <b>{text}</b>
    </div>
  );
}

type Detail = Screen & { job: Job };
type Mode = 'detail' | 'edit' | 'log' | 'activity' | Activity;

export function CrmDrawer({ job, open, decide, edit }: Detail) {
  const [mode, setMode] = useState<Mode>('detail');
  const current = phase(job);
  const [stage, setStage] = useState(current);
  const { crm, status } = job;
  const pending = status === 'todo';
  const ended = status === 'end';
  const entries = timeline(job);
  const back = () => setMode('detail');
  const log = (event: string, date = today) => [...crm.log, stamp(date) + ' · ' + event];
  function save(changes: Partial<CrmData>) {
    const data = { ...crm, ...changes };
    edit(job, data, pending ? 'todo' : data.stage === 'Conclusa' ? 'end' : 'sent');
    back();
  }

  if (mode === 'edit') {
    function update(data: FormData) {
      const outcome = stage === 'Conclusa' ? value(data, 'outcome') : '';
      const changed = current !== stage || outcome !== crm.outcome;
      save({
        ...contacts(data),
        stage,
        outcome,
        log: changed ? log([stage, outcome].filter(Boolean).join(' · ')) : crm.log,
        activities: outcome ? [] : crm.activities,
      });
    }
    return (
      <FormDrawer title="Modifica candidatura" back={back} action="Salva modifiche" onSubmit={update}>
        <h2>{job.title}</h2>
        <p>{job.co}</p>
        {!pending && (
          <>
            <label htmlFor="cx-stage">Fase della selezione</label>
            <select id="cx-stage" name="stage" value={stage} onChange={(e) => setStage(e.target.value)}>
              {stages.map((s) => (
                <option key={s}>{s}</option>
              ))}
            </select>
            {stage === 'Conclusa' && (
              <>
                <label htmlFor="cx-outcome">Esito</label>
                <select id="cx-outcome" name="outcome" defaultValue={crm.outcome} required>
                  <option value="">Scegli un esito…</option>
                  {outcomes.map((s) => (
                    <option key={s}>{s}</option>
                  ))}
                </select>
                {entries.length > 0 && (
                  <p className="hint">
                    <small>
                      Con la chiusura verranno rimossi gli appuntamenti futuri di questa candidatura.
                    </small>
                  </p>
                )}
              </>
            )}
          </>
        )}
        <Contacts crm={crm} />
      </FormDrawer>
    );
  }

  if (mode === 'log') {
    return (
      <FormDrawer
        title="Registra evento"
        back={back}
        action="Registra"
        onSubmit={(data) => save({ log: log(value(data, 'event'), value(data, 'date')) })}
      >
        <h2>{job.title}</h2>
        <p>{job.co}</p>
        <label htmlFor="cx-event">Evento</label>
        <input
          id="cx-event"
          name="event"
          maxLength={100}
          pattern=".*\S.*"
          required
          placeholder="Es. Primo colloquio completato…"
        />
        <label htmlFor="cx-date">Data</label>
        <input type="date" id="cx-date" name="date" max={today} defaultValue={today} required />
      </FormDrawer>
    );
  }

  if (mode === 'activity' || typeof mode === 'object') {
    const activity = mode === 'activity' ? null : mode;
    const remaining = entries.filter((e) => e.id !== activity?.id);
    function schedule(data: FormData) {
      const task = {
        id: activity?.id ?? crypto.randomUUID(),
        date: value(data, 'date'),
        time: value(data, 'time'),
        title: value(data, 'title'),
      };
      save({
        activities: [...remaining, task],
        log: log((activity ? 'Modificata' : 'In agenda') + ' · ' + task.title),
      });
    }
    return (
      <FormDrawer
        title={activity ? 'Attività in agenda' : 'Nuova attività'}
        back={back}
        action={activity ? 'Salva modifiche' : 'Aggiungi'}
        onSubmit={schedule}
        extra={
          activity && (
            <button
              className="btn"
              onClick={() =>
                save({
                  activities: remaining,
                  log: log('Completata · ' + activity.title),
                })
              }
            >
              Completata
            </button>
          )
        }
      >
        <h2>{job.title}</h2>
        <p>{job.co}</p>
        <label htmlFor="cx-activity">Attività</label>
        <input
          id="cx-activity"
          name="title"
          defaultValue={activity?.title}
          maxLength={100}
          required
          pattern=".*\S.*"
          placeholder="Es. Colloquio con il team…"
        />
        <label htmlFor="cx-date">Data</label>
        <input
          type="date"
          id="cx-date"
          name="date"
          required
          min={today}
          max="2027-12-31"
          defaultValue={activity?.date ?? today}
        />
        <label htmlFor="cx-time">Ora</label>
        <input type="time" id="cx-time" name="time" required defaultValue={activity?.time ?? '16:00'} />
        <p className="info">L’attività resta nella demo. Nessun messaggio o invito verrà inviato.</p>
      </FormDrawer>
    );
  }

  return (
    <Drawer
      title="Candidatura"
      onClose={() => open(null)}
      footer={
        <>
          {!job.external && (
            <button className="btn" onClick={() => open({ kind: 'job', id: job.id })}>
              Apri posizione
            </button>
          )}
          <button
            className={pending ? 'btn' : 'btn black'}
            onClick={() => {
              setStage(current);
              setMode('edit');
            }}
          >
            Modifica
          </button>
          {pending && (
            <button className="btn black" onClick={() => decide(job, 'sent')}>
              Ho inviato
            </button>
          )}
        </>
      }
    >
      <div className="flex cx-identity">
        <Logo name={job.co} />
        <div className="grow">
          <h2>{job.title}</h2>
          <p>{[job.co, job.city].filter(Boolean).join(' · ')}</p>
        </div>
      </div>
      <div className="closeup">
        <Data label="Fase" text={current} />
        {ended && <Data label="Esito" text={crm.outcome} />}
        <Data label="Origine" text={job.external ? 'Esterna' : 'Job Watch'} />
        {!pending && <Data label="Invio" text={stamp(crm.date, true)} />}
      </div>
      {!ended && (
        <>
          <div className="between cx-section">
            <h3>Prossime attività</h3>
            <button className="link" aria-label="Aggiungi attività" onClick={() => setMode('activity')}>
              <Icon name="plus" />
              Aggiungi
            </button>
          </div>
          {entries.length === 0 && <p>Nessuna attività in programma.</p>}
          {entries.map((e) => (
            <button key={e.id} className="event cx-activity" onClick={() => setMode(e)}>
              <span className={'datebox' + (e.date === today ? ' today' : '')}>
                <strong>{Number(e.date.slice(-2))}</strong>
                <span>{stamp(e.date).split(' ')[1]}</span>
              </span>
              <span className="grow">
                <b>{e.title}</b>
                <small>
                  {stamp(e.date, true)} · {e.time}
                </small>
              </span>
              <Icon name="right" />
            </button>
          ))}
        </>
      )}
      <h3>Referente e note</h3>
      <Data label="Recruiter" text={crm.name || 'Da definire'} />
      {crm.contact && <Data label="Contatto" text={crm.contact} />}
      <p className="cx-notes">{crm.note || 'Nessuna nota.'}</p>
      <div className="between cx-section">
        <h3>Cronologia</h3>
        <button className="link" aria-label="Registra evento" onClick={() => setMode('log')}>
          <Icon name="plus" />
          Evento
        </button>
      </div>
      <ol className="cx-log">
        {crm.log.length ? crm.log.map((line, i) => <li key={i}>{line}</li>).reverse() : <li>{current}</li>}
      </ol>
    </Drawer>
  );
}
