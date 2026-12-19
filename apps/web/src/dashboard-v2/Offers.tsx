import { useState } from 'react';
import { labels, type Job, type Screen, type Status } from './types';
import { Drawer, Icon, Logo } from './ui';
import './offers.css';

type Tab = Status | 'all';
type Order = Screen['order'] | 'company';
const currentTabs: Tab[] = ['open', 'saved', 'todo', 'sent', 'changed', 'all'];
const archiveTabs: Tab[] = ['all', 'skip', 'auto', 'closed', 'end'];
const tabTitle: Record<Tab, string> = {
  ...labels,
  all: 'Tutte',
  saved: 'Salvate',
  sent: 'Inviate',
  skip: 'Scartate da me',
  closed: 'Annunci chiusi',
  auto: 'Scarti AI',
  end: 'Concluse',
};
const filterLabels = {
  co: 'Azienda',
  city: 'Sede',
  mode: 'Modalità',
  day: 'Prima rilevazione',
  fit: 'Fit minimo',
  years: 'Anni minimi richiesti',
  pay: 'Retribuzione',
  min: 'Estremo inferiore della fascia RAL',
  missing: 'Includi RAL assente',
};
type Filter = keyof typeof filterLabels;
type Filters = Partial<Record<Filter, string>>;
const dates: Record<string, string> = { '19': 'Oggi', '18': 'Da ieri', '17': 'Ultimi 3 giorni' };
const payKind = (j: Job) => (!j.pay ? 'Assente' : j.est ? 'Stimata' : 'Pubblicata');
const payLabel = (j: Job) => (j.pay ? j.pay + 'k €' : 'N.d.');
const experience = (j: Job) => (j.yrs ? j.yrs + ' anni' : 'N.d.');
const statusLabel = (j: Job) => (j.status === 'sent' ? j.crm.stage || labels.sent : labels[j.status]);
const summaryOnly = (j: Job) => ['auto', 'closed', 'changed'].includes(j.status);
const score = (j: Job) => (j.status === 'changed' ? null : j.fit);

function tag(key: Filter, value: string) {
  switch (key) {
    case 'day':
      return dates[value];
    case 'fit':
      return 'Fit ≥ ' + value;
    case 'years':
      return 'Esperienza richiesta ≤ ' + value + ' anni';
    case 'min':
      return 'RAL da ' + value + 'k €';
    case 'missing':
      return filterLabels.missing;
    case 'pay':
      return 'RAL ' + value.toLowerCase();
    default:
      return value;
  }
}

// Keep dependent filters coherent when changing a selection or removing a chip.
function setFilter(previous: Filters, key: Filter, value: string) {
  const next = { ...previous, [key]: value };
  if (!value) delete next[key];
  if (next.pay === 'Assente') delete next.min;
  if (next.pay || !next.min) delete next.missing;
  return next;
}

function matches(j: Job, words: string[], f: Filters) {
  const text = [j.co, j.title, j.city, j.mode].join(' ').toLocaleLowerCase('it');
  return (
    words.every((w) => text.includes(w)) &&
    (!f.co || j.co === f.co) &&
    (!f.city || j.city === f.city) &&
    (!f.mode || j.mode === f.mode) &&
    (!f.day || j.day >= Number(f.day)) &&
    (!f.fit || (score(j) ?? -1) >= Number(f.fit)) &&
    (!f.years || Number.parseInt(j.yrs, 10) <= Number(f.years)) &&
    (!f.pay || payKind(j) === f.pay) &&
    (!f.min || (j.pay ? Number.parseInt(j.pay, 10) >= Number(f.min) : !!f.missing))
  );
}

function orderBy(order: Order) {
  return (a: Job, b: Job) => {
    const fit = (score(b) ?? -1) - (score(a) ?? -1);
    const date = b.day - a.day;
    if (order === 'date') return date || fit;
    if (order === 'company') return a.co.localeCompare(b.co, 'it') || fit;
    return fit || date;
  };
}

function FiltersDrawer({
  jobs,
  filters,
  apply,
  close,
}: {
  jobs: Job[];
  filters: Filters;
  apply: (next: Filters) => void;
  close: () => void;
}) {
  const [draft, setDraft] = useState(filters);
  const choices = (key: 'co' | 'city' | 'mode') =>
    [...new Set(jobs.map((j) => j[key]).filter(Boolean))].sort((a, b) => a.localeCompare(b, 'it'));
  function field(key: Filter, values: string[], format: (value: string) => string | undefined = (v) => v) {
    return (
      <label>
        {filterLabels[key]}
        <select
          name={key}
          value={draft[key] ?? ''}
          disabled={key === 'min' && draft.pay === 'Assente'}
          onChange={(event) => setDraft(setFilter(draft, key, event.currentTarget.value))}
        >
          <option value="">Qualsiasi</option>
          {values.map((v) => (
            <option key={v} value={v}>
              {format(v)}
            </option>
          ))}
        </select>
      </label>
    );
  }
  return (
    <Drawer
      title="Filtri opportunità"
      onClose={close}
      footer={
        <>
          <button className="btn" onClick={() => apply({})}>
            Azzera
          </button>
          <button className="btn black" type="submit" form="offers-filter">
            Applica filtri
          </button>
        </>
      }
    >
      <h2>Restringi la ricerca</h2>
      <form
        className="o-filter"
        id="offers-filter"
        onSubmit={(event) => {
          event.preventDefault();
          apply(draft);
        }}
      >
        {field('co', choices('co'))}
        <div className="o-pair">
          {field('city', choices('city'))}
          {field('mode', choices('mode'))}
        </div>
        <div className="o-pair">
          {field('day', ['19', '18', '17'], (value) => dates[value])}
          {field('fit', ['75', '80', '85', '90'])}
        </div>
        {field('years', ['1', '2', '3'], (value) => 'Al massimo ' + value)}
        {field('pay', ['Pubblicata', 'Stimata', 'Assente'])}
        {field('min', ['35', '40', '45', '50'], (value) => value + '.000 €')}
        <label className="o-checkbox">
          <input
            type="checkbox"
            name="missing"
            checked={!!draft.missing}
            disabled={!!draft.pay || !draft.min}
            onChange={(event) =>
              setDraft(setFilter(draft, 'missing', event.currentTarget.checked ? 'yes' : ''))
            }
          />
          Includi anche la RAL assente nella soglia
        </label>
        <p className="o-note">
          La soglia include le stime. Se cerchi solo cifre dichiarate scegli “Pubblicata”.
        </p>
      </form>
    </Drawer>
  );
}

function Fit({ job }: { job: Job }) {
  const value = score(job);
  const tone = value === null ? 'muted' : value < 70 ? 'red' : value < 80 ? 'amber' : '';
  return (
    <span className={'o-fit ' + tone}>
      <span className="o-visually-hidden">Fit {value === null && 'non disponibile'}</span>
      {value ?? '—'}
    </span>
  );
}

function OfferRow({
  job: j,
  archive,
  compact,
  open,
  decide,
}: Pick<Screen, 'compact' | 'open' | 'decide'> & {
  job: Job;
  archive: boolean;
}) {
  const [expanded, setExpanded] = useState(false);
  const date = j.day === 19 ? 'Oggi' : j.day === 18 ? 'Ieri' : j.day + ' dic';
  const detail = () => open({ kind: 'job', id: j.id });
  const status = <span className={'o-status s-' + j.status}>{statusLabel(j)}</span>;
  const simple = archive || summaryOnly(j);
  const dense = compact && !expanded && !simple;
  return (
    <li className={'o-cols o-row' + (dense ? ' o-dense' : '')}>
      <div className="o-primary flex">
        <Logo name={j.co} />
        <div className="grow">
          <button className="role" aria-label={'Apri ' + j.title + ' · ' + j.co} onClick={detail}>
            {j.title}
          </button>
          <div className="company">
            {j.co} · {j.city} · {j.mode}
            {!archive && (
              <span className="o-mid">
                {' '}
                · {experience(j)} · {date}
              </span>
            )}
          </div>
        </div>
      </div>
      <Fit job={j} />
      {archive ? (
        <>
          {status}
          <span className="o-date">{date}</span>
        </>
      ) : (
        <>
          <div className="o-pay">
            <span className="o-visually-hidden">RAL </span>
            {payLabel(j)}
            <small>{payKind(j)}</small>
          </div>
          <span className="o-yr">{experience(j)}</span>
          <span className="o-date">
            <span className="o-visually-hidden">Rilevata </span>
            {date}
          </span>
          {status}
        </>
      )}
      {j.status === 'open' || j.status === 'saved' ? (
        <button
          className={'ico bookmark' + (j.status === 'saved' ? ' selected' : '')}
          aria-label={(j.status === 'saved' ? 'Rimetti tra le posizioni da decidere ' : 'Salva ') + j.title}
          onClick={() => decide(j, j.status === 'saved' ? 'open' : 'saved')}
        >
          <Icon name="bookmark" />
        </button>
      ) : (
        <button className="ico o-end" aria-label={'Vedi dettagli di ' + j.title} onClick={detail}>
          <Icon name="right" />
        </button>
      )}
      <div className="o-narrow">
        {!archive && (
          <>
            {j.pay ? payLabel(j) + ' ' + payKind(j).toLowerCase() : 'RAL assente'} · {experience(j)} ·{' '}
          </>
        )}
        {date} {status}
      </div>
      {simple ? (
        <div className="o-message">{j.why || 'Motivazione non disponibile.'}</div>
      ) : (
        <button className="flex o-reason" aria-expanded={expanded} onClick={() => setExpanded(!expanded)}>
          {dense || !j.why ? 'Motivazione e requisiti' : j.why}
          <Icon name="down" />
        </button>
      )}
      {expanded && !simple && (
        <div className="o-exp">
          <div>
            <b>Da verificare</b>
            <p>{j.risk || 'Nessuna indicazione'}</p>
          </div>
          <div>
            <b>Prospettive</b>
            <p>{j.growth || 'Non disponibili'}</p>
          </div>
          <button className="btn" onClick={detail}>
            Apri dettaglio
          </button>
        </div>
      )}
    </li>
  );
}

export function Offers({ jobs, page, filter, order, compact, toggleDensity, open, go, decide }: Screen) {
  const archive = page === 'archive';
  const tabs = archive ? archiveTabs : currentTabs;
  const company = !archive && filter.startsWith('company:') ? filter.slice('company:'.length) : '';
  const [tab, setTab] = useState<Tab>(
    () => tabs.find((t) => t === filter) ?? (archive || company ? 'all' : 'open'),
  );
  const [query, setQuery] = useState('');
  const [filters, setFilters] = useState<Filters>(() => (company ? { co: company } : {}));
  const [editing, setEditing] = useState(false);
  const [customSort, setSort] = useState<Order>();
  const sort = archive ? 'date' : (customSort ?? order);
  const active = (Object.keys(filterLabels) as Filter[]).filter((key) => filters[key]);
  const words = query.trim().toLocaleLowerCase('it').split(/\s+/);
  const collection = jobs.filter((j) => !j.external && tabs.includes(j.status));
  const matching = collection.filter((j) => matches(j, words, filters));
  const results = matching.filter((j) => tab === 'all' || j.status === tab).sort(orderBy(sort));
  const headers = archive
    ? ['Posizione', 'Fit', 'Origine', 'Data']
    : ['Posizione', 'Fit', 'RAL annua', 'Esperienza', 'Rilevata', 'Stato'];
  const title = archive ? 'Archivio' : 'Opportunità';
  return (
    <>
      <div className="between op-heading">
        <div>
          <h1>{title}</h1>
          <p>
            {archive
              ? 'Scarti e annunci chiusi, con la loro provenienza.'
              : 'Le posizioni selezionate e le tue decisioni.'}
          </p>
        </div>
        <button className="btn" onClick={() => go(archive ? 'offers' : 'archive')}>
          <Icon name={archive ? 'bag' : 'archive'} />
          {archive ? 'Opportunità' : 'Archivio'}
        </button>
      </div>
      <section className="panel o-panel" aria-label={title}>
        <div className="tabs o-tabs" role="group" aria-label="Stato">
          {tabs.map((t) => (
            <button key={t} aria-pressed={t === tab} onClick={() => setTab(t)}>
              {tabTitle[t]}{' '}
              <span className="num">
                {t === 'all' ? matching.length : matching.filter((j) => j.status === t).length}
              </span>
            </button>
          ))}
        </div>
        <div className="o-tools between">
          <label className="o-search flex">
            <Icon name="search" />
            <input
              type="search"
              autoComplete="off"
              name="query"
              placeholder="Cerca ruolo, azienda o sede…"
              aria-label={'Cerca in ' + title}
              value={query}
              onChange={(event) => setQuery(event.currentTarget.value)}
            />
          </label>
          {!archive && (
            <div className="flex o-sort">
              <button
                className="ico"
                aria-label={compact ? 'Mostra motivazioni' : 'Compatta le righe'}
                onClick={toggleDensity}
              >
                <Icon name={compact ? 'daily' : 'menu'} />
              </button>
              <button
                className={'btn' + (active.length ? ' active' : '')}
                onClick={() => setEditing(true)}
                aria-haspopup="dialog"
              >
                <Icon name="filter" />
                Filtri{active.length > 0 && ' · ' + active.length}
              </button>
              <select
                className="o-order"
                aria-label="Ordina opportunità"
                name="sort"
                value={sort}
                onChange={(event) => setSort(event.currentTarget.value as Order)}
              >
                <option value="fit">Fit più alto</option>
                <option value="date">Più recenti</option>
                <option value="company">Azienda A–Z</option>
              </select>
            </div>
          )}
        </div>
        {archive && (
          <p className="o-insight">Negli scarti AI restano solo i dati essenziali e la motivazione.</p>
        )}
        {active.length > 0 && (
          <div className="o-tags flex wrap">
            {active.map((key) => (
              <button
                key={key}
                className="o-tag flex"
                aria-label={'Rimuovi filtro ' + filterLabels[key] + ' · ' + tag(key, filters[key] ?? '')}
                onClick={() => setFilters(setFilter(filters, key, ''))}
              >
                {tag(key, filters[key] ?? '')}
                <Icon name="x" />
              </button>
            ))}
            <button className="link" onClick={() => setFilters({})}>
              Azzera filtri
            </button>
          </div>
        )}
        {tab === 'changed' && (
          <p className="o-insight">
            I requisiti sono cambiati dopo la valutazione. Il Fit precedente è sospeso.
          </p>
        )}
        {results.length ? (
          <div className={'o-table' + (archive ? ' o-archive' : '')}>
            <div className="o-cols o-labels" aria-hidden="true">
              {headers.map((h) => (
                <span key={h}>
                  {h}
                  {!archive && ((h === 'Fit' && sort === 'fit') || (h === 'Rilevata' && sort === 'date')) && (
                    <Icon name="desc" />
                  )}
                </span>
              ))}
            </div>
            <ul className="o-list" aria-label={tabTitle[tab]}>
              {results.map((j) => (
                <OfferRow
                  key={j.id}
                  job={j}
                  archive={archive}
                  compact={compact}
                  open={open}
                  decide={decide}
                />
              ))}
            </ul>
          </div>
        ) : (
          <div className="empty">
            <h2>Nessuna posizione in questa vista</h2>
            <p>
              {query || active.length
                ? 'Prova a rimuovere i filtri o a cambiare la ricerca.'
                : tab === 'open'
                  ? 'Hai esaminato tutte le posizioni.'
                  : 'Puoi consultare le altre viste della lista.'}
            </p>
            <button
              className="btn"
              onClick={() => {
                setTab('all');
                setQuery('');
                setFilters({});
              }}
            >
              Mostra tutte
            </button>
          </div>
        )}
        <div className="between foot">
          <span role="status">
            {results.length}
            {results.length === 1 ? ' posizione' : ' posizioni'}
          </span>
          <span>{archive ? 'Storico demo' : 'Dati demo · 19 dic'}</span>
        </div>
      </section>
      {editing && (
        <FiltersDrawer
          jobs={collection}
          filters={filters}
          close={() => setEditing(false)}
          apply={(next) => {
            setFilters(next);
            setEditing(false);
          }}
        />
      )}
    </>
  );
}

type DetailProps = Pick<Screen, 'decide' | 'open' | 'go'> & { job: Job };

function Decisions({ job, decide, open, go }: DetailProps) {
  const status = job.status;
  if (summaryOnly(job))
    return (
      <>
        <button className="btn" onClick={() => open({ kind: 'company', name: job.co })}>
          Vedi azienda
        </button>
        <button className="btn black" onClick={() => go(status === 'changed' ? 'offers' : 'archive', status)}>
          Vedi elenco
        </button>
      </>
    );
  if (status === 'sent' || status === 'end') {
    return (
      <button className="btn black" onClick={() => open({ kind: 'crm', id: job.id })}>
        Apri candidatura
      </button>
    );
  }
  if (status === 'skip') {
    return (
      <button className="btn black" onClick={() => decide(job, 'open')}>
        Ripristina tra le decisioni
      </button>
    );
  }
  return (
    <>
      <button className="btn red" onClick={() => decide(job, 'skip')}>
        Scarta
      </button>
      <button className="btn" onClick={() => decide(job, status === 'open' ? 'saved' : 'open')}>
        {status === 'open' ? 'Salva' : 'Da decidere'}
      </button>
      <button className={status === 'todo' ? 'btn black' : 'btn'} onClick={() => decide(job, 'sent')}>
        Ho inviato
      </button>
      {status !== 'todo' && (
        <button className="btn black" onClick={() => decide(job, 'todo')}>
          Da candidare
        </button>
      )}
    </>
  );
}

function Analysis({ job: j, open }: Pick<DetailProps, 'job' | 'open'>) {
  return (
    <>
      <div className="o-pair o-facts">
        <div>
          <small>RAL {payKind(j).toLowerCase()}</small>
          <b>{payLabel(j)}</b>
        </div>
        <div>
          <small>Esperienza richiesta</small>
          <b>{experience(j)}</b>
        </div>
      </div>
      <h3>Perché può interessarti</h3>
      <p>{j.why || 'Motivazione non disponibile.'}</p>
      <h3>Da verificare</h3>
      <p>{j.risk || 'Nessuna indicazione.'}</p>
      <h3>Prospettive di crescita</h3>
      <p>{j.growth || 'Non disponibili.'}</p>
      <details className="o-read">
        <summary>Quali elementi sostengono il giudizio?</summary>
        {j.summary && <p>{j.summary}</p>}
        {j.skills && (
          <p>
            <b>Competenze richieste</b> · {j.skills}
          </p>
        )}
        <p>Il Fit misura l’affinità con il profilo. La probabilità di ottenere un colloquio non è stimata.</p>
        {j.pay && j.est && <p>La RAL è una stima illustrativa. L’annuncio non la dichiara.</p>}
      </details>
      <div className="between data">
        <span>Prima rilevazione</span>
        <b>{j.day} dic 2026</b>
      </div>
      <div className="between data">
        <span>Decisione</span>
        <b>{statusLabel(j)}</b>
      </div>
      {j.status === 'todo' && (
        <button className="btn hint" onClick={() => open({ kind: 'crm', id: j.id })}>
          Gestisci attività e note
        </button>
      )}
    </>
  );
}

export function JobDrawer({ job: j, open, decide, go }: Screen & { job: Job }) {
  const [section, setSection] = useState('Analisi AI');
  const company = (
    <button className="btn" onClick={() => open({ kind: 'company', name: j.co })}>
      Vedi azienda
    </button>
  );
  return (
    <Drawer
      title={statusLabel(j)}
      onClose={() => open(null)}
      footer={<Decisions job={j} open={open} go={go} decide={decide} />}
    >
      <div className="flex o-hero">
        <Logo name={j.co} />
        <div className="grow">
          <h2>{j.title}</h2>
          <p>
            {j.co} · {j.city} · {j.mode}
          </p>
        </div>
        <div className="o-score">
          <Fit job={j} />
          <small>Fit / 100</small>
        </div>
      </div>
      {summaryOnly(j) ? (
        <>
          <div className="info">{j.why}</div>
          <div className="between data">
            <span>Rilevazione</span>
            <b>{j.day} dic 2026</b>
          </div>
          <div className="between data">
            <span>Origine</span>
            <b>{j.status === 'auto' ? 'Valutazione AI' : 'Portale aziendale'}</b>
          </div>
          {j.status === 'changed' ? (
            <>
              <h3>In attesa di una nuova analisi</h3>
              <p>Il Fit precedente è sospeso. La posizione rimane fuori dalle decisioni aperte.</p>
            </>
          ) : (
            <>
              <h3>Storico sintetico</h3>
              <p>Il testo integrale dell’annuncio non è disponibile.</p>
            </>
          )}
        </>
      ) : (
        <>
          <div className="tabs o-detail-tabs" role="group" aria-label="Dettaglio posizione">
            {['Analisi AI', 'Annuncio', 'Storico'].map((name) => (
              <button key={name} aria-pressed={section === name} onClick={() => setSection(name)}>
                {name}
              </button>
            ))}
          </div>
          {section === 'Analisi AI' && <Analysis job={j} open={open} />}
          {section === 'Annuncio' && (
            <>
              <h3>Il ruolo</h3>
              <p>{j.summary || 'Sintesi non disponibile.'}</p>
              <h3>Esperienza e competenze</h3>
              <p>
                {j.skills} {j.yrs && 'Esperienza richiesta di ' + experience(j) + '.'}
              </p>
              <h3>Condizioni</h3>
              <p>
                {j.city} · {j.mode}.{' '}
                {j.pay && !j.est ? 'RAL indicata di ' + payLabel(j) + '.' : 'Compenso non pubblicato.'}
              </p>
              <div className="info">
                Sintesi dimostrativa di una posizione inventata. Il testo integrale non è disponibile nella
                demo.
              </div>
              {company}
            </>
          )}
          {section === 'Storico' && (
            <>
              <h3>Stato attuale</h3>
              <div className="between data">
                <span>Decisione</span>
                <b>{statusLabel(j)}</b>
              </div>
              <h3>Cronologia</h3>
              <ol className="o-log">
                {j.history
                  .slice()
                  .reverse()
                  .map((entry, i) => (
                    <li key={i}>{entry}</li>
                  ))}
                {j.start === 'sent' && j.crm.log[0] && <li>{j.crm.log[0]}</li>}
                {j.start !== 'sent' && j.start !== 'open' && <li>Stato iniziale · {labels[j.start]}</li>}
                <li>{j.day} dic · Prima rilevazione</li>
              </ol>
              <h3>Fonte</h3>
              {company}
            </>
          )}
        </>
      )}
    </Drawer>
  );
}
