import { useState } from 'react';
import { Drawer, Icon } from './ui';
import { Mini, AgendaList } from './lists';
import { coverage, CompanyDrawer, MonitorDrawer } from './Companies';
import { JobDrawer } from './Offers';
import { CrmDrawer } from './Crm';
import type { View } from './demo-session';
import { labels, type Panel, type Screen } from './types';

type Props = Screen & {
  editions: View['editions'];
  decisions: number;
  reset: () => void;
  local: boolean;
  preferences: (order: 'date' | 'fit', compact: boolean) => void;
};

export function Panels(s: Props) {
  const { open, overlay: o, jobs, go } = s;
  const [day, setDay] = useState(19);
  const [query, search] = useState('');
  const [confirm, ask] = useState(false);
  const close = () => open(null);
  if (!o) return null;
  if (o.kind === 'job' || o.kind === 'crm') {
    const j = jobs.find((j) => j.id === o.id);
    if (!j) return null;
    return o.kind === 'crm' || j.external ? <CrmDrawer {...s} job={j} /> : <JobDrawer {...s} job={j} />;
  }
  if (o.kind === 'company') return <CompanyDrawer {...s} name={o.name} />;
  if (o.kind === 'monitor') return <MonitorDrawer {...s} />;
  const stats = coverage(jobs);
  const button = (kind: Panel, title: string) => (
    <button className="btn" onClick={() => open({ kind })}>
      {title}
    </button>
  );
  const companyIssues = stats.partial.map((name) => (
    <button key={name} className="mini between" onClick={() => open({ kind: 'company', name })}>
      {name} · fonte parziale
      <Icon name="right" />
    </button>
  ));
  switch (o.kind) {
    case 'menu':
      return (
        <Drawer title="Altre funzioni" onClose={close}>
          {(
            [
              ['daily', 'Daily'],
              ['agenda', 'Agenda'],
              ['monitor', 'Monitoraggio'],
              ['stats', 'Statistiche'],
              ['alerts', 'Notifiche'],
              ['settings', 'Impostazioni'],
              ['demo', 'Opzioni demo'],
            ] as const
          ).map(([k, t]) => (
            <button className="mini between" key={k} onClick={() => open({ kind: k })}>
              {t}
              <Icon name="right" />
            </button>
          ))}
          <button className="mini between" onClick={() => go('archive')}>
            Archivio
            <Icon name="right" />
          </button>
        </Drawer>
      );
    case 'search': {
      const results = jobs.filter((j) =>
        [j.title, j.co, j.city, j.mode, j.crm.name]
          .join(' ')
          .toLocaleLowerCase('it-IT')
          .includes(query.trim().toLocaleLowerCase('it-IT')),
      );
      return (
        <Drawer title="Cerca" onClose={close}>
          <label htmlFor="globalSearch">Posizione, azienda, sede o recruiter</label>
          <input
            id="globalSearch"
            name="query"
            type="search"
            autoComplete="off"
            placeholder="Cerca nel tuo spazio…"
            value={query}
            onChange={(e) => search(e.target.value)}
          />
          <div className="result">
            {results.map((job) => (
              <Mini
                job={job}
                key={job.id}
                onClick={() => open({ kind: job.external ? 'crm' : 'job', id: job.id })}
              />
            ))}
            {!results.length && <p role="status">Nessun risultato. Prova con il nome dell’azienda.</p>}
          </div>
        </Drawer>
      );
    }
    case 'agenda':
      return (
        <Drawer
          title="Agenda"
          onClose={close}
          footer={
            <button className="btn black" onClick={() => go('crm', 'all')}>
              Scegli candidatura
            </button>
          }
        >
          <h2>Prossime attività</h2>
          <AgendaList {...s} />
          <div className="info">
            Per aggiungere un colloquio o un promemoria, scegli una candidatura e apri “Aggiungi attività”.
          </div>
        </Drawer>
      );
    case 'daily': {
      const daily = s.editions[day] ?? [];
      return (
        <Drawer
          title="Daily · dicembre 2026"
          onClose={close}
          footer={button('monitor', 'Controlla raccolta')}
        >
          <div className="tabs">
            {[19, 18, 17].map((n) => (
              <button key={n} aria-pressed={day === n} onClick={() => setDay(n)}>
                {n} dic
              </button>
            ))}
          </div>
          <div className="info">
            {day === 19
              ? 'Copertura parziale · ' +
                stats.complete +
                ' fonti su ' +
                stats.total +
                ' complete. Il controllo di Visa è incompleto.'
              : 'Copertura completa · 10 fonti su 10.'}
          </div>
          <h2>{daily.length} opportunità selezionate</h2>
          {daily.map((job) => (
            <Mini
              job={job}
              key={job.id}
              info={'Fit ' + job.fit + ' · ' + labels[job.status]}
              onClick={() => open({ kind: 'job', id: job.id })}
            />
          ))}
          <p className="hint">
            <small>Selezione del giorno scelto, con le tue decisioni aggiornate.</small>
          </p>
        </Drawer>
      );
    }
    case 'stats':
      return (
        <Drawer title="Statistiche" onClose={close} footer={button('monitor', 'Consumi e copertura')}>
          <h2>Ultimi sette giorni</h2>
          {[2, 5, 3, 6, 4, 4, stats.selected].map((n, i) => (
            <div key={i}>
              <div className="between data">
                {13 + i} dicembre <b>{n} selezioni</b>
              </div>
              <div className="bar">
                <i style={{ width: (n / 6) * 100 + '%' }} />
              </div>
            </div>
          ))}
          <h3>Risposte entro 30 giorni</h3>
          <b>4 su 10 · 40%</b>
          <p className="info">
            Campione storico simulato di dieci invii osservati per almeno 30 giorni. Le conferme automatiche
            sono escluse. Le azioni della demo non modificano questo campione.
          </p>
        </Drawer>
      );
    case 'alerts':
      return (
        <Drawer title="Notifiche" onClose={close} footer={button('daily', 'Apri la Daily')}>
          <h2>19 dicembre</h2>
          <p>La Daily delle 09:05 è parziale. Alcuni annunci potrebbero mancare.</p>
          {companyIssues}
          {jobs
            .filter((j) => j.status === 'changed')
            .map((job) => (
              <Mini key={job.id} job={job} onClick={() => open({ kind: 'job', id: job.id })} />
            ))}
        </Drawer>
      );
    case 'settings':
      return (
        <Drawer
          title="Impostazioni"
          onClose={close}
          footer={
            <button className="btn black" type="submit" form="prefs">
              Salva preferenze
            </button>
          }
        >
          <h2>Preferenze di lettura</h2>
          <form
            id="prefs"
            onSubmit={(e) => {
              e.preventDefault();
              const f = new FormData(e.currentTarget);
              s.preferences(f.get('order') === 'fit' ? 'fit' : 'date', f.get('density') === 'compact');
            }}
          >
            <label htmlFor="order">Ordine iniziale delle opportunità</label>
            <select id="order" name="order" defaultValue={s.order}>
              <option value="fit">Fit più alto</option>
              <option value="date">Più recenti</option>
            </select>
            <label htmlFor="density">Righe in Opportunità</label>
            <select id="density" name="density" defaultValue={s.compact ? 'compact' : 'full'}>
              <option value="full">Mostra le motivazioni</option>
              <option value="compact">Compatte, con motivazioni espandibili</option>
            </select>
          </form>
          <h3>Criteri del profilo demo</h3>
          {[
            ['Mercati mostrati', 'Milano, Roma'],
            ['Esperienza indicativa', '0–5 anni'],
            ['RAL non pubblicata', 'Inclusa'],
            ['Adattamento automatico', 'Disattivato'],
          ].map(([label, value]) => (
            <div className="between data" key={label}>
              {label}
              <b>{value}</b>
            </div>
          ))}
          <p className="info">
            I punteggi sono esempi fissi. Le preferenze di lettura si applicano a questo browser.
          </p>
          {button('demo', 'Dati demo e ripristino')}
        </Drawer>
      );
    case 'demo':
      return confirm ? (
        <Drawer
          title="Ripristina demo"
          onClose={close}
          footer={
            <>
              <button className="btn" onClick={close}>
                Annulla
              </button>
              <button className="btn black" onClick={s.reset}>
                Ripristina
              </button>
            </>
          }
        >
          <h2>Eliminare le modifiche locali?</h2>
          <p>Le decisioni e le note di prova inserite in questo browser andranno perse.</p>
        </Drawer>
      ) : (
        <Drawer
          title="Opzioni demo"
          onClose={close}
          footer={
            <button className="btn" onClick={() => ask(true)}>
              Ripristina demo
            </button>
          }
        >
          <h2>Job Watch · Dashboard V2</h2>
          <div className="between data">
            Archivio demo<b>{s.local ? 'Su questo dispositivo' : 'Temporaneo'}</b>
          </div>
          <div className="between data">
            Ricevute del simulatore<b>{s.decisions}</b>
          </div>
          <p className="hint">
            Una ricevuta per ogni salvataggio o invio registrato tramite la Daily e le sue opportunità. Le
            ricevute restano nello storico anche dopo un annullamento.
          </p>
          <p className="info">
            Posizioni, retribuzioni, nominativi e metriche sono esempi inventati. La data è fissata al 19
            dicembre 2026. Usa soltanto dati di prova.
          </p>
          <p>
            {s.local
              ? 'Il simulatore salva le modifiche in questo browser e le recupera alla riapertura.'
              : 'Lo spazio locale non è disponibile o contiene dati illeggibili. Le nuove modifiche durano fino alla chiusura o al ricaricamento della pagina.'}{' '}
            La demo non sincronizza le scelte con ChatGPT, altri dispositivi o portali aziendali.
          </p>
        </Drawer>
      );
  }
}
