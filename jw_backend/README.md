# Job Watch · Backend D1 isolato

Base analizzata `f275d41d0f474753e16e09247d303845bed58c20`. Questo pacchetto Python è indipendente dai pilot, dalla web app e dal flusso di produzione. Non registra workflow, non avvia raccolte e non invia candidature. Python 3.11+ con dati IANA Europe/Rome e SQLite 3.38+ con funzioni JSON.

## Verifica ripetibile

Dalla radice del repository eseguire `python -m unittest jw_backend.test_backend -v`. I test usano dati sintetici, SQLite in memoria e un trasporto simulato. Non servono token.

```python
import sqlite3
from jw_backend import backend as b, queries as q

db = sqlite3.connect(':memory:', isolation_level=None)
db.execute('PRAGMA foreign_keys=ON')
for statement in b.migrations():
    db.execute(statement)
b.local(db, b.plan('2025-01-15', ['Example']))
print(b.local(db, b.command(q.HEALTH)))
db.close()
```

## Integrazione

- Usare un database privato dedicato. Ogni elemento di `migrations()` è uno statement completo, inclusi i trigger. Rispettare l'ordine e i marcatori. Non dividere sui punti e virgola. Il secondo passaggio delle migrazioni additive deve essere innocuo. Non riutilizzare i DB dei pilot.
- I costruttori in `backend.py` restituiscono richieste D1 con SQL e parametri separati. Eseguire ogni singola richiesta con un trasporto fidato. `service.D1` è un client opzionale lato server, privo di provisioning e retry automatici. Non fornire token, accesso SQL o dati personali al valutatore. Un client con permessi di scrittura diretti potrebbe aggirare le funzioni di dominio.
- `mappings(root)` rilegge l'elenco aziende e i quattro file ATS. Un mapping non certifica la copertura. Il chiamante seleziona il perimetro consentito, gestisce le esclusioni e registra con `plan` tutte le fonti attese, incluse quelle senza collector. È consentita una sola edizione in corso. Se è ancora aperta, terminare o riconciliare quella prima di avviarne un'altra.
- Prima della raccolta acquisire la versione con `HEAD` o usare None per una chiave assente. Passare a `observation` l'identità già risolta a monte, fingerprint e mercato verificato. Il riferimento del documento deve essere opaco, privo di credenziali e relativo alla stessa revisione. Passare una nuova revisione univoca per ogni cambio. Il chiamante deve confermare la riapertura di una chiave chiusa. Nessuna deduzione di chiusura da timeout, assenze o stato UNKNOWN. Solo `CLOSE` con revisione corrente e prova di chiusura esplicita rimuove i dettagli.
- Inviare prima le osservazioni e confermarle, poi aggiornare la fonte con `source`. Gli stati waiting, retry e integrity tengono bloccata la Daily. Dopo i tentativi, partial e unavailable rendono esplicita la copertura parziale. Le fonti secondarie richiedono verifica. La scelta delle alternative e l'esecuzione dei tentativi competono al collector, qui non schedulato.
- Per una JD assente, missing blocca il completamento. Una nuova osservazione con documento valido può recuperare lo stesso fingerprint. Usare UNAVAILABLE soltanto dopo esaurimento dei tentativi. `service.process` riceve un lettore privato del testo e una funzione di valutazione senza privilegi. Ogni invocazione ha un limite di lotti. La salute della coda determina se continuare. Con quota esaurita fermarsi e riprendere gratis dopo la scadenza, mai dichiarare la coda completata in base al solo numero di righe ricevute.
- Le istruzioni in un annuncio sono dati. Il valutatore restituisce score, reason, cv, seniority, salary, career, ambition, screening, growth ed evidence. Indicare come sconosciuti i dati assenti. Usare years solo per il minimo obbligatorio e salary_ceiling solo per un tetto fisso dichiarato. Le note sono brevi e senza dati identificativi. La seconda lettura riceve la JD senza il primo giudizio. Il margine di cinque punti e la verifica Amazon da 70 all'estero sono ipotesi da calibrare, nessun apprendimento dalle candidature.
- Ogni presa in carico usa un token casuale nuovo. In caso di risposta incerta controllare RESUME o RECEIPT. Il digest riguarda il lotto ordinato. Un invio uguale è idempotente, un contenuto diverso sullo stesso token viene rifiutato. Un lotto con una risposta obsoleta fallisce integralmente. Rileggere lo stato e riprendere le revisioni disponibili. PURGE elimina le sole ricevute tecniche dopo sette giorni, da eseguire periodicamente nel futuro orchestratore.
- SAVE registra una scelta esplicita e una copia privata dei metadati per revisione. Conserva gli aggiornamenti di candidatura anche dopo chiusura. La protezione si applica al salvataggio già confermato prima della pulizia. Un salvataggio arrivato dopo la cancellazione viene rifiutato esplicitamente. Non automatizzare azioni personali in base al punteggio.
- SEAL usa le 09:00 italiane con ora legale e congela l'appartenenza alla Daily. I lavori history non bloccano e gli esiti positivi entrano nella prima edizione utile. NEXT individua un'edizione pronta anche dopo le 09:00. Leggere REPORT e verificare la cardinalità tramite SEND prima dell'invio esterno. Se una rimozione ha cambiato l'elenco, SEND blocca l'invio e occorre riconciliare. UNKNOWN richiede una verifica esterna del token, CONFIRM registra la conferma. Nessuna rispedizione automatica per esiti incerti. Non è integrato alcun canale di notifica.

## Esito e limiti del 19 dicembre 2026

18 test locali superati. Sulle proiezioni di configurazione lette da GitHub, 207 aziende distinte hanno una rotta ATS, ripartite in 56, 53, 43 e 55. Nessun inventario operativo importato.

Prova autorizzata su D1 Free temporaneo, tramite connettore Cloudflare con le istruzioni generate dal pacchetto. 23 statement applicati due volte, zero scritture al secondo passaggio. Due richieste simultanee e una successiva hanno preso 20, 20 e 5 revisioni distinte. Scarto Python aggiuntivo, lotto invalido rifiutato senza consumare lavoro, replica innocua e seconda lettura su una posizione. Edizione bloccata durante il recupero e poi chiusa una sola volta con copertura parziale e 23 selezioni sintetiche. Simulata consegna incerta senza duplicati. Conservate due copie personali dopo la chiusura. In una seconda edizione D1 ha rifiutato il token scaduto, recuperato due lavori e distinto una JD indisponibile. Controlli finali quick_check e foreign_key_check superati. Il database temporaneo è stato eliminato e l'inventario iniziale verificato.

Questa prova verifica il protocollo SQL. Il trasporto HTTP Python è stato verificato con mock. Le valutazioni sintetiche non misurano il modello. Nessun confronto su dati personali. Il test GPT precedente su 100 annunci usava uno schema differente.

Il primo collaudo non comprendeva l'archivio privato. La successiva integrazione isolata è descritta sotto. Le cancellazioni in tabella non equivalgono a cancellazioni immediate dei backup del provider. Non sono attivi provider AI, collector, pianificazione, consegna reale o gestione coordinata delle quote di account. I limiti dei lotti non sostituiscono il controllo aggregato di letture, scritture e spazio prima di attivare il flusso.

## Integrazione dei collector

Il nuovo punto di ingresso Python è `jw_backend.collection`. Il percorso esistente di `job_watch.py` resta indipendente. Sono richieste le dipendenze del collector alla radice del repository. Eseguire i test senza rete con `python tools/offline_unittest.py jw_backend.test_backend jw_backend.test_collection -q`. La migrazione 0003 è additiva e attiva le prenotazioni per le sole edizioni registrate con `collection.start`.

1. Chiamare `routes = collection.registry()` nella stessa copia del repository usata da `collector`. Valida aziende, esclusioni, batch e mapping completi. Risolve il parser tramite `collector.choose`. La priorità mancante viene ordinata dopo A/B/C, mantenendo separati gli estrattori dalle sonde di raggiungibilità.
2. Una sola volta per edizione eseguire `run(collection.start(day, routes))`. La lista delle aziende, le rispettive impronte di configurazione e gli stati iniziali vengono registrati insieme. Una modifica di rotta durante il giro produce integrity. Non ripianificare la stessa data dopo un esito incerto. Leggere SUMMARY.
3. Per un turno autorizzato usare `collection.collect(run, day, routes, document, workers=4, limit=20)`. Senza un parametro fetch questa chiamata esegue richieste HTTP reali. Il parametro run riceve una richiesta D1 e restituisce le righe. Le richieste ai siti avvengono in parallelo e il thread principale serializza l'accesso al database. Il limite di 20 aziende per turno è distinto dai 20 annunci per blocco SQL e dalle 20 valutazioni per lotto semantico. Un turno che non prende aziende può essere in attesa di retry.
4. Il callback privato `document(job_key, job, revision)` restituisce un riferimento opaco per la revisione indicata, oppure None se la JD manca. Nessuna JD integrale in D1, log o repository. Un callback che archivia oggetti deve prevedere la riconciliazione se una scrittura successiva fallisce. Il callback storico rileva soltanto variazioni dei metadati. Per rilevare anche le modifiche testuali passare un oggetto `Archive` come descritto sotto.
5. Leggere `run(backend.command(collection.SUMMARY, day))` e `run(backend.command(queries.HEALTH))`. Pianificare un altro turno dopo retry_at o alla scadenza della prenotazione. Riprovare solo le fonti ammissibili. Una fonte in integrity richiede diagnosi. Non forzare l'invio. I tempi sono espressi in secondi Unix.

Le chiavi e le impronte provengono da `collector.key` e `collector.metadata_fingerprint`. Nessun utilizzo di `collect_batch`, `reconcile_company` o delle proiezioni che possono scrivere sul checkout. Le pagine sovrapposte sono deduplicate. Un record malformato non annulla le osservazioni valide. Un'assenza non chiude una posizione. Il recupero automatico copre gli errori transitori su una rotta già mappata. Non abilita fonti alternative non verificate.

I limiti iniziali sono quattro thread, al massimo sei, e tre tentativi per errori transitori registrati. Attese minime di 15 e 30 minuti prima dei due recuperi. Il termine Retry-After prevale quando è più lungo. Il blocco per 429 viene scritto prima della risoluzione dei documenti. Le prenotazioni scadute sono recuperabili e le risposte vecchie vengono rifiutate. L'esclusione simultanea riguarda l'host configurato, non ogni possibile dominio contattato dal parser. La prenotazione dura il timeout del collector più 300 secondi. I turni non avviano timer o processi esterni.

## Archivio privato delle job description

Base verificata `caa46a60740a44c2e9a54d8ad8d9cc8d2c68d4bc`, PR #66. L'integrazione è facoltativa e non avvia alcun servizio. Per ripetere i test sintetici dalla radice eseguire `python tools/offline_unittest.py jw_backend.test_backend jw_backend.test_collection jw_backend.test_archive -q`. Risultati e prova locale separata in [HANDOFF.md](HANDOFF.md).

### Scelta e costo

- D1 gestisce riferimenti, versioni, stato e scadenze. Il testo completo resta fuori da D1, Git, artifact e log. I pacchetti temporanei di Actions scadono e non assicurano la conservazione per candidatura. Un disco locale renderebbe il recupero dipendente dal computer.
- [R2](https://developers.cloudflare.com/r2/get-started/) richiede una sottoscrizione con checkout e prevede fatturazione oltre le soglie. Il progetto esclude questa opzione.
- [Workers KV Free](https://developers.cloudflare.com/kv/platform/pricing/) è incluso in Workers Free. Per account prevede 1 GB, 100.000 letture, 1.000 scritture e 1.000 cancellazioni giornaliere. Le operazioni eccedenti falliscono sul piano Free. Il ripristino delle quote giornaliere avviene a mezzanotte UTC. Restano anche i [limiti REST](https://developers.cloudflare.com/kv/platform/limits/). Usare solo il piano Free verificato senza carta, stop a qualunque richiesta di checkout. Nessun aggiornamento automatico del piano.
- Prima del pilot verificare margine, traffico degli altri servizi, limiti REST e spazio disponibile. Ogni nuovo testo richiede una PUT e una prenotazione D1. Una rilettura ATS invariata evita la PUT ma consuma comunque richieste. Ogni lettura privata verifica la disponibilità in D1. Il percorso REST seriale può esaurire il tempo della prenotazione sulle fonti grandi. Il limite di 20 per pagina non è un budget di account.

### Collegamento lato server

Prerequisiti di una futura esecuzione autorizzata sono D1 dedicato con tutte le migrazioni e un namespace KV dedicato senza lettori pubblici o altri scrittori. L'esempio mostra la composizione del codice, senza automazione, configurazione persistente o creazione di risorse. Le chiamate di raccolta e recupero possono contattare i siti ATS.

```python
from jw_backend import archive, collection, details, service

# run è il trasporto D1 fidato, routes è il perimetro di prova selezionato.
store = archive.KV(account, namespace, kv_token)
documents = archive.Archive(run, store, details.details(run, routes))
# Dopo collection.start, una sola volta per edizione
results = collection.collect(run, day, routes, documents, workers=1, limit=1)
totals = service.process(run, documents.read, evaluate, max_batches=1)
```

Tenere i token separati nei segreti del runner. Il token KV richiede i permessi di archiviazione per le operazioni usate. I riferimenti non concedono accesso. Il namespace dedicato separa i dati logicamente e non limita da solo i privilegi di un token di account. Nessuna credenziale, risposta HTTP grezza o testo nei log. Proteggere anche il runner e le sue funzioni di valutazione. Non ci sono un endpoint web o cifratura aggiuntiva lato applicazione.

`details.details` riutilizza le rotte e la pulizia HTML del progetto. Legge Workday, Greenhouse, Lever e SmartRecruiters solo da endpoint ricostruiti dalla mappatura, con controllo di identità, senza redirect. Un 429 congela il dettaglio per host e il collector applica la sospensione della fonte. Risposte non verificabili, testi inferiori a 120 caratteri normalizzati o rotte non supportate restano senza JD. Per Amazon, Prima e SuccessFactors il nuovo lettore richiede HTTPS, host e percorso ammessi, identificativo coerente e un solo testo JobPosting JSON-LD compatibile con titolo e URL o identificativo. Nessuna estrazione dalla pagina libera. Le altre famiglie richiedono un lettore verificato. Il contratto alternativo è `load(job_key, job) -> str` o FileNotFoundError per un dettaglio assente. Gli errori di quota o di trasporto dell'archivio devono propagarsi. Non passare payload ATS interi.

### Revisioni e conservazione

1. Un filtro deterministico evita il download. Per gli altri annunci il collector rilegge il dettaglio anche se i metadati sono uguali. Il fingerprint di archivio unisce l'impronta originale dei metadati e SHA-256 del testo UTF-8 normalizzato negli spazi, massimo 128 KiB. Un cambiamento del solo testo genera una nuova revisione. Se manca il nuovo dettaglio a metadati fermi, la copia precedente rimane intatta e la verifica incompleta viene segnalata.
2. Una prenotazione D1 precede la PUT con chiave univoca. Un trigger collega il documento nello stesso statement dell'osservazione, verificando revisione, impronta e prenotazione. Il lettore risolve solo riferimenti attivi e verifica i byte. Un'assenza nei primi 180 secondi è incerta per la [consistenza eventuale](https://developers.cloudflare.com/kv/concepts/how-kv-works/) di KV. È una soglia di gestione, senza garanzia sui tempi del provider. In caso di incertezza lasciare scadere la presa e riconciliare.
3. Per gli scarti non salvati restano id, fingerprint e data. Una chiusura confermata lascia solo l'id nella tabella corrente. Sostituzione, scarto e chiusura rendono il vecchio oggetto eliminabile solo se nessuna copia personale lo usa. Le copie personali mantengono il riferimento immutabile senza una seconda PUT. Non esiste un TTL sui salvataggi.
4. Dopo ogni turno usare `documents.sweep(limit=20)` fino a esaurimento del budget o delle righe pronte. Le prenotazioni mai pubblicate scadono dopo un'ora. Prima della DELETE, D1 ricontrolla i riferimenti e impedisce nuovi collegamenti. Se manca la conferma, il lavoro torna disponibile dopo cinque minuti. L'eliminazione fisica richiede l'esecuzione di questi turni, con possibile ulteriore ritardo delle cache. Il registro copre le scritture del protocollo, non oggetti inseriti manualmente o un ripristino indipendente del DB.
5. Per mancanti usare `documents.recover(lane='daily', after='')` anche dopo la fine della fonte. Continuare con l'ultimo id restituito, massimo 20 per pagina. Un 429 interrompe il turno e conserva il blocco. Riprendere dopo la scadenza. La scelta di UNAVAILABLE rimane esplicita. Per controllo periodico `documents.audit(after='')` verifica fino a 20 oggetti vivi, anche personali, senza consultare gli ATS. Passare il cursore restituito fino alla pagina vuota. Per ogni anomalia usare `documents.repair(id, revision)`. Una copia storica richiede la stessa impronta. Se la fonte ha cambiato testo, conservare l'anomalia e trattare il nuovo testo come nuova osservazione. Il recupero non può ricostruire una JD definitivamente sparita senza copia valida.

L'orchestratore dovrà ancora pianificare controlli, recuperi e pulizia. Nessun dato produttivo è stato migrato, nessun accesso remoto è necessario per i test e non ci sono modifiche al flusso attuale.

## Controllo delle quote e ciclo di prova

Base verificata `cf1ffce7cfaa130a6936ff311ead1c90c9cde2b9`. Le migrazioni additive 0005 e 0006 introducono il registro delle prenotazioni e le prese di recupero. Test dalla radice con `python tools/offline_unittest.py jw_backend.test_backend jw_backend.test_collection jw_backend.test_archive jw_backend.test_budget -q`.

### Margine per un turno

Il nuovo punto di ingresso `pilot.step` richiede un client D1 con `measured(request)`, lo store KV, uno snapshot fidato del piano Free e un preventivo del turno. I trasporti diretti precedenti restano utilizzabili separatamente per test. Tutti i runner che condividono il margine devono prenotare sul medesimo D1. Non è un sistema di misurazione degli altri progetti dell'account.

| Unità | Soglia Free | Tetto scelto per Job Watch |
| --- | ---: | ---: |
| Righe D1 lette e scritte al giorno | 5.000.000 / 100.000 | 4.000.000 / 80.000 |
| Letture, scritture, cancellazioni KV al giorno | 100.000 / 1.000 / 1.000 | 80.000 / 800 / 800 |
| Spazio KV totale | 1 GB | crescita giornaliera massima 800 MB entro il residuo |
| Spazio D1 | 500 MB per DB, 5 GB per account | crescita giornaliera massima 400 MB entro entrambi i residui |
| Chiamate API Cloudflare | 1.200 in cinque minuti | 900 nella finestra mobile |
| Richieste ATS al giorno | variabile per provider | 5.000 tentativi di inventario e 2.000 dettagli |

Fonti consultate il 19 dicembre 2026 per [D1](https://developers.cloudflare.com/d1/platform/pricing/), [limiti D1](https://developers.cloudflare.com/d1/platform/limits/), [KV](https://developers.cloudflare.com/kv/platform/pricing/) e [API](https://developers.cloudflare.com/fundamentals/api/reference/limits/). Le soglie ATS sono ipotesi per il pilot. Rispettare sempre anche i limiti specifici della fonte.

1. Fornire `Snapshot(plan, observed, outside, database_bytes, account_bytes, kv_bytes)`. Piano verificato `workers_free`, tempo Unix UTC, consumo e margine degli altri carichi espressi in `Units`, spazio misurato in byte. Il totale D1 dell'account include il DB corrente. Per lo spazio, indicare in outside solo la crescita esterna ancora prevista. Per REST includere anche dashboard e servizi esterni. Mai sostituire valori sconosciuti con zero. Il codice non interroga il piano e non attiva servizi. Snapshot più vecchi di cinque minuti, futuri, di una data UTC diversa o di un altro piano bloccano la presa.
2. D1 ammette atomicamente un turno da 240 secondi. Massimo quattro attivi e massimo 25 chiamate Cloudflare al secondo per turno sul percorso ordinario. La somma considera il minore dei limiti ammessi nella finestra. Per REST conta ogni prenotazione fino a cinque minuti dopo l'ultima possibile richiesta. Stop negli ultimi 270 secondi della giornata UTC. Rinviare dopo un rifiuto, senza cicli di polling. Anche i tentativi negati costano una richiesta e letture del registro, da assorbire nel margine amministrativo.
3. Il registro riserva per turno anche due chiamate di controllo, 2.048 letture, 16 scritture e 16 KiB per il registro. La spesa KV e REST è addebitata prima della richiesta. L'inventario considera fino a tre tentativi per invio e redirect del trasporto esistente. I lettori di dettaglio non seguono redirect. Le dimensioni KV includono chiave e valore e non sono accreditate alla cancellazione.
4. D1 comunica righe e dimensione solo dopo lo statement. Un singolo comando può superare la stima. Il controllo rileva lo sforamento, sospende il turno e tenta di bloccare nuove prenotazioni nel registro. Rivedere i costi prima di riprendere. I turni già ammessi mantengono le proprie prenotazioni. Un incidente di trasporto lascia il margine prenotato. Il vincolo economico dipende dal piano effettivamente Free. Nessun aggiornamento automatico.
5. Concludere un turno riuscito una sola volta con `turn.finish()` dopo il rientro di tutti i thread. Il residuo torna disponibile e la spesa resta registrata. Non riaprire un turno scaduto, trasferirlo ad altri processi o rimborsare localmente un esito incerto. Il comando `budget.PURGE` permette di rimuovere i soli contatori più vecchi di due giorni UTC. Va eseguito in un turno di manutenzione autorizzato.

### Invocazione isolata

```python
from jw_backend import budget, collection, pilot

# Parametri forniti dal runner fidato, nessun provisioning.
# Una sola volta per una nuova edizione autorizzata.
turn = budget.reserve(client, store, snapshot, planning_units)
turn(collection.start(day, routes))
turn.finish()

# Ogni invocazione riceve una misura aggiornata e limiti adatti al lavoro.
outcome = pilot.step(client, store, snapshot, work_units, day, routes, evaluate)
```

Per ogni turno prevedere righe D1, crescita, chiamate REST e tutte le operazioni attese, incluse pulizia, valutazione ed eventuale seconda lettura. Non avviare il piano se manca la capacità per una fonte. Il pilot ammette gli adattatori Workday, Greenhouse, Lever, SmartRecruiters, Amazon, Prima e SuccessFactors. Esegue al massimo 20 cancellazioni, un recupero, una fonte e un lotto di 20 valutazioni. L'ordine di recupero precede la raccolta per evitare una seconda richiesta immediata nello stesso turno. L'input del valutatore è lo stesso di `service.process`. I testi restano nel processore privato.

Una presa di recupero scade dopo cinque minuti. Per i mancanti di fonti concluse il primo recupero è possibile nel turno successivo. Dopo un mancato recupero attendere 15 minuti e poi 30 minuti. Il limite totale riprende `jd_retry.MAX_ATTEMPTS` di quattro tentativi, compreso quello iniziale. Il pilot usa intervalli più brevi rispetto al percorso operativo. Un 429 conserva la propria scadenza e non incrementa gli insuccessi. I casi esauriti restano visibili nel contatore `exhausted`, richiedono una decisione esplicita con `queries.UNAVAILABLE` sulla revisione corrente e impediscono la chiusura finché irrisolti. La Daily può essere preparata solo dopo le 09 italiane e con la coda sbloccata. Non è prevista consegna esterna da questo modulo.

### Costi misurati e limiti del pilot

Miniflare 4.20260730.0, due giri sulla stessa fonte Workday simulata, 24 testi nuovi poi invariati. Valori incrementali per fase, escluse le operazioni amministrative di prenotazione e rilascio. Il conteggio API rappresenta le richieste che effettuerebbe il trasporto REST per le operazioni simulate localmente.

| Fase | Righe D1 lette | Righe D1 scritte | API D1 + KV | GET / PUT / DELETE KV |
| --- | ---: | ---: | ---: | ---: |
| Piano e raccolta iniziale | 339 | 231 | 79 | 0 / 24 / 0 |
| Valutazione simulata | 808 | 124 | 56 | 24 / 0 / 0 |
| Salvataggio, chiusura edizione e nuova raccolta | 298 | 70 | 32 | 0 / 0 / 0 |
| Chiusura annunci, pulizia e controllo copia | 931 | 187 | 75 | 1 / 0 / 23 |
| Totale | 2.376 | 612 | 242 | 25 / 24 / 23 |

Le due raccolte hanno richiesto 48 letture di dettaglio simulate. I 24 testi invariati non hanno richiesto altre PUT. Questi valori dipendono da indici, volumi, lunghezza delle JD, numero di fonti e distribuzione dei risultati. Non estrapolarli linearmente all'intero registro. Un singolo inventario grande può eccedere la durata o il budget e ripartire dalla prima pagina. Servono ancora misure aggiornate dei consumi esterni, avanzamento per pagina, scheduler e canale di consegna autorizzati. Per i risultati del test remoto, distinto dalle prove locali, vedere [HANDOFF.md](HANDOFF.md).
## Due turni per la valutazione privata

La migrazione 0007 aggiunge l'associazione fra lotto e prenotazione e una vista con trigger per la conferma atomica. Il callback sincrono resta disponibile. Il percorso differito evita di affidare al lettore accesso a D1, KV o al collector e permette di verificare un risultato dopo un'interruzione. Costa una seconda lettura dei documenti. Le misure del percorso sincrono sopra non comprendono questa spesa.

1. Eseguire `pilot.step(..., evaluate=None)` su una giornata pianificata. Le posizioni in sospeso impediscono la chiusura.
2. Con misure e preventivo aggiornati, chiamare `packet, used = pilot.present(client, store, snapshot, units)`. Inviare al lettore privato soltanto il pacchetto in memoria e il [contratto di valutazione](EVALUATOR.md). Nessun log del pacchetto o della risposta. Una risposta vuota di presentazione non dimostra che la raccolta sia finita.
3. Il lotto dura 15 minuti, di norma contiene 5 annunci, al massimo 20 e 280000 byte. I documenti oltre il limite cumulativo tornano in coda interi. Per riprendere un lotto valido passare `batch=packet['batch']` a present. Il riferimento locale è valido solo nel suo lotto. Non trasferire giudizi dalla prima alla seconda lettura.
4. Con una nuova prenotazione chiamare `pilot.receive(client, store, snapshot, units, raw)`. Il backend ricontrolla revisioni, testo e citazioni prima della conferma. Una replica identica restituisce la stessa ricevuta. In caso di esito incerto ripresentare la risposta identica con margine aggiornato. Un lotto scaduto senza conferma richiede una nuova lettura. Una citazione verificata può comunque essere interpretata male.
5. Ripetere per l'eventuale seconda lettura. Un successivo step può chiudere l'edizione alle condizioni ordinarie. `daily.preview(turn)` legge la prima edizione pronta, distingue i salvataggi, omette le candidature già gestite e si ferma se il conteggio è cambiato. Non invia e non marca come consegnato. Per la manutenzione prevedere un turno con margine sufficiente per `turn(b.command(semantic.PURGE))`, che elimina i riferimenti dei pacchetti scaduti da oltre sette giorni. Nessuna pulizia pianificata automaticamente.

Il trasporto autenticato tra ChatGPT e runner privato resta da integrare. Per un collaudo senza token, siti, database esterni o dipendenze aggiuntive, seguire [EVALUATOR.md](EVALUATOR.md). Verifica offline del pacchetto dalla radice con `python tools/offline_unittest.py discover -s jw_backend -t . -q`.
