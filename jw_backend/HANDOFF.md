# Job Watch · Ripresa del backend con valutazione differita e anteprima Daily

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

## Valutazione differita e anteprima del 19 dicembre

- Base verificata `80fdd4873ec7f9a67b2d7dca7bf180f033ac7fb1` con Validate Job Watch superato. Modifiche solo in jw_backend. La 0007 vincola il lotto alle revisioni attive e alla ricevuta. Il lettore riceve dati di lavoro e testo, senza autorizzazioni, URL di candidatura o giudizi precedenti. Vedere [README.md](README.md) e [EVALUATOR.md](EVALUATOR.md).
- `python tools/offline_unittest.py discover -s jw_backend -t . -q` ha superato 87 test. Miniflare locale con D1 e KV effimeri, 50 statement applicati due volte, raccolta simulata di 24 annunci, due lotti da 20 e 4, due ricevute anche dopo replica, 24 elementi in anteprima. Chiamate API per presentazione, conferma e replica rispettivamente 42/45/2 e 10/13/2. Migrazioni 0006 e 0007 provate solo localmente.
- `python -B -u -m jw_backend.challenge` con un lettore ChatGPT interattivo su otto esempi inventati. Una seconda lettura, tre selezioni, cinque scarti, due ricevute, nessun mancante o pendente, chiusura verificata. È una prova del protocollo, senza valore statistico. Il consenso dell'utente per una singola prova notturna sintetica separata non si estende ad altre pianificazioni. Controllarne l'esito in ChatGPT prima di ripetere il collaudo.
- Sulle quattro mappe le nuove rotte di dettaglio portano da 56 a 89 le aziende teoricamente ammissibili. Si aggiungono 31 SuccessFactors, Amazon e Prima. Restano 26 aziende con altri adattatori e 92 sonde. Nessuna richiesta a siti reali e nessuna garanzia che pubblichino dati strutturati compatibili.

## Ripartenza in una nuova chat

Rileggere AGENTS.md, questo documento e README dal ramo della PR #66. Verificare HEAD, CI ed esito del collaudo notturno. Non ripetere l'archivio, i test remoti conclusi o la prenotazione delle quote. Nessuna autorizzazione per ulteriori task, risorse, consegne o accessi live deriva da questo documento.

1. Individuare eventuali blocchi del collaudo e verificare la fattibilità del canale autenticato fra task e runner privato a costo zero, senza permessi SQL per il lettore. Verificare misure account aggiornate e avanzamento per pagina per le fonti grandi.
2. Con mandato specifico, confrontare in parallelo al flusso attuale 10–20 posizioni delle fonti prioritarie, includendo Amazon, Prima e aziende Workday. Misurare recuperi, copertura, falsi scarti, citazioni, durata e consumi. Rispettare i criteri Amazon e distinguere esperienza obbligatoria e preferenziale.
3. Verificare la consegna unica e il recupero degli invii incerti. Provare più mattine in parallelo con anteprima privata prima di proporre il passaggio. Nessun cambio automatico della produzione.
