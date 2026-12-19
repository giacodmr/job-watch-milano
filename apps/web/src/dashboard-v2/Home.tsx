import { useState } from 'react';
import { coverage } from './Companies';
import { Drawer, Icon, Logo } from './ui';
import { Mini, AgendaList } from './lists';
import { jobQueue } from './presentation';
import type { Job, Screen } from './types';

const tabs = { open: 'Da decidere', saved: 'Salvate', todo: 'Da candidare', sent: 'In corso' };
type Sort = 'fit' | 'low' | 'date';
interface Filters {
  sort: Sort;
  values: Record<string, string>;
}
const empty: Filters = { sort: 'fit', values: {} };

function Filters({
  jobs,
  filters,
  close,
  update,
}: {
  jobs: Job[];
  filters: Filters;
  close: () => void;
  update: (f: Filters) => void;
}) {
  const options = (field: 'co' | 'city' | 'mode') =>
    Array.from(new Set(jobs.map((j) => j[field]).filter(Boolean))).sort();
  const fields: [string, string, string[]][] = [
    ['co', 'Azienda', options('co')],
    ['city', 'Sede', options('city')],
    ['mode', 'Modalità', options('mode')],
    ['fit', 'Fit minimo', ['75', '80', '85', '90']],
  ];
  return (
    <Drawer
      title="Filtri e ordinamento"
      onClose={close}
      footer={
        <>
          <button className="btn" onClick={() => update(empty)}>
            Azzera
          </button>
          <button type="submit" className="btn black" form="home-filters">
            Applica filtri
          </button>
        </>
      }
    >
      <form
        id="home-filters"
        autoComplete="off"
        onSubmit={(e) => {
          e.preventDefault();
          const form = new FormData(e.currentTarget);
          const values: Record<string, string> = {};
          for (const [key, val] of form) if (key !== 'sort' && val) values[key] = String(val);
          update({ sort: form.get('sort') as Sort, values });
        }}
      >
        <label htmlFor="sort">Ordina per</label>
        <select name="sort" id="sort" defaultValue={filters.sort}>
          <option value="fit">Fit più alto</option>
          <option value="low">Fit più basso</option>
          <option value="date">Più recenti</option>
        </select>
        {fields.map(([id, label, items]) => (
          <div key={id}>
            <label htmlFor={id}>{label}</label>
            <select id={id} name={id} defaultValue={filters.values[id] || ''}>
              <option value="">Qualsiasi</option>
              {items.map((v) => (
                <option key={v}>{v}</option>
              ))}
            </select>
          </div>
        ))}
        <label htmlFor="day">Prima rilevazione</label>
        <select name="day" id="day" defaultValue={filters.values.day || ''}>
          <option value="">Qualsiasi data</option>
          <option value="19">Oggi</option>
          <option value="18">Da ieri</option>
          <option value="17">Ultimi tre giorni</option>
        </select>
      </form>
    </Drawer>
  );
}

function Row({ job: j, open, decide }: { job: Job } & Pick<Screen, 'open' | 'decide'>) {
  const [expanded, expand] = useState(false);
  const date = j.day === 19 ? 'Oggi' : j.day === 18 ? 'Ieri' : j.day + ' dic';
  const saved = j.status === 'saved';
  const detail = () => open({ kind: 'job', id: j.id });
  if (j.external) return <Mini job={j} onClick={() => open({ kind: 'crm', id: j.id })} />;
  return (
    <article className="grid item">
      <div className="flex job">
        <Logo name={j.co} />
        <div className="grow">
          <button className="role" onClick={detail} aria-label={'Apri ' + j.title + ' · ' + j.co}>
            {j.title}
          </button>
          <div className="company">
            {j.co} · {j.city} · {j.mode}
          </div>
        </div>
      </div>
      <b
        className={'fit ' + ((j.fit ?? 0) < 80 ? 'amber' : '')}
        aria-label={'Compatibilità ' + j.fit + ' su 100'}
      >
        {j.fit ?? '—'}
      </b>
      <div className="salary">
        {j.pay ? j.pay + 'k €' : 'RAL n.d.'}
        {j.pay && <small>{j.est ? 'Stimata' : 'Pubblicata'}</small>}
        <span className="mobile">
          {' '}
          · {j.yrs} anni · {date}
        </span>
      </div>
      <div className="exp">
        {j.yrs} anni<small>{date}</small>
      </div>
      {j.status === 'todo' ? (
        <button
          className="ico bookmark"
          aria-label={'Gestisci ' + j.title}
          onClick={() => open({ kind: 'crm', id: j.id })}
        >
          <Icon name="right" />
        </button>
      ) : (
        <button
          className={'ico bookmark ' + (saved ? 'selected' : '')}
          aria-label={(saved ? 'Rimetti tra le posizioni da decidere ' : 'Salva ') + j.title}
          onClick={() => decide(j, saved ? 'open' : 'saved')}
        >
          <Icon name="bookmark" />
        </button>
      )}
      <button className="flex why" aria-expanded={expanded} onClick={() => expand(!expanded)}>
        {j.why}
        <Icon name="down" />
      </button>
      {expanded && (
        <div className="extra">
          <p>
            <b>Da verificare</b> · {j.risk}
          </p>
          <p>
            <b>Crescita</b> · {j.growth}
          </p>
          <button className="btn" onClick={detail}>
            Apri posizione
          </button>
        </div>
      )}
    </article>
  );
}

export function Home(s: Screen) {
  const { jobs, open, go, decide } = s;
  const [tab, select] = useState<'open' | 'saved' | 'todo'>('open');
  const [crm, setCrm] = useState<'sent' | 'todo'>('todo');
  const [show, setShow] = useState(false);
  const [filters, set] = useState<Filters>({ ...empty, sort: s.order });
  const rows = jobQueue(jobs, tab, filters.sort, filters.values);
  const by = (status: string) => jobs.filter((j) => j.status === status);
  const overview = coverage(jobs);
  const count = Object.keys(filters.values).length;
  const entries = by(crm);
  const stats: [string, number | string, () => void][] = [
    ['Annunci rilevati', overview.observed, () => open({ kind: 'monitor' })],
    ['Valutati', overview.evaluated, () => open({ kind: 'monitor' })],
    ['Selezionati', overview.selected, () => open({ kind: 'daily' })],
    ['Candidature attive', by('sent').length, () => go('crm', 'sent')],
    ['Tasso di risposta', '40%', () => open({ kind: 'stats' })],
  ];
  return (
    <>
      <div className="between intro">
        <div>
          <h1>Buongiorno, Giacomo</h1>
          <div className="flex context">
            <time dateTime="2026-12-19T09:05:00+01:00">
              <Icon name="cal" />
              Sabato 19 dicembre 2026 · 09:05
            </time>
            <span className="divider" />
            <button className="flex status" onClick={() => open({ kind: 'monitor' })}>
              <span className="dot" />
              {overview.complete} fonti su {overview.total} complete <Icon name="right" />
            </button>
          </div>
        </div>
        <button className="btn black" onClick={() => open({ kind: 'daily' })}>
          <Icon name="daily" />
          <span className="desktop">Apri la Daily</span>
          <span className="mobile">Daily</span>
        </button>
      </div>
      <AgendaList jobs={jobs} open={open} limit={1} soon />
      <div className="columns">
        <section className="panel" id="jobs">
          <div className="head">
            <h2>Opportunità per te</h2>
            <div className="flex tools">
              <button
                className="ico"
                onClick={() => open({ kind: 'search' })}
                aria-label="Cerca nelle opportunità"
              >
                <Icon name="search" />
              </button>
              <button
                className={'btn ' + (count ? 'active' : '')}
                aria-label="Filtra opportunità"
                onClick={() => setShow(true)}
              >
                <Icon name="filter" />
                <span>Filtri</span>
                {count || null}
              </button>
            </div>
          </div>
          <div className="tabs">
            {(['open', 'saved', 'todo'] as const).map((k) => (
              <button key={k} aria-pressed={tab === k} onClick={() => select(k)}>
                {tabs[k]} <span className="num">{by(k).length}</span>
              </button>
            ))}
          </div>
          {(count > 0 || filters.sort !== 'fit') && (
            <div className="between summary">
              <span>
                {rows.length} risultati ·{' '}
                {{ fit: 'Fit più alto', low: 'Fit più basso', date: 'Più recenti' }[filters.sort]}
              </span>
              <button className="link" onClick={() => set(empty)}>
                Ripristina
              </button>
            </div>
          )}
          <div className="grid thead">
            <span>Posizione</span>
            <button
              className="flex"
              aria-label="Ordina per compatibilità"
              onClick={() => set({ ...filters, sort: filters.sort === 'fit' ? 'low' : 'fit' })}
            >
              Fit
              <Icon name={filters.sort === 'low' ? 'asc' : 'desc'} />
            </button>
            <span>RAL</span>
            <span>Anni · Data</span>
          </div>
          {rows.map((j) => (
            <Row key={j.id} job={j} open={open} decide={decide} />
          ))}
          {!rows.length && (
            <div className="empty">
              <b>
                {count
                  ? 'Nessun risultato'
                  : tab === 'open'
                    ? 'Hai esaminato tutte le posizioni'
                    : 'Nessuna posizione in questa vista'}
              </b>
              {count ? (
                <button className="btn" onClick={() => set(empty)}>
                  Azzera filtri
                </button>
              ) : (
                <button className="btn" onClick={() => go('offers', 'all')}>
                  Esplora opportunità
                </button>
              )}
            </div>
          )}
          <div className="between foot">
            <span aria-live="polite">
              {rows.length} {rows.length === 1 ? 'posizione' : 'posizioni'}
            </span>
            <button className="link" onClick={() => go('offers', tab)}>
              Tutte le opportunità <Icon name="right" />
            </button>
          </div>
        </section>
        <div className="side">
          <section className="panel">
            <div className="head">
              <h2>In agenda</h2>
              <button className="ico" onClick={() => open({ kind: 'agenda' })} aria-label="Gestisci agenda">
                <Icon name="cal" />
              </button>
            </div>
            <AgendaList jobs={jobs} open={open} limit={3} />
            <div className="foot">
              <button className="link" onClick={() => open({ kind: 'agenda' })}>
                Apri agenda <Icon name="right" />
              </button>
            </div>
          </section>
          <section className="panel">
            <div className="head">
              <h2>Candidature</h2>
              <button className="ico" onClick={() => go('crm', crm)} aria-label="Apri candidature">
                <Icon name="right" />
              </button>
            </div>
            <div className="tabs">
              {(['todo', 'sent'] as const).map((k) => (
                <button key={k} aria-pressed={crm === k} onClick={() => setCrm(k)}>
                  {tabs[k]} <span className="num">{by(k).length}</span>
                </button>
              ))}
            </div>
            {entries.slice(0, 3).map((j) => (
              <Mini
                job={j}
                key={j.id}
                info={crm === 'todo' ? j.city : j.crm.stage}
                onClick={() => open({ kind: 'crm', id: j.id })}
              />
            ))}
            {!entries.length && <div className="empty">Nessuna candidatura in questa vista</div>}
            <div className="foot">
              <button className="link" onClick={() => go('crm', crm)}>
                Vedi candidature <Icon name="right" />
              </button>
            </div>
          </section>
        </div>
      </div>
      <section className="panel stats">
        <div className="head">
          <h2>La ricerca di oggi</h2>
          <button className="link" onClick={() => open({ kind: 'stats' })}>
            Statistiche <Icon name="right" />
          </button>
        </div>
        <div className="statsline">
          {stats.map(([label, value, show]) => (
            <button key={label} className="stat" onClick={show}>
              <small>{label}</small>
              <b>{value}</b>
            </button>
          ))}
          <button
            className="chart"
            aria-label="Selezioni degli ultimi sette giorni"
            onClick={() => open({ kind: 'stats' })}
          >
            {[2, 5, 3, 6, 4, 4, overview.selected].map((n, i) => (
              <i key={i} style={{ height: n * 8 }} />
            ))}
          </button>
        </div>
      </section>
      {show && (
        <Filters
          jobs={jobs}
          filters={filters}
          close={() => setShow(false)}
          update={(f) => {
            set(f);
            setShow(false);
          }}
        />
      )}
    </>
  );
}
