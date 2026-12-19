# Dashboard V2 · sviluppo parallelo

19 dicembre 2026 · [branch dedicato](https://github.com/giacodmr/job-watch-milano/tree/codex/dashboard-v2)

[Contratto Dashboard e Chat](DASHBOARD_V2_CONTRACT.md) · 54 test superati con dati sintetici. Le schermate usano il simulatore locale.

## Anteprima privata del 19 dicembre 2026

[Apri la demo](https://job-watch-v2-demo.giacomo-dimuro3.workers.dev/) · prima build V2 [eb6b609](https://github.com/giacodmr/job-watch-milano/commit/eb6b60954ceccb15f7f5927b983eddd11ef652da) · risorsa autonoma `job-watch-v2-demo`. Il mandato di pubblicazione riguarda solo questa anteprima sintetica. Sito storico, task, collector e dati del collaudo restano separati.

La pagina di sblocco e il pacchetto cifrato sono pubblicamente raggiungibili. Il codice casuale dedicato consente a chi lo possiede di decifrare la demo nel browser. Nessun invio del codice al server o salvataggio della chiave da parte dell'applicazione. Ricaricando la pagina si torna alla richiesta del codice. Lo stato dimostrativo in IndexedDB e l’eventuale copia locale precedente rimangono in chiaro nel profilo del browser. Evitare qualsiasi dato personale. Nessuna sincronizzazione tra dispositivi. Questa protezione è riservata alla demo. Per dati veri servono identità e autorizzazioni verificate lato servizio.

### Riproducibilità

- Eseguire `npm run dashboard:build` da apps/web con le dipendenze del lockfile. [pack.mjs](../tools/preview-v2/pack.mjs) espone `await pack()` per Node 24. Crea in memoria un nuovo codice casuale di 144 bit e due asset. Per aggiornare la stessa anteprima, il chiamante può fornire il precedente codice generato casualmente come argomento di pack. Il vettore di inizializzazione cambia sempre. Mai usare una password scelta manualmente. Incorpora font e licenza, comprime con gzip e cifra con AES-GCM. Verifica decifratura, rifiuto di codice errato e rifiuto del pacchetto alterato. La sicurezza dipende dalla generazione casuale del codice. Mai usare password scelte a mano.
- Per una futura pubblicazione autorizzata caricare solo `assets` (index.html e unlock.js). Tenere separato `code` e consegnarlo esclusivamente al destinatario. Non stampare o versionare il risultato completo. Una nuova chiave protegge solo la nuova versione. Le copie precedenti restano decifrabili con il vecchio codice.
- Usare Workers Static Assets con solo file statici, senza modulo Worker, binding, route del sito storico o preview URL automatici. Impostare `assets.config._headers` con [headers.txt](../tools/preview-v2/headers.txt), `html_handling=auto-trailing-slash`, `not_found_handling=none` e `run_worker_first=false`. Il branch GitHub non pubblica automaticamente. [Documentazione Cloudflare sui costi degli asset](https://developers.cloudflare.com/workers/static-assets/billing-and-limitations/).
- Verificato sull'indirizzo pubblicato in Chrome a 1512 × 771 e 390 × 844 simulati. Codice errato respinto, sblocco della Home, navigazione verso Opportunità e nuova richiesta del codice alla ricarica. Nessun test su iPhone fisico.

## Come vedere la dashboard in locale

Da un checkout del branch, con Node 24, esegui i comandi seguenti. La cartella di partenza è la radice del repository.

```sh
cd apps/web
npm ci --ignore-scripts --no-audit --no-fund
npm run dashboard:dev
```

Apri [la Home locale](http://127.0.0.1:5192/). Per lavorare solo sulla dashboard bastano Vite e le dipendenze già dichiarate. Nessun account, Worker, migrazione, token o archivio operativo è necessario. Usa una scheda e dati di prova. Il comando serve l’interfaccia sulla macchina locale.

```sh
npm run dashboard:test
npm run dashboard:build
```

Il secondo comando esegue il controllo TypeScript del progetto web e crea `.dashboard-build/`. La build ordinaria continua a generare `dist/` a partire da `src/main.tsx`. Il test di isolamento verifica entrambi gli alberi di importazione.

## Prova guidata

1. Apri **Opportunità**. Cerca Mastercard, apri la scheda Strategy & Transformation Analyst e leggi le sezioni Analisi AI, Annuncio e Storico. I testi degli annunci sono brevi sintesi inventate.
2. Scegli **Da candidare**. La coda iniziale scende da 8 a 7. Le posizioni da candidare salgono da 2 a 3. La selezione della Daily resta la stessa.
3. In **Candidature** apri la nuova riga e prova **Ho inviato**. Solo dopo la conferma la demo registra un invio. Non parte alcuna candidatura dal portale.
4. Aggiungi un’attività per il 19 dicembre alle 16, verifica l’agenda in Home e ricarica. Se lo spazio locale è disponibile la modifica resta visibile.
5. In **Aziende** filtra le fonti parziali, apri Visa e segui **Vedi opportunità**. La copertura incompleta non chiude gli annunci mancanti.
6. In **Dati demo** scegli **Ripristina demo**. La conferma riporta la sola V2 React allo stato iniziale.

## Decisioni di prodotto

La Home conserva tutte le decisioni pendenti in ordine di priorità anche dopo giorni di assenza. Nessun limite numerico alla selezione per qualità. La Daily è una vista datata e mantiene visibili anche le opportunità già gestite. Gli annunci modificati in attesa di rivalutazione restano separati dalla coda. Scarti AI, scarti personali e chiusure sono distinguibili.

Il CRM separa intenzione e invio, conserva cronologia, fase, recruiter e note e alimenta l’agenda. Le note usano lo stesso spazio locale degli altri dati di prova. Evitare informazioni reali. Lo scarto individuale non modifica le regole del profilo. Le impostazioni modificabili in questa versione riguardano la lettura. I punteggi e le metriche storiche sono esempi fissi.

L’interfaccia riprende la V2 approvata. Quattro sezioni principali, sfondo bianco, font DM Sans locale con licenza OFL, loghi, tabelle compatte, dettaglio laterale e navigazione inferiore su schermi piccoli. Daily, Archivio, Monitoraggio e Impostazioni rimangono strumenti secondari. I feedback estetici sono rinviati.

## Mappa del codice

Tutti i moduli della demo sono in [src/dashboard-v2](../src/dashboard-v2/).

| Modulo | Responsabilità |
| --- | --- |
| App, Navigation, ui e base.css | Navigazione, stato, pannelli, icone, stili e conferme |
| Home, Panels, lists e presentation | Coda, filtri, ricerca, agenda, Daily e indicatori |
| Offers | Lista, dettaglio della valutazione, cronologia e archivio |
| Crm | Candidature, attività e inserimento manuale |
| Companies | Copertura di esempio per fonte, dettaglio aziendale e consumi |
| demo, types, registry e storage | Esempi, contratti locali, comandi, ricevute e validazione del salvataggio |

### Simulatore persistente del 19 dicembre

Dalla base [85054d0](https://github.com/giacodmr/job-watch-milano/commit/85054d028e6eb8a15f13a7ddb64457c67c5282b2), la versione statica `2183316d-56e1-4a8f-bb10-a5eb7647745d` usa il simulatore nel browser. Nessun binding cloud. Stesso indirizzo e stesso codice di accesso.

- [Archivio](../src/dashboard-v2/demo-db.ts) — IndexedDB `job-watch:demo:3`, un documento per origine e profilo. Il primo avvio importa lo stato valido da `job-watch:react:demo:2` senza ricostruire ricevute retroattive. Dopo l'importazione la vecchia copia rimane inattiva fino al ripristino esplicito. Se l'archivio non è accessibile all'avvio, un avviso segnala una demo temporanea separata. In caso di errore durante una modifica la pagina segnala l’incertezza.
- [Servizio](../src/dashboard-v2/demo-service.ts) — Verifica le richieste della Daily e le decisioni. Tiene insieme evento, ricevuta e comando da verificare. CRM, preferenze, scarti e coda di candidatura usano lo stesso archivio come funzioni locali. Annullare una scelta ripristina la sola riga interessata con una nuova versione. Un ripristino completo crea una nuova generazione che invalida le vecchie schede.
- [Sessione](../src/dashboard-v2/demo-session.ts) — Rilegge le tre edizioni di esempio e il registro per alimentare le schermate. Controlla la ricevuta e la scelta corrente prima di confermare. Se si interrompe dopo la scrittura, alla successiva apertura verifica i comandi ancora in attesa senza ripetere la decisione. La scheda torna a leggere le modifiche quando riprende il focus, senza sostituire i dati di un editor aperto.
- Prova online in Chrome. Dopo il salvataggio di Mastercard le posizioni salvate sono passate da 2 a 3. Dopo ricarica e nuovo sblocco la posizione era ancora fra le salvate. Riportata a “Da decidere”, la Home ha mostrato di nuovo 8 da decidere e 2 salvate. Una ricevuta è rimasta nello storico. Pannello verificato a 390 × 844 simulati e sul desktop, Daily verificata dopo il ripristino della scelta.

L’archivio della demo è specifico del browser e può andare perso cancellando i dati del sito. Nessun trasferimento a D1, ChatGPT o ad altri dispositivi. Le ricevute visibili in Dati demo contano le due azioni del contratto sulle posizioni delle Daily, senza conteggiare le azioni locali.

## Contratto da verificare prima del collegamento reale

Il registro della demo accetta comandi da due canali simulati, dashboard e chat. Riceve un ID operazione, un ID posizione, una revisione del testo e una versione della decisione personale. I test coprono ripetizioni, conflitti, conferma di invio e conservazione delle note. Le ricevute non duplicano i dati di contatto. Il controllo completo del contenuto di un comando CRM ripetuto riguarda l’ultima modifica. Le ricevute più vecchie usano solo i metadati. Le regole di annullamento della demo restano locali.

| Ambito | Demo | Prossima integrazione proposta |
| --- | --- | --- |
| Identità e Daily | Giorno di dicembre e ID sintetico | ID di edizione, ordine esposto, riferimento stabile e revisione. Risolvere “la seconda” nell’edizione effettivamente vista |
| Valutazione | Fit, retribuzione d’esempio, ragioni e sintesi | Leggere validità, provenienza e campi disponibili. Testo integrale solo su richiesta autorizzata, con stato esplicito quando non disponibile |
| Stato personale | Snapshot in un singolo browser | Registro autorevole condiviso, versioni, ricevute persistenti e risoluzione dei conflitti. Riconciliare le scelte precedenti prima di ogni migrazione |
| Copertura | Una fonte per azienda, quote simulate | Associare tutte le fonti attese. Distinguere budget interno e quota residua effettivamente misurata |
| Chat e notifiche | Test di comandi puri e pannello locale | Dimostrare lettura e scrittura autorizzate da entrambi i canali, poi verificare la consegna e prevenire doppioni |

## Prova di compatibilità con la Daily di dicembre

[Daily Python alla revisione esaminata](https://github.com/giacodmr/job-watch-milano/blob/af24692b4f8eb44624bb7fc3334f697b93f5c8e2/jw_backend/daily.py) · [Lettore TypeScript](../src/dashboard-v2/daily-preview.ts)

Il lettore è un modulo puro in prova, separato dalle schermate. Riceve un oggetto già disponibile. Non effettua richieste o scritture. La UI continua a usare le fixture.

- Un risultato nullo significa edizione indisponibile. Un’edizione vuota e parziale resta una risposta valida e distinta.
- Il compenso resta testo. Una cifra riferita alla retribuzione complessiva non diventa RAL fissa. Il lettore esclude link e campi non previsti.
- Per gli annunci il cui stato è cambiato o chiuso, il lettore rimuove il giudizio ormai superato. I record salvati e quelli già gestiti restano separati. Il conteggio delle posizioni gestite può essere presente senza i singoli dettagli.
- La preview esaminata non espone la coppia ID e revisione. Vietato dedurre l’identità dal titolo, dall’URL o dalla posizione nell’elenco. Nessuna azione è associata alle righe lette.

## Verifiche precedenti al contratto del 19 dicembre

| Verifica | Esito |
| --- | --- |
| Installazione | Node 24, dipendenze del lockfile, npm ci con script di installazione disattivati |
| npm run dashboard:test | 25 test superati su registro, viste, persistenza, isolamento e formato Daily |
| npm run dashboard:build e npm run build | TypeScript strict e due build Vite riuscite. Controllo degli import con esbuild |
| Interoperabilità locale | Quattro risposte prodotte dalla funzione preview di af24692 su SQLite in memoria, con modulo di trasporto simulato e dati sintetici. Nessuna edizione, edizione parziale vuota, edizione pronta e storico per data letti correttamente dal modulo TypeScript. Prova manuale distinta dai test Vitest |
| Desktop 1363 × 936 | Ricerca vuota e per azienda, conferma di invio, attività nel CRM, agenda dopo ricarica, inserimento esterno con nota, fonte parziale, filtro e ripristino |
| Mobile simulato | Home e pannelli a 390 × 844 e 320 × 725. Aziende e Monitoraggio a 575 × 810. Navigazione inferiore, azioni, ritorno del focus con Escape e Archivio verificati. iPhone fisico ancora da verificare |

Per le regressioni storiche sono state eseguite le suite Vitest di apps/web escluso tests/candidature-browser.test.ts. La copia iniziale della sola web app era priva dei sette moduli Python richiesti dalle fixture. Dopo averli recuperati dal commit base, le quattro suite interessate (model-c, model-c-importer, model-c-m47-continuous e sync) sono passate con 106 test su 106, compresi i 30 cicli simulati. La riprova locale ha usato tre worker e timeout CLI di 60 s per i test e 120 s per gli hook, senza modifiche alla configurazione del repository.

La suite storica non è certificata interamente. Il test di capacità con 8.000 letture ha perso la connessione al processo locale di Miniflare anche alla riprova. Non sono stati ridotti carico o soglie nel repository. I due test browser preesistenti di Candidature sul vecchio Worker non sono stati eseguiti. La verifica automatica ha bloccato la sequenza Wrangler locale dopo aver rilevato un tentativo di connessione a workers.cloudflare.com. Non risultano conferme di accesso remoto riuscito. Non considerare verificate le migrazioni locali o il dry-run del Worker in questa sessione.

## Ripresa del lavoro

La base analizzata è [main 78c3983](https://github.com/giacodmr/job-watch-milano/commit/78c39838095d6959faad765585648238018e5fa8). Il primo commit applicativo è [8fd16b0](https://github.com/giacodmr/job-watch-milano/commit/8fd16b04796a06c3e528158fb8661e913025cfdc). Le PR 66, 67 e 68 sono indipendenti dalla V2. Verificare sempre gli HEAD aggiornati e il mandato prima di modificare il perimetro.

Il [contratto di integrazione jw.dashboard/1](DASHBOARD_V2_CONTRACT.md) ora copre riferimenti stabili, salvataggio, registrazione di un invio e recupero da entrambi i client simulati. La demo conserva lo stato locale. Il recupero simulato è verificato. Il prossimo passo proposto è definire gli stati personali Da candidare e Scartata e le transizioni CRM prima di collegare un servizio reale.

Durante la Fase 3 del 19–20 dicembre mantenere il lavoro isolato. L’autorizzazione per la demo statica esclude il sito preesistente, task, collector, dati reali, workflow e PR del collaudo. Nessun merge. Budget aggiuntivo 0 €.
