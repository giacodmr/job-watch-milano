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

La conservazione delle JD integrali richiede ancora un archivio privato autorizzato fuori da D1 e Git. Serve collegare salvataggio, eliminazione degli oggetti e riconciliazione dei riferimenti a quel servizio prima della produzione. Le cancellazioni in tabella non equivalgono a cancellazioni immediate dei backup del provider. Non sono attivi provider AI, collector, pianificazione, consegna reale o gestione coordinata delle quote di account. I limiti dei lotti non sostituiscono il controllo aggregato di letture, scritture e spazio prima di attivare il flusso.

## Integrazione dei collector

Il nuovo punto di ingresso Python è `jw_backend.collection`. Il percorso esistente di `job_watch.py` resta indipendente. Sono richieste le dipendenze del collector alla radice del repository. Eseguire i test senza rete con `python tools/offline_unittest.py jw_backend.test_backend jw_backend.test_collection -q`. La migrazione 0003 è additiva e attiva le prenotazioni per le sole edizioni registrate con `collection.start`.

1. Chiamare `routes = collection.registry()` nella stessa copia del repository usata da `collector`. Valida aziende, esclusioni, batch e mapping completi. Risolve il parser tramite `collector.choose`. La priorità mancante viene ordinata dopo A/B/C, mantenendo separati gli estrattori dalle sonde di raggiungibilità.
2. Una sola volta per edizione eseguire `run(collection.start(day, routes))`. La lista delle aziende, le rispettive impronte di configurazione e gli stati iniziali vengono registrati insieme. Una modifica di rotta durante il giro produce integrity. Non ripianificare la stessa data dopo un esito incerto. Leggere SUMMARY.
3. Per un turno autorizzato usare `collection.collect(run, day, routes, document, workers=4, limit=20)`. Senza un parametro fetch questa chiamata esegue richieste HTTP reali. Il parametro run riceve una richiesta D1 e restituisce le righe. Le richieste ai siti avvengono in parallelo e il thread principale serializza l'accesso al database. Il limite di 20 aziende per turno è distinto dai 20 annunci per blocco SQL e dalle 20 valutazioni per lotto semantico. Un turno che non prende aziende può essere in attesa di retry.
4. Il callback privato `document(job_key, job, revision)` restituisce un riferimento opaco per la revisione indicata, oppure None se la JD manca. Nessuna JD integrale in D1, log o repository. Un callback che archivia oggetti deve prevedere la riconciliazione se una scrittura successiva fallisce. Le revisioni filtrate o già presenti non richiedono un documento nuovo. Le impronte attuali sono basate sui metadati. Una modifica al solo testo non è rilevabile con questa integrazione.
5. Leggere `run(backend.command(collection.SUMMARY, day))` e `run(backend.command(queries.HEALTH))`. Pianificare un altro turno dopo retry_at o alla scadenza della prenotazione. Riprovare solo le fonti ammissibili. Una fonte in integrity richiede diagnosi. Non forzare l'invio. I tempi sono espressi in secondi Unix.

Le chiavi e le impronte provengono da `collector.key` e `collector.metadata_fingerprint`. Nessun utilizzo di `collect_batch`, `reconcile_company` o delle proiezioni che possono scrivere sul checkout. Le pagine sovrapposte sono deduplicate. Un record malformato non annulla le osservazioni valide. Un'assenza non chiude una posizione. Il recupero automatico copre gli errori transitori su una rotta già mappata. Non abilita fonti alternative non verificate.

I limiti iniziali sono quattro thread, al massimo sei, e tre tentativi per errori transitori registrati. Attese minime di 15 e 30 minuti prima dei due recuperi. Il termine Retry-After prevale quando è più lungo. Il blocco per 429 viene scritto prima della risoluzione dei documenti. Le prenotazioni scadute sono recuperabili e le risposte vecchie vengono rifiutate. L'esclusione simultanea riguarda l'host configurato, non ogni possibile dominio contattato dal parser. La prenotazione dura il timeout del collector più 300 secondi. I turni non avviano timer o processi esterni.
