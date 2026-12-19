# Job Watch · Ripresa del backend con valutazione differita e anteprima Daily

Aggiornato il 19 dicembre 2026. Punto di ripresa [PR #66](https://github.com/giacodmr/job-watch-milano/pull/66), ramo `codex/jw-d1-backend-20261219`. Base esaminata `f275d41d0f474753e16e09247d303845bed58c20`. Primo commit del backend `92f056db061ff0e00f19eeb3460fc090ce4d06b1`. L'integrazione ATS è in `caa46a60740a44c2e9a54d8ad8d9cc8d2c68d4bc`, HEAD analizzato per l'archivio, con Validate Job Watch superato. Rileggere HEAD e CI della PR prima di modificare il codice. Consultare `AGENTS.md` e `jw_backend/README.md`. Le PR #58 e #59 sono distinte. Non integrarle implicitamente.

## Sviluppi A–D del 19 dicembre

Base verificata [PR #67](https://github.com/giacodmr/job-watch-milano/pull/67) a `5f07c61c64e15993e9fb95ca7322ff04b37c0c47`, [CI di partenza](https://github.com/giacodmr/job-watch-milano/actions/runs/50508527716). Il ramo `codex/jw-offline-ad-20261219` dipende dal codice delle PR #66 e #67. Confrontare il suo commit con questa base per isolare le quattro modifiche. I risultati storici delle sezioni seguenti si riferiscono ai rispettivi rami.

- Il lettore corregge solo la rappresentazione degli indici di citazione validi. I test coprono il recupero parziale, l’assenza di doppie conferme e la soglia di prosecuzione durante la presa di un lotto. I risultati individuali dei lettori restano privati.
- Due 429 consecutivi sul medesimo dettaglio permettono di evitare una richiesta di inventario nel caso simulato. Il filtro geografico resta locale. Nessun dato permette di prevedere l’effetto sulle fonti reali.
- La simulazione delle finestre propone tre aperture utili in dodici situazioni costruite. I casi sono indipendenti. Nessuna attivazione viene soppressa sul calendario attuale.
- Il formato Daily distingue le opportunità attuali dalle revisioni cambiate e dalle attività ancora aperte. Non imposta lo stato di consegna.

Per riprodurre le verifiche locali con i moduli della copia isolata, eseguire dalla radice del repository i seguenti comandi.

```sh
/usr/bin/python3 -B tools/offline_unittest.py discover -s jw_backend -t . -q
node --check jw_backend/scheduled.js
node jw_backend/test_scale.js
/usr/bin/python3 -B -m jw_backend.load_lab
```

I sei scenari del laboratorio senza errori HTTP conservano i contatori della PR #67. Il caso da 89 fonti e 500 righe per inventario Workday richiede dieci finestre simulate per il primo giorno, oltre le otto previste dal collaudo. Nessun passaggio automatico a un perimetro più ampio.

## Tre prove offline successive alla PR #66

Base verificata `b412f1d208ca175d906c2afaf3c04bb98fb94f2d`, [CI di partenza](https://github.com/giacodmr/job-watch-milano/actions/runs/50504045524) superata. Ramo separato `codex/jw-offline-3b-20261219`. La versione fissata nella prova reale non cambia. I risultati qui sotto derivano solo da SQLite, archivio in memoria, risposte simulate e frammenti inventati.

### 1. Recupero e riduzione delle chiamate

Un test sospende tre fonti Workday durante la lettura delle descrizioni, con cinque testi mancanti. Prima della scadenza simulata nessuna fonte riparte. Dopo la scadenza le richieste riprendono agli offset 0, 240 e 320. Con inventari stabili i cinque testi vengono recuperati e si registrano cinque valutazioni simulate. Cambiando un totale si ottiene un esito parziale. Sono coperti anche cursore non valido, presa scaduta, perdita della risposta di prenotazione, ripetizione della conferma e distanziamento per host. Il beneficio della pausa di un secondo sui 429 reali resta da verificare. I filtri geografici restano locali perché la copertura di eventuali filtri lato portale non è dimostrata.

### 2. Benchmark semantico

[25 casi sintetici e istruzioni](FIT_BENCHMARK.md) per quattro mercati. Attese provvisorie di 9 selezioni, 11 scarti e 5 seconde letture. I test verificano il correttore con risposte costruite e alterazioni volute. Nessun risultato di qualità o quota di un modello reale.

### 3. Confronto di capacità

[Dettagli della simulazione e 20 aggiunte](LOAD_LAB.md). Ogni cella indica le chiamate simulate D1 + KV seguite dal numero di finestre tra parentesi. Per riprodurre la base, copiare il solo `jw_backend/load_lab.py` di questo ramo in una copia temporanea pulita del commit di partenza. Eseguire lo stesso modulo nelle due copie. Le chiamate di amministrazione e i tempi reali restano esclusi.

| Fonti | Righe per Workday | Giorno | Base #66 | Proposta |
|---:|---:|---|---:|---:|
| 30 | 100 | Iniziale | 1.213 (3) | 1.076 (2) |
| 30 | 100 | Invariato | 605 (2) | 468 (1) |
| 30 | 100 | Con variazioni | 639 (2) | 502 (1) |
| 30 | 500 | Iniziale | 1.960 (4) | 1.531 (3) |
| 30 | 500 | Con variazioni | 1.374 (3) | 957 (2) |
| 89 | 100 | Iniziale | 3.621 (7) | 3.154 (6) |
| 89 | 100 | Invariato | 1.834 (4) | 1.362 (3) |
| 89 | 100 | Con variazioni | 1.912 (4) | 1.427 (3) |
| 89 | 500 | Iniziale | 7.332 (14) | 5.426 (10) |
| 89 | 500 | Con variazioni | 5.603 (11) | 3.703 (7) |

Nelle sei simulazioni di due giorni coincidono i conteggi di fonti complete, identità osservate, novità, modifiche, invariate, valutazioni, ricevute e operazioni KV. Le chiamate SQL scendono. Il caso iniziale più pesante per 89 aziende supera ancora le otto finestre del collaudo. La prova da 30 resta una proposta, subordinata ai risultati delle dieci e a un mandato distinto.

### Comandi verificati nella copia isolata

```sh
/usr/bin/python3 -B tools/offline_unittest.py discover -s jw_backend -t . -q
node --check jw_backend/scheduled.js
node jw_backend/test_scale.js
/usr/bin/python3 -B -m jw_backend.load_lab
/usr/bin/python3 -B -m jw_backend.fit_benchmark packets
git diff --check
```

148 test Python superati nella copia locale, inclusi i 134 preesistenti. La migrazione 0011 è stata provata in locale. Il comportamento remoto della nuova istruzione su D1, i limiti REST residui, le latenze reali, i privilegi del connettore e i consumi ChatGPT restano da verificare. Nessuna estensione o attivazione automatica.

## Stato storico della Fase 3A · Preparazione del confronto 19–20 dicembre 2026

Base `448227c26858be5e5de9a09fbceb5b9845a3bac3`, PR #66 in draft, CI verde. Il codice della prova aggiunge 0010, trasporto temporaneo su due giornate, monitoraggio e verifica di pulizia. Autorizzata una sola prova su Amazon, Mastercard, Visa, Nike, Qonto, Adyen, Wise, Scalapay, N26 e Roland Berger. Fino a otto finestre per giornata, più controllo finale e pulizia di riserva. Nessuna produzione o estensione automatica. Dettagli nel README.

Verifica offline con 134 test Python superati. Il caso incrementale con dieci mappature simulate riprende la raccolta interrotta e conferma 30 identità il primo giorno, le stesse 30 invariate il secondo, zero nuovi giudizi o PUT. Anche il test JS verifica l'arresto per risorsa errata, metriche mancanti, presa attiva e la rimozione idempotente su dati simulati.

Questo è lo stato antecedente al collaudo remoto. Per il verdetto consultare la task di confronto ed esaminare le due date, le fonti effettivamente complete, i tempi, le quote e la conferma di rimozione. Distinguere il codice di avvio da una raccolta effettivamente chiusa. Nessun via libera a 30 aziende o alla produzione prima dei risultati.

## Fase 2 conclusa · 19 dicembre 2026

**Collaudo autonomo superato** su [`58ea34d1a471a296a33fe60241effe4d1d8cc1d4`](https://github.com/giacodmr/job-watch-milano/commit/58ea34d1a471a296a33fe60241effe4d1d8cc1d4), [CI verde](https://github.com/giacodmr/job-watch-milano/actions/runs/50499881934). Una sola Scheduled Task, una sola esecuzione, nessuna modifica al codice o alla coda, nessun intervento del supervisore durante il ciclo. La successiva registrazione di questo esito riguarda solo la documentazione.

- Orari italiani. Programmata alle 15:57:56, partita alle 16:00:56, edizione aperta alle 16:01:38, Daily pronta alle 16:07:38, task terminata alle 16:08:36. Circa 6 minuti e 41 secondi dall'avvio alla disponibilità, 7 minuti e 39 secondi fino al termine.
- D1 e KV dedicati inizialmente vuoti. 75 istruzioni applicate fino alla 0009. Raccolti 18 annunci reali su cinque fonti. Amazon 4, Qonto 4, Adyen 2, Roland Berger 4, Scalapay 4. Tutti con copertura parziale intenzionale SAMPLE. Quattro esclusioni deterministiche, 14 JD valutate, una seconda lettura, quattro ricevute valide da 5, 5, 4 e 1. Una selezione. Esito applicativo `done`, `accepted=true`, Daily `sealed` e `ready`. Nessun recupero temporizzato necessario.
- Controlli esterni in sola lettura. Nessuna pendenza, JD mancante, ricevuta incoerente, prenotazione attiva o residuo descrittivo sugli scarti. Una fotografia coerente, 13 DELETE automatiche, un solo oggetto KV corrispondente al documento vivo selezionato. quick_check ok e foreign_key_check vuoto.
- Contatori del connettore per il ciclo. 270 chiamate dati su 490, 213 query D1, 4.591 righe lette, 705 scritte, 30 GET, 14 PUT, 13 DELETE KV. Sono esclusi preparazione, migrazioni, monitoraggio e rimozione finale. Il registro prudenziale include margini di controllo. Il residuo REST di account resta ignoto. Piano Free confermato in giornata e metriche aggregate verificate. Nessun piano a pagamento attivato.
- Eliminati entrambi gli ambienti dati temporanei. Verificata uguaglianza degli identificativi dei tre D1 e dell'unico KV originari. Nessuna task ricorrente attivata, nessuna modifica alla produzione. Autorizzazione del collaudo esaurita.

**Ripartire dalla Fase 3** con un perimetro da autorizzare separatamente. Misurare inventari completi su ATS diversi, distinguendo primo caricamento da seconda giornata incrementale. Non ripetere la Fase 2. Restano aperti la verifica di capacità e affidabilità mattutina, l'isolamento effettivo del lettore dai privilegi del connettore e la valutazione indipendente della qualità. La ripresa dopo interruzione è stata provata offline in Fase 1, non sollecitata in questo ciclo cloud.

## Fase 1 · Stabilizzazione offline del 19 dicembre 2026

Base verificata `e622fffa83e7a519186b4ccad7ab0dfa59727380`, CI Validate Job Watch superata. Implementazione `42fbc6a8f549f2a9c065805761ceec622878a777`, continuazione limitata del collaudo e prove aggiuntive `3cf64f9ceedf53241342c2b2bd7c21344d400bcf`. Leggere HEAD e CI della PR #66 prima del collaudo. Fissare lo SHA verificato, compresa la documentazione.

- **Implementato** in operations.py, migrazione additiva 0009, Daily storiche minimali, preparazione dalla mezzanotte italiana, obiettivo di presentazione alle 09:00, runner persistente, monitoraggio, recupero, controlli delle ricevute e pulizia. Nessun cambiamento ai criteri di valutazione, al registro legacy o alla produzione. Vedere README per modalità e limiti.
- **Verificato offline** con Python 3.13.5, `/usr/bin/python3 -B tools/offline_unittest.py discover -s jw_backend -t . -q`. 132 test superati, 120 iniziali. Controllati anche `node --check jw_backend/scheduled.js`, avvio CLI con --help e `git diff --check`. 75 statement SQLite applicati due volte e upgrade da 0008. Tre giornate con modifiche di solo testo e metadati, recupero di uno scarto, salvataggio, candidatura e chiusura. Una prova distinta su 25 identità ha prodotto 5 ricevute e 10 verifiche D1 dei gruppi di documenti per emissione e conferma, mantenendo 50 GET KV. Seconda giornata invariata con zero giudizi e zero PUT. Provati anche scadenza, concorrenza, 429, backoff, interruzione, perdita della risposta dopo commit, JD persa, mancanza di ricevuta e stop per quota. I misuratori dei test sono simulati.
- **Cloudflare, annunci reali e Scheduled Tasks** sono documentati nelle sezioni storiche. Verifiche remote precedenti fino alla 0008. Il ciclo su 18 annunci si è concluso dopo una modifica e una ripresa. L'autonomia senza interventi è dimostrata solo su parti del flusso. Nessun collaudo remoto della 0009 in questa fase. Nessuna risorsa o task nuova.
- **Prossima prova** solo dopo consenso specifico. Una task una tantum, codice immutabile, D1 e KV temporanei dedicati e vuoti, preflight Free, cinque fonti reali, `operation=acceptance`. Controllare prima che la task raggiunga gli ATS e disponga di processo interattivo, connettori e margine sufficienti. Arresto su risorse non verificate, quota o integrità. Nessuna correzione manuale durante il ciclo. Controllo esterno in sola lettura di ricevute, pendenze, oggetti attivi, quick_check e foreign_key_check. Eliminare soltanto la coppia di risorse della prova e confrontare il perimetro iniziale. Il privilegio esteso del connettore è un limite aperto per l'esercizio.
- **Dopo il collaudo** misurare la copertura sostenibile e il costo reale per avvio e incremento, verificare la qualità su un campione separato, poi valutare sette giorni in parallelo. Le sezioni seguenti sono cronologia, incluse le vecchie restrizioni di SEAL e del pilot.

## Ciclo reale del 19 dicembre 2026 con lettura differita

Base `8ee780caa20f309931f6cf3b2c60c89af8340512`, PR #66 aperta in draft, CI superata. Per riprendere leggere la testa effettiva della PR e controllare la CI. Le osservazioni precedenti sotto questa sezione sono storiche.

### Primo tentativo assistito

- Commit `249f6adbb4911866ae8e934d1b33c4b64f612ffb`. Task su cinque inventari reali, 18 annunci. 4 esclusi dai filtri, 14 letti da ChatGPT, 2 riletture. Quattro ricevute per 5, 5, 5 e 1 valutazioni. Una selezione. Edizione ready parziale, una sola anteprima logica, 13 testi rimossi automaticamente.
- Correzione del verdetto della task. Amazon ha risposto ai tre dettagli con 301 verso un altro dominio. Il lettore ha rifiutato il redirect. Durante il ciclo l'operatore ha avviato un recupero separato sui tre stessi identificativi dall'inventario ufficiale, senza seguire i redirect. La task non poteva vedere quell'intervento. Alle 285 chiamate dati riportate dalla task si aggiungono 16 del recupero, incluse tre PUT. In tutto 237 query D1, 2.702 righe lette, 592 scritte, 37 GET KV, 14 PUT e 13 DELETE, esclusi schema, amministrazione e controlli esterni. Durata registrata circa 8 minuti e 34 secondi.
- Per isolare la causa è stato controllato il feed Amazon che include già descrizione e qualifiche. I dati completi si leggono dalla riga verificata. La sintesi non basta. Il recupero automatico copre la prima pagina milanese dello stesso campione. Verifiche offline anche su titolo e impronta cambiati, errata identità, dati troncati e ripartenza.
- Prima della riprova sono stati verificati stato, ricevute, integrità e pulizia. Rimossi dal namespace il solo oggetto residuo e da D1 i dati del tentativo. Conservato il registro delle prenotazioni di quota. Nessuna decisione precedente, JD o annuncio precaricato all'avvio successivo.

### Riprova e arresto del lettore

- Commit `1d5949240fbdf72e4317024f7c43d71f464f5b9a`. Nuova esecuzione sullo stesso campione dopo la correzione di Amazon. In D1 confermata l'uguaglianza dei 18 identificativi. Quattro Amazon, quattro Qonto, due Adyen, quattro Roland Berger e quattro Scalapay. Quattro esclusioni prima della valutazione. 14 JD archiviate, zero mancanti e nessun caricamento da parte dell'operatore. Tre PUT Amazon nella raccolta senza richieste di dettaglio. Le cinque fonti hanno codice SAMPLE per il limite intenzionale e figurano fra le parziali. Nessuna conclusione sulla disponibilità giornaliera dell'intero inventario.
- La task ha interpretato come cinque annunci raccolti la dimensione del primo lotto. Lo stato D1 prova che la raccolta era già finita. Dopo tre invii rifiutati ha chiuso con esito applicativo stop, sebbene lo scheduler segnasse completed. Il resoconto indica problemi con i campi facoltativi e con la trascrizione di una citazione. L'ultima causa specifica non era esposta. 179 chiamate dati, 1.539 righe lette, 358 scritte, 25 GET, 14 PUT. Zero ricevute, un lotto di cinque ancora valido, zero decisioni perse. Nessuna modifica dell'edizione fra arresto e ripresa.
- Correzione in `b726ad99e9a13f65d3fd22dca5d3d3e4b0b4eb6f`. Il lettore sceglie un indice fra estratti numerati della singola JD. L'operatore recupera il testo esatto, costruisce il messaggio jw.fit.1 e mantiene la verifica sul documento completo letto da KV. Errori di indice e identità sono respinti prima di inviare la risposta. Il protocollo ordinario delle prove numeriche resta disponibile. Il prompt semplificato di ripresa richiede dieci campi e riporta esperienza e stipendio in forma testuale. Non collauda le esclusioni numeriche su evidenza opzionale.

### Ripresa e risultato verificato

- Ripresa della stessa coda con una terza task una tantum. Il nuovo lettore ha ripreso il primo pacchetto con la scadenza originale e confermato cinque risposte. Nessuna riscrittura di JD nella ripresa. La replica della prima risposta ha mantenuto la stessa ricevuta. Quattro ricevute per 5, 5, 4 e 1 valutazioni, un solo passaggio di revisione. Zero pendenze, zero JD mancanti, nessun recupero aperto. 14 annunci valutati, quattro esclusi prima, due selezioni e 16 scarti complessivi.
- Una edizione sealed, ready e partial. Confermata da D1 alle 14:11:56 italiane, circa 12 minuti e 43 secondi dal secondo avvio registrato, inclusi arresto e intervento sul software. Lettura ripetuta dell'anteprima, eliminazione automatica di 12 descrizioni scartate, due chiavi KV corrispondenti ai due documenti attivi. Nessun dettaglio residuo sugli scarti. quick_check ok, foreign_key_check vuoto.
- Il registro delle quote del secondo tentativo inclusa la ripresa indica 359 chiamate dati, di cui 273 query D1, 60 GET, 14 PUT e 12 DELETE KV. Nessun turno bloccato. Esclusi provisioning, migrazioni, verifica operatore, prove di qualità e distruzione. I contatori GraphQL KV erano in ritardo. Il limite locale del connettore non dimostra il residuo REST di account.
- Rispetto al primo tentativo assistito cambia una selezione sulle 18 identità. Il ruolo junior nella consulenza strategica resta selezionato. Un ruolo di acquisizione a pagamento passa da 64 a 73 con competenze specifiche non documentate nel profilo. È un possibile falso positivo. Differiscono anche presentazione degli estratti e prompt. I punteggi non sono misure di probabilità. Non esiste un campione etichettato indipendente per stimare i falsi negativi.
- La ripresa ha consumato 133 query, 2.277 righe lette e 237 scritte. Insieme alla raccolta e alla prima valutazione interrotta sono 3.816 righe lette e 595 scritte. Avvio della riprova alle 13:59:12, arresto alle 14:05:48, ripresa alle 14:07:23, conclusione alle 14:13:06 secondo lo scheduler. Gli orari di avvio registrati precedono quelli pianificati di circa 34 secondi. Queste prove su richiesta non dimostrano l'affidabilità del mattino.
- Conclusi tutti e tre gli avvii una tantum. Rimozione del database e del namespace temporanei verificata per confronto esatto degli identificativi originari. Nessun deploy, merge, invio, modifica a task esistenti o alla produzione. Nessuna autorizzazione residua per attivazioni ulteriori.
- Verificati 120 test offline con Python 3.13.5 e `/usr/bin/python3 -B tools/offline_unittest.py discover -s jw_backend -t . -q`. Controllati anche `node --check jw_backend/scheduled.js` e `git diff --check`. Per l'ultimo SHA e l'esito CI rileggere la PR.

### Decisione operativa

Il flusso ha prodotto la Daily in cloud con una ripartenza reale. Non è stato osservato un ciclo senza interventi dal primo inventario alla chiusura sul medesimo commit. La ripartenza è stata avviata dall'operatore dopo una modifica al codice. Prima di attivare il parallelo occorre una prova su un unico SHA con ripresa automatica in caso di esito applicativo incompleto, privilegi tecnicamente limitati, verifica delle quote effettive e rilettura degli scarti borderline. Non usare il solo stato completed della task come conferma. Richiedere edizione ready, nessun mancante o lavoro aperto e copertura esplicita. Per giornate successive serve anche verificare lo storico persistente fra due raccolte. Nessuna attivazione ricorrente è prevista da questo codice.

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
