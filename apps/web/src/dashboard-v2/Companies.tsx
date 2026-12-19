import { dailyJobs } from './presentation';
import { useRef, useState } from 'react';
import { labels, type Job, type Screen } from './types';
import { Drawer, Icon, Logo } from './ui';
import './companies.css';

type Tier = 'A' | 'B';
interface Source {
  name: string;
  sector: string;
  tier: Tier;
  provider: string;
  observed: number;
  evaluated: number;
  partial: boolean;
}

// One source per company for this synthetic edition only. Never infer closure from an absence.
const sources: readonly Source[] = [
  {
    name: 'Adyen',
    sector: 'Pagamenti',
    tier: 'B',
    provider: 'Adyen Careers',
    observed: 8,
    evaluated: 2,
    partial: false,
  },
  {
    name: 'Amazon',
    sector: 'E-commerce',
    tier: 'A',
    provider: 'Amazon Jobs',
    observed: 29,
    evaluated: 7,
    partial: false,
  },
  {
    name: 'Mastercard',
    sector: 'Pagamenti',
    tier: 'A',
    provider: 'Mastercard Careers',
    observed: 10,
    evaluated: 4,
    partial: false,
  },
  {
    name: 'Nike',
    sector: 'Retail',
    tier: 'A',
    provider: 'Nike Careers',
    observed: 11,
    evaluated: 2,
    partial: false,
  },
  {
    name: 'Prima',
    sector: 'Assicurazioni',
    tier: 'A',
    provider: 'Prima Careers',
    observed: 12,
    evaluated: 3,
    partial: false,
  },
  {
    name: 'Qonto',
    sector: 'Servizi finanziari',
    tier: 'B',
    provider: 'Qonto Careers',
    observed: 9,
    evaluated: 2,
    partial: false,
  },
  {
    name: 'Revolut',
    sector: 'Servizi finanziari',
    tier: 'B',
    provider: 'Revolut Careers',
    observed: 13,
    evaluated: 4,
    partial: false,
  },
  {
    name: 'Roland Berger',
    sector: 'Consulenza',
    tier: 'B',
    provider: 'Roland Berger Careers',
    observed: 7,
    evaluated: 2,
    partial: false,
  },
  {
    name: 'SAP',
    sector: 'Software',
    tier: 'A',
    provider: 'SAP Careers',
    observed: 21,
    evaluated: 4,
    partial: false,
  },
  {
    name: 'Visa',
    sector: 'Pagamenti',
    tier: 'A',
    provider: 'Visa Careers',
    observed: 6,
    evaluated: 2,
    partial: true,
  },
];

const priorities = { A: 'Alta', B: 'Media' };

function companyRows(jobs: Job[]) {
  return sources.map((source) => {
    const matches = jobs.filter((j) => !j.external && j.co === source.name);
    // Daily membership is immutable. A subsequent decision only changes the live queue.
    const selected = dailyJobs(matches).length;
    const listed = matches.filter((j) => ['open', 'saved', 'todo', 'sent', 'changed'].includes(j.status));
    return { ...source, listed, selected };
  });
}

export function coverage(jobs: Job[]) {
  const rows = companyRows(jobs);
  const partial = rows.filter((r) => r.partial).map((r) => r.name);
  return {
    complete: rows.length - partial.length,
    total: rows.length,
    observed: rows.reduce((sum, r) => sum + r.observed, 0),
    evaluated: rows.reduce((sum, r) => sum + r.evaluated, 0),
    selected: rows.reduce((sum, r) => sum + r.selected, 0),
    partial,
  };
}

function Flag({ partial }: { partial: boolean }) {
  return partial ? (
    <span className="co-flag co-warn">
      <span className="dot" />
      Parziale
    </span>
  ) : (
    <span className="co-flag">
      <Icon name="check" />
      Completa
    </span>
  );
}

const tabs = [
  { label: 'Tutte', partial: null },
  { label: 'Complete', partial: false },
  { label: 'Parziali', partial: true },
];

export function Companies({ jobs, open }: Screen) {
  const [query, setQuery] = useState('');
  const [tier, setTier] = useState('');
  const [partial, setPartial] = useState<boolean | null>(null);
  const [order, setOrder] = useState('name');
  const search = useRef<HTMLInputElement>(null);

  function reset() {
    setQuery('');
    setTier('');
    setPartial(null);
    setOrder('name');
    search.current?.focus();
  }

  const term = query.trim().toLocaleLowerCase('it');
  const pool = companyRows(jobs).filter(
    (row) =>
      (!tier || row.tier === tier) &&
      [row.name, row.sector, row.provider].join(' ').toLocaleLowerCase('it').includes(term),
  );
  const rows = pool
    .filter((r) => partial === null || r.partial === partial)
    .sort((a, b) => {
      const byName = a.name.localeCompare(b.name, 'it');
      if (order === 'priority') return a.tier.localeCompare(b.tier) || byName;
      if (order === 'jobs') return b.listed.length - a.listed.length || byName;
      if (order === 'today') return b.selected - a.selected || byName;
      return byName;
    });

  return (
    <section className="co-wrap" aria-label="Aziende monitorate">
      <div className="co-title between">
        <div>
          <h1>Aziende</h1>
          <div className="context">
            <time dateTime="2026-12-19T09:05:00+01:00">
              <Icon name="clock" />
              19 dicembre · 09:05
            </time>
            {sources
              .filter((s) => s.partial)
              .map(({ name }) => (
                <button
                  key={name}
                  type="button"
                  className="flex status"
                  onClick={() => open({ kind: 'company', name })}
                >
                  <span className="dot" />
                  Copertura parziale per {name}
                  <Icon name="right" />
                </button>
              ))}
          </div>
        </div>
        <button type="button" className="btn black" onClick={() => open({ kind: 'monitor' })}>
          <Icon name="activity" />
          Monitoraggio
        </button>
      </div>

      <div className="panel">
        <div className="tabs" role="group" aria-label="Copertura">
          {tabs.map((tab) => (
            <button
              type="button"
              key={tab.label}
              aria-pressed={tab.partial === partial}
              onClick={() => setPartial(tab.partial)}
            >
              {tab.label}
              <span className="num">
                {pool.filter((r) => tab.partial === null || r.partial === tab.partial).length}
              </span>
            </button>
          ))}
        </div>
        <div className="co-tools">
          <label className="co-search">
            <Icon name="search" />
            <input
              ref={search}
              name="company_search"
              type="search"
              autoComplete="off"
              spellCheck={false}
              aria-label="Cerca azienda, settore o fonte"
              placeholder="Cerca azienda, settore o fonte…"
              value={query}
              onChange={(event) => setQuery(event.target.value)}
            />
          </label>
          <label className="co-select">
            <select
              aria-label="Filtra per priorità"
              name="company_priority"
              value={tier}
              onChange={(event) => setTier(event.target.value)}
            >
              <option value="">Tutte le priorità</option>
              <option value="A">Priorità alta</option>
              <option value="B">Priorità media</option>
            </select>
            <Icon name="down" />
          </label>
          <label className="co-select">
            <select
              aria-label="Ordina aziende"
              name="company_order"
              value={order}
              onChange={(event) => setOrder(event.target.value)}
            >
              <option value="name">Nome A–Z</option>
              <option value="priority">Priorità</option>
              <option value="jobs">Più posizioni</option>
              <option value="today">Più scelte oggi</option>
            </select>
            <Icon name="down" />
          </label>
          <button
            type="button"
            className="ico"
            aria-label="Ripristina vista aziende"
            title="Ripristina vista aziende"
            onClick={reset}
          >
            <Icon name="reset" />
          </button>
        </div>

        {rows.length === 0 ? (
          <div className="empty">
            <h2 role="status">Nessuna azienda trovata</h2>
            <p>Prova un altro nome o rimuovi i filtri.</p>
            <button type="button" className="btn" onClick={reset}>
              Azzera filtri
            </button>
          </div>
        ) : (
          <>
            <table className="co-table" aria-label="Aziende monitorate">
              <thead>
                <tr>
                  {['Azienda', 'Priorità', 'Copertura', 'Ultimo controllo', 'In elenco', 'Daily di oggi'].map(
                    (title) => (
                      <th scope="col" key={title}>
                        {title}
                      </th>
                    ),
                  )}
                  <th scope="col" aria-label="Dettaglio" />
                </tr>
              </thead>
              <tbody>
                {rows.map((row) => (
                  <tr key={row.name}>
                    <td className="co-name">
                      <button
                        type="button"
                        className="co-open"
                        onClick={() => open({ kind: 'company', name: row.name })}
                      >
                        <Logo name={row.name} />
                        <span className="co-summary">
                          <b translate="no">{row.name}</b>
                          <small>{row.sector}</small>
                        </span>
                      </button>
                    </td>
                    <td className="co-priority">
                      <span className="co-small">Priorità </span>
                      {priorities[row.tier]}
                    </td>
                    <td className="co-source">
                      <Flag partial={row.partial} />
                      <small>{row.provider}</small>
                    </td>
                    <td className="co-checked">Oggi, 09:05</td>
                    <td className="co-num">
                      <span className="co-small">In elenco </span>
                      {row.listed.length}
                    </td>
                    <td className="co-num co-daily">
                      <span className="co-small">Daily </span>
                      {row.selected}
                    </td>
                    <td className="co-end">
                      <Icon name="right" />
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            <div className="foot between">
              <span role="status">
                {rows.length} {rows.length === 1 ? 'azienda' : 'aziende'} su {sources.length}
              </span>
              <button type="button" className="link" onClick={() => open({ kind: 'daily' })}>
                Apri la Daily <Icon name="right" />
              </button>
            </div>
          </>
        )}
      </div>
      <p className="co-hint">
        “In elenco” conta le posizioni presenti in Opportunità. La Daily indica le selezioni di oggi, anche se
        hai già deciso.
      </p>
    </section>
  );
}

function Metric({ label, value }: { label: string; value: string | number }) {
  return (
    <div className="between data">
      <span>{label}</span>
      <b>{value}</b>
    </div>
  );
}

export function CompanyDrawer({ jobs, name, open, go }: Screen & { name: string }) {
  const company = companyRows(jobs).find((row) => row.name === name);
  if (!company)
    return (
      <Drawer
        title="Aziende"
        onClose={() => open(null)}
        footer={
          <button type="button" className="btn" onClick={() => go('companies')}>
            Vedi aziende
          </button>
        }
      >
        <h2>{name}</h2>
        <p>Questa azienda è fuori dal perimetro monitorato nella demo.</p>
      </Drawer>
    );

  return (
    <Drawer
      title="Aziende"
      onClose={() => open(null)}
      footer={
        <>
          <button type="button" className="btn" onClick={() => open({ kind: 'monitor' })}>
            Monitoraggio
          </button>
          {company.listed.length > 0 && (
            <button type="button" className="btn black" onClick={() => go('offers', 'company:' + name)}>
              Vedi opportunità
            </button>
          )}
        </>
      }
    >
      <div className="co-identity flex">
        <Logo name={name} />
        <div className="grow">
          <h2 translate="no">{name}</h2>
          <p>{company.sector}</p>
        </div>
      </div>
      <h3>Fonte monitorata</h3>
      <div className="between data">
        <span>{company.provider}</span>
        <Flag partial={company.partial} />
      </div>
      {company.partial && (
        <p className="co-alert">
          La fonte ha restituito solo una parte degli annunci. Le posizioni già raccolte restano consultabili.
          Un annuncio assente potrebbe essere ancora aperto.
        </p>
      )}
      <Metric label="Ultimo controllo" value="19 dic · 09:05" />
      <Metric label="Priorità" value={priorities[company.tier] + ' · Tier ' + company.tier} />
      <h3>Raccolta di oggi</h3>
      <Metric label="Annunci rilevati" value={company.observed} />
      <Metric label="Annunci valutati" value={company.evaluated} />
      <Metric label="Selezionati nella Daily" value={company.selected} />
      <h3>In elenco · {company.listed.length}</h3>
      {company.listed.length === 0 && <p>Nessuna posizione attualmente in elenco.</p>}
      {company.listed.map((j) => (
        <button key={j.id} type="button" className="mini" onClick={() => open({ kind: 'job', id: j.id })}>
          <span className="grow">
            <b>{j.title}</b>
            <small>
              {j.fit == null ? 'Fit non disponibile' : 'Fit ' + j.fit} ·{' '}
              {j.status === 'sent' && j.crm.stage ? j.crm.stage : labels[j.status]}
            </small>
          </span>
          <Icon name="right" />
        </button>
      ))}
    </Drawer>
  );
}

function Budget({ label, used, limit }: { label: string; used: number; limit: number }) {
  return (
    <>
      <Metric label={label} value={used.toLocaleString('it-IT') + ' / ' + limit.toLocaleString('it-IT')} />
      <div className="bar" aria-hidden="true">
        <i style={{ width: Math.min(100, (100 * used) / limit) + '%' }} />
      </div>
    </>
  );
}

export function MonitorDrawer({ jobs, open, go }: Screen) {
  const report = coverage(jobs);
  const completed = report.complete + ' su ' + report.total;

  return (
    <Drawer
      title="Monitoraggio"
      onClose={() => open(null)}
      footer={
        <>
          <button type="button" className="btn" onClick={() => go('companies')}>
            Vedi aziende
          </button>
          <button type="button" className="btn black" onClick={() => open({ kind: 'daily' })}>
            Apri la Daily
          </button>
        </>
      }
    >
      <h2>Raccolta del 19 dicembre</h2>
      <p>Dati demo aggiornati alle 09:05</p>
      <h3>Copertura</h3>
      <Metric label="Fonti complete" value={completed} />
      <Metric label="Aziende con copertura completa" value={completed} />
      {report.partial.map((name) => (
        <button
          key={name}
          type="button"
          className="mini co-issue"
          onClick={() => open({ kind: 'company', name })}
        >
          <Logo name={name} />
          <span className="grow">
            <b>{name} · fonte parziale</b>
            <small>Alcune posizioni potrebbero mancare.</small>
          </span>
          <Icon name="right" />
        </button>
      ))}
      <p className="co-explain">
        In questa simulazione ogni azienda ha una fonte. La copertura si riferisce ai soli portali monitorati.
      </p>
      <h3>Esito della raccolta</h3>
      <Metric label="Annunci rilevati" value={report.observed} />
      <Metric label="Esclusi dai filtri" value={report.observed - report.evaluated} />
      <Metric label="Annunci valutati" value={report.evaluated} />
      <Metric label="Selezionati nella Daily" value={report.selected} />
      <p className="co-explain">
        Tre annunci hanno richiesto una seconda lettura. Ciascuno è contato una sola volta.
      </p>
      <h3>Consumi simulati</h3>
      <Budget label="Scritture D1" used={1650} limit={8000} />
      <Budget label="Scritture KV" used={32} limit={120} />
      <Metric label="Residuo account" value="Non disponibile" />
      <Metric label="Quota ChatGPT" value="Non disponibile" />
      <p className="co-explain">
        Le barre mostrano il budget assegnato al ciclo. I limiti complessivi del piano non sono disponibili
        nella demo.
      </p>
    </Drawer>
  );
}
