# Contratto Dashboard e Chat · jw.dashboard/1

19 dicembre 2026 · [Dashboard V2](DASHBOARD_V2.md) · [Schemi TypeScript e Zod](../shared/dashboard-v2.ts) · [Client](../src/dashboard-v2/decision-client.ts) · [Simulatore SQLite](../tests/helpers/dashboard-v2-service.ts)

**Stato** — Contratto eseguibile con dati sintetici per un solo utente. Due client simulano la dashboard e la chat. React usa il client con un trasporto simulato persistente in IndexedDB. Il simulatore SQLite verifica separatamente lo schema backend. Nessun endpoint, account, collegamento ChatGPT o servizio remoto è attivo tramite questo modulo.

## Come si identifica un'opportunità

La [preview Python](https://github.com/giacodmr/job-watch-milano/blob/af24692b4f8eb44624bb7fc3334f697b93f5c8e2/jw_backend/daily.py) espone una sintesi e raggruppa le posizioni. Le mancano gli identificativi necessari per scrivere. Il [lettore esistente](../src/dashboard-v2/daily-preview.ts) resta in sola lettura.

La nuova proiezione parte dalla selezione congelata in `jw_selection`. Ordina per punteggio decrescente e poi per ID. Il client lega «salva la seconda» alla copia mostrata di quella specifica edizione. Il servizio riceve giorno, ID, revisione e versione personale. Il numero di riga rimane sul client. Se una futura vista filtra, raggruppa o riordina l'elenco, dovrà conservare la sequenza esatta presentata all'utente. Se manca quel riferimento, chiedere quale posizione intende.

- `day` identifica un'edizione in formato ISO. Solo un'edizione chiusa con fotografia verificabile e conteggio coerente può produrre una lista. Una lista vuota può essere completa o parziale. Un'edizione assente o ancora aperta genera un errore.
- `id` identifica l'opportunità tra edizioni. `revision` è la revisione selezionata quel giorno. Il servizio la confronta con la posizione corrente in `jw_item`. Per `changed` e `closed` conserva la scelta, oscura la valutazione e impedisce nuove decisioni su quella riga.
- `version` conta gli eventi di `jw_decision` per ID, comprese le revisioni precedenti. Richiede un registro in cui si aggiungono soltanto eventi. Un'eventuale cancellazione o compattazione richiederà un contatore persistente dedicato.
- La decisione è `open` senza eventi, `saved` dopo il salvataggio, `applied` dopo la registrazione di un invio e `handled` se esiste un evento CRM più avanzato. Le fasi dettagliate restano fuori da questa proiezione. La precedenza evita ambiguità fra eventi registrati nello stesso secondo.

## Quattro richieste

Ogni messaggio porta `contract: "jw.dashboard/1"`. Il trasporto determina canale e permessi. I comandi che dichiarano canale, proprietario o altri campi estranei vengono respinti.

| kind | Dati della richiesta | Risultato |
| --- | --- | --- |
| daily | day | Edizione, indicatore partial e righe con riferimenti, stato e sintesi |
| decide | day, id, revision, version, operation, action | Ricevuta con canale, azione, decisione e versione successiva. Il campo replayed segnala una ripetizione |
| receipt | operation | Ricevuta originale accessibile allo stesso canale |
| state | day, id | Revisione dell'edizione, stato dell'annuncio e scelta personale aggiornata |

Esempio sintetico di registrazione di una candidatura già inviata dall'utente.

```json
{
  "contract": "jw.dashboard/1",
  "kind": "decide",
  "day": "2026-12-19",
  "id": "B",
  "revision": "rev-B",
  "version": 1,
  "operation": "demo-20261219-002",
  "action": "record_application",
  "confirmed": true
}
```

`save` è ammesso da `open`. `record_application` è ammesso da `open` o `saved` e richiede conferma esplicita. Non invia candidature. Il campo booleano rappresenta la conferma raccolta dal client. Il servizio reale dovrà legarla all'azione e all'identità autenticata. “Scarta” e “Da candidare” rimangono nella demo. Associarle a `rejected` o `applied` altererebbe la storia della selezione.

Le righe espongono azienda, ruolo, località, compatibilità, motivazione, compenso testuale, seniority, ostacoli e crescita. I valori sconosciuti diventano null. Un OTE resta testo. La proiezione esclude i campi di link, documenti, evidenze e dati di contatto. I riferimenti tecnici vanno trattati come dati privati.

## Esiti e recupero

Per ogni intenzione il chiamante genera un identificativo univoco `operation` e conserva il comando originale. Il simulatore controlla l'appartenenza all'edizione, lo stato corrente e la versione prima di usare `jw_save`. Scrive evento, copia personale e ricevuta nella stessa transazione. Una ripetizione identica restituisce la ricevuta originale. Riutilizzare la chiave per un'azione diversa o da un altro canale produce `operation_conflict`.

| Esito del client | Comportamento previsto |
| --- | --- |
| confirmed | Ricevuta coerente e scelta verificata tramite rilettura. Mostrare separatamente un'eventuale chiusura dell'annuncio |
| superseded | L'operazione risulta registrata, ma esiste una decisione successiva. Mostrare quella aggiornata |
| rejected | Richiesta rifiutata. Per conflitti di versione o revisione ricaricare e lasciare decidere l'utente |
| unknown | Esito da verificare. Usare recover con il comando originale. Esegue soltanto letture e non conferma in assenza di prove |

Il protocollo distingue errori di formato e permessi (`invalid`, `forbidden`), disponibilità e integrità (`unavailable`, `not_found`, `inconsistent`), conflitti (`revision_conflict`, `version_conflict`, `operation_conflict`) e operazioni vietate (`closed`, `invalid_transition`). Una lettura Daily fallita non diventa una lista vuota.

## Collegamento alla demo React

Il [client della sessione](../src/dashboard-v2/demo-session.ts) legge daily, invia decide per Salva e per gli invii confermati delle posizioni Daily e rilegge state. Il [trasporto](../src/dashboard-v2/demo-service.ts) applica controlli su canale, edizione, versione e generazione. Il registro sintetico include informazioni locali aggiuntive per le schermate. Le azioni CRM, le candidature manuali, Da candidare, Scarta, il ripristino e le preferenze non simulano nuove API della PR 68.

Il lettore ora ammette una posizione riaperta con versione positiva per gestire l'annullamento locale senza riutilizzare versioni. La versione zero richiede sempre open. Nel simulatore il contatore include rettifiche locali e lo stato iniziale delle posizioni già salvate o inviate. Su SQLite resta il conteggio degli eventi reali dello schema di prova. Il comando in attesa viene archiviato nello stesso documento della ricevuta fino alla conferma. Al riavvio recover usa soltanto receipt e state. La rimozione del comando verificato avviene nel solo archivio locale.

## Prove e limiti

Base del contratto [ec3a86b](https://github.com/giacodmr/job-watch-milano/commit/ec3a86b752d4c88f9ec17046953b5bb133bcb578). Schema backend di riferimento [PR 68, af24692](https://github.com/giacodmr/job-watch-milano/tree/af24692b4f8eb44624bb7fc3334f697b93f5c8e2/jw_backend/migrations). Con Node 24.24.0 (serve il supporto serialize e deserialize di node:sqlite) e dipendenze del lockfile, i controlli si eseguono da `apps/web`.

```sh
npm run dashboard:test
npm run dashboard:build
npm run build
```

- 54 test superati, inclusi 4 sull’archivio, 7 sulla sessione, 3 sul riavvio, 8 sul [client](../tests/dashboard-v2-client.test.ts) e 7 di [integrazione](../tests/dashboard-v2-integration.test.ts). TypeScript strict e le due build Vite sono passati.
- La [fixture](../tests/helpers/dashboard-v2-fixture.sql) contiene 16 istruzioni delle migrazioni 0001, 0002 e 0009, compresi i trigger di congelamento e salvataggio. I sette casi di integrazione e i tre di riavvio sono stati ripetuti separatamente caricando tutte le 11 migrazioni in ordine al posto della fixture, con file verificati rispetto agli oggetti Git del commit indicato. Tutti superati. Ripetere il confronto quando cambia lo schema.
- [Riavvio SQLite](../tests/dashboard-v2-restart.test.ts) — La ricevuta è nella stessa base dell'evento, con riferimenti alla Daily e alla decisione. La prova chiude la connessione, ne apre una nuova da un'immagine serializzata e controlla risposta persa, recupero, conflitti, replay e rollback. Questa simulazione in memoria non verifica durabilità fisica, concorrenza distribuita o D1.
- La verifica riguarda soltanto la V2 e le build. Nessuna esecuzione di Worker, Wrangler, Miniflare, collector o task in questo passaggio.

## Prima dell'integrazione reale

1. Definire le transizioni personali che mancano nel contratto. Garantire atomicità sul datastore di destinazione. La transazione SQLite locale non dimostra tale proprietà su D1.
2. Definire un trasporto privato con identità verificata, permessi distinti, separazione dei canali e protezione degli identificativi. Preservare i vincoli del repository sulla conferma dei comandi operativi e sulla riconciliazione dei dati precedenti.
3. Collegare prima la lettura, poi “Salva” con riscontro dall'altro canale. Verificare che un errore lasci la decisione recuperabile. Servono un mandato separato e una verifica di costi e quote prima di usare risorse reali.
