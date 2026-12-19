# Job Watch · Ripresa del backend con archivio privato delle JD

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
- Prova locale aggiuntiva con Miniflare 4.20260730.0 e binding D1 e KV effimeri. Applicati 42 statement due volte. Su 24 annunci sintetici, una JD recuperata, 24 valutazioni confermate, 23 cancellazioni in due lotti e una candidatura ancora leggibile. Nessun errore di chiave esterna. Il trasporto REST è simulato nei test. Non è stato svolto un collaudo remoto della migrazione 0004.

## Prossimo lavoro consigliato

Prima di una prova reale, stimare e limitare le chiamate complessive D1, KV, API Cloudflare e ATS. Verificare che i dettagli seriali rientrino nelle prenotazioni anche per fonti grandi. Definire il calendario dei recuperi e il criterio esplicito di esaurimento dei tentativi prima di usare UNAVAILABLE. Non schedulare il percorso su tutte le fonti. Le rotte prive di lettore lasciano annunci in attesa. Se autorizzato separatamente, collaudare un namespace dedicato e D1 Free temporanei con soli dati sintetici, inclusi ritardo di propagazione e cancellazioni. Escludere qualsiasi checkout e verificare la rimozione delle sole risorse di test.

Poi validare un pilot separato con budget aggregato delle quote, esecuzione periodica dei recuperi e notifica verificabile. Provare le fonti prioritarie e le alternative ufficiali prima di estendere il perimetro. La ricerca di fonti secondarie, il controllo dei falsi negativi e il recupero progressivo delle 92 sonde restano aperti. Il confronto dei valutatori semantici deve usare gli stessi annunci e misurare opportunità perse, citazioni, requisiti, durata e consumi.

## Ripartenza in una nuova chat

Riprendere dal ramo della PR #66 e verificare stato Git e controlli. Tenere separati i dati operativi e i test. Partire dal controllo delle quote e dal piano di esecuzione dei recuperi. Evitare di ripetere i collaudi conclusi salvo regressioni. Nessuna nuova risorsa remota o esecuzione live è autorizzata da questo documento.
