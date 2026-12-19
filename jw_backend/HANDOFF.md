# Job Watch · Ripresa del backend con valutazione differita e anteprima Daily

Aggiornato il 19 dicembre 2026. Punto di ripresa [PR #66](https://github.com/giacodmr/job-watch-milano/pull/66), ramo `codex/jw-d1-backend-20261219`. Base esaminata `f275d41d0f474753e16e09247d303845bed58c20`. Primo commit del backend `92f056db061ff0e00f19eeb3460fc090ce4d06b1`. L'integrazione ATS è in `caa46a60740a44c2e9a54d8ad8d9cc8d2c68d4bc`, HEAD analizzato per l'archivio, con Validate Job Watch superato. Rileggere HEAD e CI della PR prima di modificare il codice. Consultare `AGENTS.md` e `jw_backend/README.md`. Le PR #58 e #59 sono distinte. Non integrarle implicitamente.

## Prova diurna e ampliamento del 19 dicembre 2026

Base `423b9f229cc289ea0e3ce464bf0ba022b5767239`, PR #66 in draft con Validate Job Watch superata. Due permessi dedicati, una sola task con due risorse temporanee Workers Free e il controllo pubblico delle nove fonti. Entrambe le prove sono concluse. Nessun permesso residuo per nuove task o risorse.

### Cosa ha fatto la task

- Pianificata alle 13:15:15 italiane, avviata alle 13:15:16,449 e completata alle 13:16:07,882. Circa 1,45 s di ritardo e 51,43 s di durata. Nessuna richiesta interattiva durante la prova. La notifica sul telefono non è verificata.
- Con la sessione autenticata Cloudflare ha letto un riferimento pendente in una tabella di prova D1, recuperato una JD pubblica da KV, assegnato 78/100 e confermato una sola scrittura condizionata alla risposta assente. Nessuna credenziale nel prompt. Il profilo sintetizzato e una sola posizione erano predisposti dall'operatore. Il connettore generico permette operazioni più ampie di quelle richieste e il prompt da solo non impone privilegi minimi.
- Dopo il completamento, l'operatore ha riletto la decisione, verificato impronta del testo e citazione letterale e inserito la risposta nel formato jw.fit.1. Nessuna deduzione automatica del minimo numerico da un intervallo. Con il codice Python e la sequenza SQL prodotta su SQLite ed eseguita tramite connettore sul D1 migrato fino alla 0008, registrazione, accettazione, rilettura della ricevuta e anteprima sono riuscite. Una sola ricevuta anche dopo replica, un selezionato, edizione sealed, partial e ready. Nessuna consegna. Per le sole 15 istruzioni del protocollo, 65 righe lette e 31 scritte secondo D1. Esclusi schema, prova task e controlli. File D1 229.376 byte. quick_check ok, nessun errore di chiave esterna.
- Rimozione del database e del namespace temporanei confermata. Confrontati gli identificativi delle tre basi dati e dell'unico namespace preesistenti prima e dopo. Nessun deploy o cambiamento del flusso attuale. La task non ha eseguito il collector, la prenotazione delle quote, il protocollo di accettazione o la pulizia. Non confondere la prova di trasporto con un'esecuzione di produzione.

### Copertura osservata

| Fonte | Inventario | In area | Osservazione |
| --- | ---: | ---: | --- |
| Mastercard | 482 | 15 | Londra. Dettaglio tentato con 429 |
| Visa | 989 | 3 | Milano. Dettaglio tentato con 429 |
| Nike | 589 | 2 | Vendita al dettaglio in Italia |
| Qonto | 58 | 5 | Ashby, due sedi secondarie incluse |
| Adyen | 206 | 2 | Greenhouse |
| Wise | 319 | 0 | SmartRecruiters |
| Scalapay | 9 | 6 | Greenhouse |
| N26 | 22 | 0 | Greenhouse |
| Roland Berger | 221 | 4 | SmartRecruiters |
| Totale | 2.895 | 37 | 22 in Italia, 15 a Londra |

Le sei aziende aggiuntive sono già registrate. Il conteggio indica record di inventario e corrispondenze geografiche, non annunci nuovi o promossi. Non è un confronto con la cronologia della produzione. Gli inventari Workday hanno risposto dopo l'attesa, con identificativi distinti pari al totale dichiarato. Per Visa il precedente tentativo era sulla pagina carriere anziché sull'endpoint CXS, quindi non prova un blocco di quell'endpoint. Per i dettagli i due 429 restano scoperture. Otto JD leggibili su otto richieste mirate fra Adyen, Scalapay e Roland Berger. Non è stata verificata la completezza di ogni JD delle nove fonti.

Il vecchio Lever di Qonto rispondeva senza annunci. La pagina ufficiale rimanda ad Ashby. Verificati 58 identificativi distinti e testi disponibili sulle cinque corrispondenze nel feed. Nessuna modifica alle mappe operative. Provato il nuovo parser SmartRecruiters sui dati pubblici di Roland Berger e Wise, con le stesse chiavi in area del collector esistente. Verificato il link pubblico di un annuncio. Il caricamento dei dati reali è stato eseguito per componenti. Limiti di campionamento, ripartenza del cursore, recupero Ashby e backoff Greenhouse del runner sono testati con fixture inventate.

Verifica offline con Python 3.13.5, `/usr/bin/python3 -B tools/offline_unittest.py discover -s jw_backend -t . -q`. 115 test superati. Rileggere lo SHA effettivo e la CI prima di riprendere.

### Prossimo passo

Collegare la task al solo protocollo NEXT e conferma con permessi tecnicamente limitati, verificando l'identità supportata prima di distribuire un Worker. Eseguire il giro completo su 10–20 posizioni con un unico operatore cloud e preflight effettivo del residuo REST, oggi assente nel connettore. Includere il recupero dei dettagli sospesi. Per misurare gli scarti errati servono etichette indipendenti anche sui filtri. Solo dopo, confronto parallelo con la produzione per più mattine, misurando coda, copertura e orario effettivo di chiusura. La soglia attuale di SEAL consente di chiudere dalle 09:00. Per anticiparla occorre distinguere esplicitamente edizione pronta e orario di presentazione.

## Pilot reale del 19 dicembre 2026

Verifica interattiva autorizzata sulla base `8549ea13a59a15f2c9ea4ebc9466d693d1e574c9`. Workers Free attivo confermato dall'utente e dalla dashboard. Risorse dedicate temporanee. Produzione, pianificazioni e main invariati.

### Fonti e lettura

- Le prime chiamate agli inventari Mastercard, Nike e Visa hanno restituito HTTP 429 rispettivamente in 3,68 s, 5,92 s e 6,21 s dal runner. Nessuna deduzione di chiusura. Fonti dichiarate indisponibili per questa prova, senza consumare i retry ordinari. Non estendere il risultato a tutti i tenant Workday.
- Amazon ha restituito 77 righe su 77 dichiarate per la località normalizzata di Milano. Prima ha restituito una pagina con 10 collegamenti ai dettagli e nessun totale verificabile. Fra quattro pagine Prima ispezionate, due erano a Manchester e due a Milano. Solo le seconde sono entrate nel campione.
- Campione intenzionale di 13 annunci milanesi, 11 Amazon e 2 Prima. Selezione per analisi di ruoli vicini, casi borderline e due stage di controllo. Data la copertura ridotta, l'operatore ha esteso il campione Amazon entro il tetto complessivo autorizzato di 20. Non è stato impiegato il comando automatico shortlist a quattro posti per fonte. Nessuna modifica al suo limite.
- Le pagine Amazon verificate non avevano JobPosting JSON-LD. Il nuovo lettore confronta H1, Job ID e percorso e richiede le tre sezioni della descrizione e dei requisiti. Prima ometteva URL e identificatore nel JSON-LD e troncava il corpo prima dei requisiti. Il lettore verifica canonical, organizzazione, titolo e introduzione e legge anche la parte visibile con requisiti e retribuzione. Le fixture sono inventate. Su altri layout il dettaglio può rimanere mancante.
- I due stage sono stati filtrati prima della lettura puntuale. Undici descrizioni acquisite dai siti ufficiali con le sezioni attese, 60.247 byte normalizzati. Il passaggio finale di raccolta mirata e parsing ha richiesto 54,28 s incluse le richieste di dettaglio. Esclusi scoperta, diagnosi, sviluppo, persistenza e lettura semantica. Non è la durata di una Daily completa.

### Backend remoto e qualità

- D1 e KV temporanei verificati sul piano Free. 56 statement fino alla 0008 applicati una volta su D1 vuoto. Python ha usato il connettore Cloudflare per query parametrizzate e oggetti KV sotto il controllo dell'operatore. Preflight tramite GraphQL e inventario, operazioni contate con limite di sessione. Il connettore non esponeva il residuo REST, perciò questa prova manuale non convalida usage.snapshot, le prenotazioni del runner remoto né il collegamento di una Scheduled Task. Nessun token consegnato al lettore. Non è stato installato un servizio persistente.
- Undici decisioni semantiche su dati reali, una seconda lettura, dodici giudizi con evidenze confermate in tre lotti da 5, 5 e 2. Il primo lotto è stato ricostruito da D1 e KV eliminando lo stato locale del lettore e confrontando il digest. Si è simulata la perdita del lettore, non un arresto dell'infrastruttura. Prima e ultima risposta replicate senza doppia decisione. Tre ricevute, nessun pacchetto in sospeso. Intervallo fra prima e ultima ricevuta 53 s, non assimilabile al tempo totale.
- Daily privata letta due volte con esito identico, unica edizione ready e parziale. Tre selezionati e dieci scarti, inclusi i due filtri deterministici. Nessun missing, pending o review. Per gli scarti controllata la rimozione dei dettagli. Otto testi eliminati dalla pulizia, tre riferimenti vivi e tre oggetti rimasti prima della distruzione delle risorse. quick_check ok e foreign_key_check vuoto.
- Misure dirette comprendenti schema, query di prova e controlli finali. 156 operazioni SQL, 1.317 righe lette, 417 scritte dai metadati D1. File finale 237.568 byte. KV ha confermato 11 PUT, 29 GET, 8 DELETE e una lista. La telemetria aggregata non era ancora allineata al controllo finale. Eliminazione del solo DB e namespace della prova confermata, inventario iniziale ripristinato per identificativo. Nessuna autorizzazione residua per nuove risorse o task.
- Analisi qualitativa nel contesto della stessa sessione ChatGPT, senza etichette indipendenti. Nessuna precisione o richiamo stimabile. I minimi retributivi Amazon non costituiscono tetti. Riesaminare i casi di vendita prevalente, ruolo Associate e inquadramento elevato. Considerare separatamente le perdite di copertura su Workday. Non attribuire a un'azienda priva di risposta zero posizioni.
- Test successivi con rete interdetta e fixture sintetiche. Con Python 3.13.5 eseguito `/usr/bin/python3 -B tools/offline_unittest.py discover -s jw_backend -t . -q`. 108 test superati. Non sono state inserite JD vere in repository o fixture.

## Integrazione del 19 dicembre 2026, prima del pilot reale

Base di questa modifica `9d42bfd024caad5df67ad66dff2ea2d5a2cf3bb5`, PR #66 aperta in draft, Validate Job Watch superata. Per il nuovo percorso leggere la sezione iniziale del [README](README.md). Le verifiche più vecchie rimangono sotto come cronologia. Per lo SHA pubblicato e lo stato della CI interrogare la PR.

### Collaudo semantico notturno concluso

[Collaudo semantico Job Watch](https://chatgpt.com/c/38d7d0b4-d25c-8330-85ed-ee3f670a1717), esito verificato e comunicato dal proprietario. Pianificazione indicativa alle 05:30 italiane, avvio alle 05:52, fine alle 05:54. Circa 22 minuti di ritardo, due minuti complessivi, 49 secondi di processo Python. Esecuzione autonoma cloud e recupero del codice GitHub senza API LLM esterna. Otto annunci inventati, nove valutazioni, una seconda lettura, tre selezioni, cinque scarti, zero JSON non validi, due repliche e due ricevute. Pending e missing a zero, sealed true. Non ripetere questo collaudo. Non prova accesso a D1 e KV, qualità delle JD reali, capacità giornaliera o puntualità.

### Riscontri tecnici

- Verificati il registro e le quattro mappe del commit. 207 aziende, 89 ammesse. Mastercard, Visa e Nike usano Workday, Amazon il proprio inventario e Prima la lista ufficiale. Nessuna deduzione di disponibilità live.
- Connettore Cloudflare in sola lettura. Tre DB e un namespace visibili al controllo. La query GraphQL di usage.py ha restituito le misure aggregate D1 e KV. L'endpoint delle sottoscrizioni ha restituito 403, il browser richiedeva l'accesso e la risposta del connettore non conteneva il residuo REST. La conferma Free del test precedente resta storica. Non sostituire i valori mancanti con zero. Nessun provisioning o deploy effettuato.
- Aggiunta 0008 solo sul ramo, cursori Workday e Amazon con ripresa dopo interruzione, controllo dei duplicati, slot del campione e cancellazione dello stato transitorio. Prima limita anche le verifiche di località. Pilot predisposto per massimo quattro identificativi per fonte. È sempre parziale.
- Runner Python temporaneo con misure prima della prenotazione, ripresa dell'edizione aperta, anteprima per data, pulizia e canale Linux autenticato per NEXT e conferma. La conferma passa dal protocollo 0007. L'operatore rimane distinto dal lettore. Non è stato collegato un processo remoto a una task effettiva. Non sono stati aggiunti workflow, task, segreti o endpoint pubblici.
- In copia temporanea isolata con Python 3.13.5, `/usr/bin/python3 -B tools/offline_unittest.py discover -s jw_backend -t . -q` ha superato 106 test, contro gli 87 iniziali. Rete bloccata. 56 statement SQLite applicati due volte. Test di paginazione, 429, interruzione prima del checkpoint, manifest invariato, scadenza del lotto, replica, UID del peer, misurazione incompleta, anteprima dopo mezzanotte, confronto delle etichette e client HTTPS con risposte simulate. Nessuna esecuzione remota delle migrazioni da 0006 a 0008. Nessun annuncio reale acquisito in questa verifica.

### Ordine di attivazione proposto

1. Prima di ampliare il perimetro dimostrare il trasporto effettivo. Su un host cloud temporaneo idoneo verificare egress ATS, misure REST e piano. Verificare che un client autenticato di ChatGPT possa chiedere e confermare un solo lotto senza segreti, autorizzazioni SQL o approvazioni durante il turno. Un socket Linux da solo non basta. Se l'host non è disponibile a costo zero, fermare l'attivazione. Nessuna API pubblica generica.
2. Con consenso specifico usare un database e un namespace temporanei isolati. Migrare, provare 10–20 posizioni delle cinque fonti prioritarie e riconciliare il campione come da README. Conservare solo i risultati aggregati della prova e cancellare le risorse temporanee. Una task richiede consenso separato.
3. Per la prova in parallelo prevedere una sola edizione locale Europe/Rome. Avviare la raccolta con anticipo, far lavorare il lettore sui lotti disponibili e riprendere al primo termine utile per quota, backoff o scadenza. Nessun polling continuo. Monitorare orari previsti ed effettivi, ritardi per fonte, mancanti, esauriti, coda e ricevute. Con il vincolo SEAL attuale la Daily può chiudersi dalle 09:00, anche più tardi. Nessuna dichiarazione anticipata di completezza.
4. Su più mattine confrontare con il flusso attuale chiavi, differenze di copertura, falsi scarti, tempi e quota. Verificare un recupero reale e una sola anteprima per giorno. Espandere per famiglia solo con margine misurato, prima fra le 89 ammissibili. Le altre 26 richiedono adattamenti e le 92 sonde non equivalgono a inventari. Nessun passaggio di produzione, invio automatico o merge implicito.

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
- `python -B -u -m jw_backend.challenge` con un lettore ChatGPT interattivo su otto esempi inventati. Una seconda lettura, tre selezioni, cinque scarti, due ricevute, nessun mancante o pendente, chiusura verificata. È una prova del protocollo, senza valore statistico. Il consenso dell'utente per una singola prova notturna sintetica separata non si estende ad altre pianificazioni. Esito notturno acquisito nella sezione iniziale.
- Sulle quattro mappe le nuove rotte di dettaglio portano da 56 a 89 le aziende teoricamente ammissibili. Si aggiungono 31 SuccessFactors, Amazon e Prima. Restano 26 aziende con altri adattatori e 92 sonde. Nessuna richiesta a siti reali e nessuna garanzia che pubblichino dati strutturati compatibili.
