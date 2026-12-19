# Job Watch · Ripresa del backend con controllo delle quote e pilot isolato

Aggiornato il 19 dicembre 2026. Punto di ripresa [PR #66](https://github.com/giacodmr/job-watch-milano/pull/66), ramo `codex/jw-d1-backend-20261219`. Base esaminata `f275d41d0f474753e16e09247d303845bed58c20`. Primo commit del backend `92f056db061ff0e00f19eeb3460fc090ce4d06b1`. L'integrazione ATS è in `caa46a60740a44c2e9a54d8ad8d9cc8d2c68d4bc`, HEAD analizzato per l'archivio, con Validate Job Watch superato. Rileggere HEAD e CI della PR prima di modificare il codice. Consultare `AGENTS.md` e `jw_backend/README.md`. Le PR #58 e #59 sono distinte. Non integrarle implicitamente.

## Scelte da conservare

- Backend prima della dashboard. Cloud, costo aggiuntivo zero, nessuna carta o API LLM a pagamento. Nessuna dipendenza ordinaria da un computer personale. Il flusso attuale resta operativo fino alla validazione del nuovo.
- Una raccolta giornaliera. Obiettivo ore 09 italiane, attendere il completamento anche più tardi. Copertura parziale dichiarata se una fonte diventa definitivamente indisponibile. Mai dedurre la chiusura da un errore. Nessuna doppia consegna automatica quando manca una conferma.
- Conservare identificativo, fingerprint e data per gli scarti. Alla chiusura di un'opportunità interessante non salvata rimane l'identificativo. Salvataggi e candidature esplicite prevalgono. Nessun apprendimento dalle scelte personali. Nessun invio di candidature.
- Solo dati sintetici per i test della PR. Nessuna migrazione automatica di dati personali, attivazione di task, rilascio o modifica a main. I permessi per i D1 di prova precedenti sono esauriti.

## Risultati verificati

- Quattro mappe coerenti con 207 aziende. 115 instradate verso un estrattore, incluse 35 Workday. Le altre 92 dispongono soltanto del controllo sito. Eseguita una simulazione locale con le configurazioni e risposte simulate, senza contattare i siti. Le 207 fonti sono state assegnate una volta ciascuna. Nessuna misura di disponibilità reale.
- 30 test offline, inclusi i parser Workday e Greenhouse con HTTP simulato. Verificati limiti, recupero, duplicati, variazioni di fingerprint, protezione delle scelte personali e ritardi. I test su una task GPT e 100 annunci reali utilizzavano uno schema precedente. Non certificano il percorso attuale.
- D1 Free temporaneo con dati sintetici. 32 statement applicati due volte, zero scritture al secondo passaggio. Due prenotazioni simultanee distinte, terza fonte sullo stesso host sospesa. Workday ha conservato una posizione prima del 429, Greenhouse ha inserito 22 righe. Riavvio durante il blocco senza prese. Dopo scadenza simulata è stata aggiunta una sola nuova revisione. Risultato finale di 24 revisioni, un solo report parziale predisposto, nessuna consegna reale. D1 ha rifiutato la scrittura tardiva. Testata anche un'interruzione tra registrazione del 429 e chiusura del tentativo. Controlli di integrità superati. Eliminazione del solo DB temporaneo verificata.
- Su D1 le richieste generate dal pacchetto sono state eseguite tramite connettore. Non è stato avviato un runner di produzione. Non sono state modificate risorse persistenti su Cloudflare.

## Archivio privato integrato nel ramo

- Solo in `jw_backend/`. Migrazione additiva 0004, registro D1, oggetti Workers KV, verifica del contenuto e pulizia in lotti. Nessuna risorsa creata. Il nuovo percorso richiede di passare `Archive` al collector e `archive.read` al processore. Il callback preesistente continua a funzionare. Vedere README per recupero, riconciliazione e limiti.
- `python tools/offline_unittest.py jw_backend.test_backend jw_backend.test_collection jw_backend.test_archive -q` ha superato 50 test, inclusi i 30 precedenti. Verificati cambi di solo testo, copie personali, ritardi, 429, interruzioni, scarti, rimozioni, paginazione e lettura dei dettagli su quattro famiglie ATS simulate. Nessuna misura di disponibilità reale.
- Prova locale aggiuntiva con Miniflare 4.20260730.0 e binding D1 e KV effimeri. Applicati 42 statement due volte. Su 24 annunci sintetici, una JD recuperata, 24 valutazioni confermate, 23 cancellazioni in due lotti e una candidatura ancora leggibile. Nessun errore di chiave esterna. Il trasporto REST è simulato nei test. Il successivo collaudo remoto ha incluso la 0004.

## Quote e pilot del 19 dicembre

- HEAD di partenza `cf1ffce7cfaa130a6936ff311ead1c90c9cde2b9`, Validate Job Watch superato. Confermato Workers Free dalla dashboard. Solo backend isolato, nessun accesso ATS reale, task, deploy, invio, integrazione in main o modifica ai pilot.
- Nuova migrazione 0005 e `budget.reserve` per prenotazione condivisa, metadati D1, contatori KV, spazio e tentativi REST e ATS. Le informazioni sull'uso esterno devono provenire da una fonte fidata. Le soglie di progetto e le riserve tecniche sono spiegate nel README. Il controllo è obbligatorio per il nuovo `pilot.step`. Il percorso operativo precedente non è stato modificato.
- Test remoto autorizzato su risorse temporanee tramite connettore, istruzioni generate dal pacchetto fino alla 0005. 44 statement eseguiti due volte, zero scritture al secondo passaggio. Con margine fittizio di cinque PUT e due richieste concorrenti da tre, una sola ammessa. Anche la terza richiesta è stata bloccata. Riprodotte 40 operazioni con tre testi sintetici, un recupero, quattro GET, tre PUT e due DELETE. Dopo tre chiusure rimanevano un riferimento e il solo oggetto della candidatura. Controlli quick_check e foreign_key_check superati. Eliminazione D1 e namespace verificata confrontando i rispettivi identificativi con quelli iniziali. Autorizzazione esaurita.
- Dopo il collaudo remoto aggiunti il rilascio del residuo e la 0006 per i recuperi. `python tools/offline_unittest.py jw_backend.test_backend jw_backend.test_collection jw_backend.test_archive jw_backend.test_budget -q` ha superato 68 test. Miniflare locale con 46 statement applicati due volte, 24 annunci, doppia raccolta, pulizia e prova di due cicli del pilot con JD mancante poi ripristinata. Solo valutazioni simulate.
- Il pilot riceve per parametro un valutatore senza privilegi. Si ferma prima della consegna. L'esaurimento dei recuperi non attiva da solo UNAVAILABLE. La sospensione del turno lascia in scadenza eventuali prese di lavoro. Nessuna risorsa persistente del nuovo backend è attiva.

## Prossimo lavoro consigliato

Prima di una schedulazione continua, collegare una fonte di misure account aggiornate, prevedere il recupero dei turni interrotti su fonti con molte pagine e verificare la copertura degli ATS prioritari. Confrontare lo stesso campione con i valutatori consentiti a costo zero, misurando opportunità perse, citazioni, requisiti, durata e consumi. Validare il canale di consegna prima dell'invio. Tenere separati i dati operativi e i test. Non attivare il pilot su tutte le fonti. Le 92 sonde non sono estrattori.

## Ripartenza in una nuova chat

Riprendere dal ramo della PR #66 e verificare stato Git e controlli. Tenere separati i dati operativi e i test. Partire dai limiti del pilot e dalle misure account, senza ripetere l'archivio o la prenotazione delle quote. Evitare di ripetere i collaudi conclusi salvo regressioni. Nessuna nuova risorsa remota o esecuzione live è autorizzata da questo documento.
