import { useEffect, useRef, useState } from 'react';
import { Navigation, Top, names } from './Navigation';
import { Home } from './Home';
import { Offers } from './Offers';
import { Crm } from './Crm';
import { Companies } from './Companies';
import { Panels } from './Panels';
import { Drawer } from './ui';
import { externalJob } from './demo';
import type { Command } from './registry';
import { clearLegacy } from './storage';
import { connect, type Connection, type Undo, type View as SnapshotView } from './demo-session';
import { labels, type Page, type Screen, type Overlay, type Job } from './types';

const routes: Record<Page, string> = {
  home: 'home',
  offers: 'opportunita',
  archive: 'archivio',
  crm: 'candidature',
  companies: 'aziende',
};
function current() {
  const [slug, query] = location.hash.slice(1).split('?');
  const page = (Object.keys(routes) as Page[]).find((p) => routes[p] === slug) || 'home';
  return { page, filter: new URLSearchParams(query).get('vista') || '' };
}
function reference(job: Job) {
  return {
    id: job.id,
    revision: job.revision,
    version: job.version,
    operation: crypto.randomUUID(),
    channel: 'dashboard' as const,
  };
}

export default function App() {
  const [connection, set] = useState<Connection | null>(null);
  const [failed, fail] = useState(false);
  useEffect(() => {
    let active = true;
    let close: (() => void) | undefined;
    connect()
      .then((c) => {
        if (!active) return c.backend.close();
        close = c.backend.close;
        set(c);
      })
      .catch(() => {
        if (active) fail(true);
      });
    return () => {
      active = false;
      close?.();
    };
  }, []);
  if (failed)
    return (
      <main className="empty" role="alert">
        <h1>Archivio demo non disponibile</h1>
        <p>Chiudi le altre schede della demo e riapri la dashboard.</p>
        <button className="btn" onClick={() => location.reload()}>
          Riprova
        </button>
      </main>
    );
  if (!connection)
    return (
      <p className="empty" role="status">
        Apertura della demo…
      </p>
    );
  return <Dashboard {...connection} />;
}

function Dashboard({ backend, initial, local, recovery }: Connection) {
  const [{ page, filter }, route] = useState(current);
  const [epoch, remount] = useState(0);
  const [snapshot, store] = useState(initial);
  const { data } = snapshot;
  const busy = useRef(false);
  const [saving, setSaving] = useState(false);
  const { order, compact, registry, read } = data;
  const { jobs } = registry;
  const [overlay, setOverlay] = useState<Overlay>(null);
  const [pending, confirm] = useState<Job | null>(null);
  const [notice, announce] = useState<{ message: string; undo?: Undo } | null>(
    recovery.length
      ? {
          message: recovery.includes('unknown')
            ? 'Una modifica resta da verificare. Ricarica la pagina.'
            : 'Stato aggiornato dopo la riapertura',
        }
      : null,
  );
  const pageRef = useRef<HTMLDivElement>(null);
  const focusPage = () => {
    window.scrollTo(0, 0);
    pageRef.current?.focus({ preventScroll: true });
  };
  // Never overwrite an open editor with another tab's version.
  useEffect(() => {
    if (overlay || pending || !local) return;
    let active = true;
    function refresh() {
      if (busy.current) return;
      backend
        .read()
        .then((latest) => {
          if (
            active &&
            !busy.current &&
            (latest.generation !== snapshot.generation || latest.serial > snapshot.serial)
          ) {
            store(latest);
            announce({ message: 'Modifiche aggiornate da un’altra scheda' });
          }
        })
        .catch(() => {
          if (active) announce({ message: 'Archivio non disponibile. Ricarica la pagina.' });
        });
    }
    window.addEventListener('focus', refresh);
    return () => {
      active = false;
      window.removeEventListener('focus', refresh);
    };
  }, [backend, local, snapshot, overlay, pending]);

  async function commit(change: () => Promise<unknown>, done: (view: SnapshotView) => void) {
    if (busy.current) return;
    busy.current = true;
    setSaving(true);
    try {
      const result = await change();
      const latest = await backend.read();
      store(latest);
      if (result === 'unknown' || result === 'superseded' || result === 'rejected') {
        confirm(null);
        setOverlay(null);
        announce({
          message:
            result === 'unknown'
              ? 'Esito da verificare. Ricarica la pagina prima di riprovare.'
              : 'La posizione è cambiata. Verifica lo stato aggiornato.',
        });
      } else done(latest);
    } catch {
      let message = 'Salvataggio non verificato. Ricarica la pagina prima di riprovare.';
      try {
        const latest = await backend.read();
        if (latest.generation !== snapshot.generation || latest.serial !== snapshot.serial) {
          store(latest);
          message = 'Archivio aggiornato. Controlla la modifica prima di riprovare.';
        }
      } catch {
        /* Keep the last readable view. */
      }
      setOverlay(null);
      confirm(null);
      announce({ message });
    } finally {
      busy.current = false;
      setSaving(false);
    }
  }
  const open: Screen['open'] = (next) => {
    setOverlay(next);
    if (next?.kind === 'alerts' && !read)
      void commit(
        () => backend.preferences(snapshot, { read: true }),
        () => {},
      );
  };
  const go: Screen['go'] = (page, filter = '') => {
    setOverlay(null);
    confirm(null);
    const hash = '#' + routes[page] + (filter ? '?' + new URLSearchParams({ vista: filter }) : '');
    if (location.hash !== hash) history.pushState(null, '', hash);
    route({ page, filter });
    remount((n) => n + 1);
    focusPage();
  };
  useEffect(() => {
    document.title = names[page] + ' · Job Watch demo';
  }, [page]);
  useEffect(() => {
    const back = () => {
      route(current());
      remount((n) => n + 1);
      setOverlay(null);
      confirm(null);
      focusPage();
    };
    const search = (e: KeyboardEvent) => {
      if (
        (e.metaKey || e.ctrlKey) &&
        e.key.toLowerCase() === 'k' &&
        !document.querySelector('dialog[open]')
      ) {
        e.preventDefault();
        setOverlay({ kind: 'search' });
      }
    };
    window.addEventListener('keydown', search);
    window.addEventListener('popstate', back);
    return () => {
      window.removeEventListener('keydown', search);
      window.removeEventListener('popstate', back);
    };
  }, []);
  useEffect(() => {
    if (!notice) return;
    const timer = window.setTimeout(() => announce(null), 6000);
    return () => window.clearTimeout(timer);
  }, [notice]);

  function run(cmd: Command, confirmed = false) {
    const before = jobs.find((j) => j.id === cmd.id);
    void commit(
      () => backend.execute(snapshot, cmd, confirmed),
      (latest) => {
        confirm(null);
        const job = latest.data.registry.jobs.find((j) => j.id === cmd.id);
        if (!job || job.version !== cmd.version + 1 || latest.generation !== snapshot.generation) {
          setOverlay(null);
          announce({ message: 'Stato aggiornato. Verifica la posizione.' });
          return;
        }
        if (page === 'crm' && (cmd.kind === 'add' || before?.status !== job.status)) go('crm', job.status);
        if (cmd.kind === 'decide' && before) {
          setOverlay(null);
          announce({
            message:
              job.status === 'sent' ? 'Invio registrato nella demo' : job.co + ' · ' + labels[job.status],
            undo: { before, operation: cmd.operation, generation: snapshot.generation },
          });
        } else {
          announce(null);
          setOverlay({ kind: 'crm', id: job.id });
        }
      },
    );
  }
  const screen: Screen = {
    jobs,
    page,
    filter,
    overlay,
    go,
    open,
    compact,
    order,
    decide: (j, status) =>
      status === 'sent' ? confirm(j) : run({ ...reference(j), kind: 'decide', status }),
    edit: (j, data, status) => run({ ...reference(j), kind: 'edit', data, status }),
    add: (title, co, city, data, status) => {
      const job = externalJob(title, co, city, data, status);
      run({ ...reference(job), kind: 'add', job });
    },
    toggleDensity: () =>
      void commit(
        () => backend.preferences(snapshot, { compact: !compact }),
        () => {},
      ),
  };
  const View = page === 'home' ? Home : page === 'crm' ? Crm : page === 'companies' ? Companies : Offers;
  return (
    <>
      <a
        className="skip"
        href="#page"
        onClick={(e) => {
          e.preventDefault();
          focusPage();
        }}
      >
        Vai al contenuto
      </a>
      <Navigation {...screen} />
      <main>
        <div id="page" aria-busy={saving} ref={pageRef} tabIndex={-1}>
          <Top {...screen} read={read} local={local} />
          {!local && (
            <p role="status" className="info">
              Salvataggio locale non disponibile. Le nuove modifiche sono temporanee.
            </p>
          )}
          <View key={epoch} {...screen} />
        </div>
      </main>
      {pending ? (
        <Drawer
          title="Registra candidatura"
          onClose={() => confirm(null)}
          footer={
            <>
              <button className="btn" onClick={() => confirm(null)}>
                Annulla
              </button>
              <button
                className="btn black"
                disabled={saving}
                onClick={() => run({ ...reference(pending), kind: 'decide', status: 'sent' }, true)}
              >
                Conferma invio
              </button>
            </>
          }
        >
          <h2>{pending.title}</h2>
          <p>{pending.co}</p>
          <p className="info">
            Hai già inviato la candidatura? Questa azione registra l’invio nella demo. Nessun dato verrà
            inviato all’azienda.
          </p>
        </Drawer>
      ) : (
        overlay && (
          <Panels
            key={JSON.stringify(overlay)}
            {...screen}
            local={local}
            editions={snapshot.editions}
            decisions={snapshot.receipts.length}
            reset={() =>
              void commit(
                () => backend.reset(snapshot),
                () => {
                  if (local) clearLegacy();
                  go('home');
                  announce({ message: 'Demo ripristinata' });
                },
              )
            }
            preferences={(order, compact) =>
              void commit(
                () => backend.preferences(snapshot, { order, compact }),
                () => {
                  open(null);
                  announce({ message: 'Preferenze aggiornate' });
                },
              )
            }
          />
        )
      )}
      <div id="toast" className={notice ? 'show' : ''} role="status" aria-live="polite">
        {notice?.message}
        {notice?.undo && (
          <button
            onClick={() => {
              void commit(
                () => backend.undo(snapshot, notice.undo!),
                () => announce({ message: 'Modifica annullata' }),
              );
            }}
          >
            Annulla
          </button>
        )}
      </div>
    </>
  );
}
