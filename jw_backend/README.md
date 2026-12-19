# Job Watch · Backend D1 isolato

Base analizzata `f275d41d0f474753e16e09247d303845bed58c20`. Questo pacchetto Python è indipendente dai pilot, dalla web app e dal flusso di produzione. Non registra workflow, non avvia raccolte e non invia candidature. Python 3.11+ con dati IANA Europe/Rome e SQLite 3.38+ con funzioni JSON.

## Quattro verifiche offline sulla PR #67

Il ramo `codex/jw-offline-ad-20261219` parte da `5f07c61c64e15993e9fb95ca7322ff04b37c0c47` e conserva lo schema 0011. La prova su due giorni resta fissata alla PR #66. Questi sviluppi non comportano attivazioni, invii, cambi di calendario o modifiche ai dati della prova.

- [A · Risposte e correzioni](READER_REPAIR.md) descrive il recupero delle sole righe malformate e la conferma del lotto completo.
- [B · Ripresa Workday](WORKDAY.md) documenta il secondo tentativo dopo un 429 e i limiti dei filtri per città.
- [C · Finestre e quote](WINDOW_PLAN.md) distingue un’apertura utile da un controllo dopo l’avvio. Esempio locale con `python3 -B -m jw_backend.window_plan --demo`.
- [D · Daily privata](DAILY_FORMAT.md) descrive il formato Markdown. `python3 -B -m jw_backend.daily_format` stampa una selezione inventata.

## Sviluppo offline separato dalla Fase 3A

Il ramo `codex/jw-offline-3b-20261219` parte da `b412f1d208ca175d906c2afaf3c04bb98fb94f2d` della PR #66. Il collaudo del 19–20 dicembre usa ancora quella versione e lo schema 0010. Le modifiche qui descritte sono solo per la valutazione offline. Non aggiornare il database del collaudo in corso.

- [Capacità e aziende proposte](LOAD_LAB.md) descrive due giorni sintetici su 30 e 89 fonti. Eseguire `python3 -B -m jw_backend.load_lab` in un processo dedicato.
- [Benchmark dei lettori](FIT_BENCHMARK.md) spiega come produrre 25 casi ciechi e correggere le risposte. Il codice non chiama modelli.
- [Risultati e riproduzione](HANDOFF.md) riporta i confronti con il codice precedente, i test di recupero e i limiti.

Il percorso ottimizzato richiede lo schema fino alla nuova migrazione 0011. Nelle prove locali applicare tutte le migrazioni a SQLite in memoria. Questa versione legge il cursore insieme alla prenotazione della fonte. Un’unica istruzione registra l’avanzamento o la fine della pagina e aggiorna i contatori. Le scritture dei singoli annunci precedono questo passo e mantengono le protezioni di ripresa preesistenti. I campioni con tetto restano esclusi dai contatori degli inventari completi.

Per Workday, il processo distanzia di almeno un secondo gli avvii di pagina e dettaglio verso lo stesso host. È un parametro sperimentale, indipendente dalle scadenze persistenti imposte dai 429. Si applica alle richieste avviate dal codice del percorso paginato nel singolo processo. I tentativi interni del client HTTP e gli altri processi restano fuori da questa misura. Un totale positivo diverso durante la paginazione produce copertura parziale con codice `INVENTORY_DRIFT`. Un totale azzerato dopo la prima pagina resta gestito secondo il comportamento già supportato di Workday.

## Stato storico della Fase 3A · Prova incrementale di due giorni

Il percorso di prova usa `scale.js` come ingresso del supervisore privato, `scheduled.js` come trasporto e `scheduled.scale` con lo stesso supervisore della Daily. Migrare fino alla 0010. Le modalità precedenti restano separate. La prova non avvia servizi all'importazione.

- Una sola coppia temporanea D1/KV. Controllo di nome e impronte degli identificativi prima di usare o rimuovere le risorse. In modalità scale le JD conservate sopravvivono al cambio di giorno, con scadenza di sicurezza il 21 dicembre alle 12 italiane. Pulizia ordinaria degli scarti a fine edizione e cancellazione finale della coppia anche per esito parziale.
- Dieci fonti, mercati del registro, senza campionamento. Prima le bacheche più piccole, poi Workday e Amazon. I turni possono accorpare fino a sei pagine Workday poco dense, ciascuna con il proprio checkpoint. Con venti elementi in attesa il lettore può iniziare prima della fine degli inventari. Nessuna modifica alle soglie.
- Otto finestre massime per giorno, intervallo minimo 1.850 secondi. Una finestra smette di avviare nuovi passi dopo 540 chiamate dati, 12 richieste al lettore o 20 minuti. Protezioni rigide a 720 chiamate dati per finestra, 500 ogni cinque minuti e 25 minuti, oltre ai controlli del budget. Le operazioni di configurazione e verifica sono separate. L'aggregato GraphQL copre entrambi i giorni a partire dal 19, con margini per ritardo delle misure. Il residuo REST effettivo non è esposto. In caso di misure insufficienti, anomalie d'identità o integrità, fermare il ciclo. Su sovrapposizione, backoff o esaurimento di finestra, rileggere lo stato alla finestra successiva.
- `jw_scale_window` registra le finestre ammesse e le misure confermate del connettore. Un turno interrotto può avere consumi sconosciuti. `jw_scale_source` registra tentativi di pagina, 429 segnalati alla raccolta, secondi di elaborazione e righe di inventario riconciliate. Le pagine non sono necessariamente richieste HTTP distinte. Se pages e checkpoints divergono, il dato è incompleto. I conteggi per fonte in area possono contenere sovrapposizioni fra mercati. Il totale univoco fa fede in jw_progress.
- La chiusura confronta le edizioni per data, le selezioni storiche, gli esiti delle fonti, le ricevute, lo stato della coda e gli oggetti KV. La seconda giornata è incrementale solo se la prima è stata consolidata sullo stesso database. Una raccolta parziale non dimostra copertura piena. Le misure del weekend non rappresentano il normale carico dei giorni lavorativi. Nessuna stima automatica su 89 fonti.

Verifiche locali aggiuntive con `node jw_backend/test_scale.js` e `/usr/bin/python3 -B tools/offline_unittest.py jw_backend.test_scale -q`. Le date e gli orari consentiti dal trasporto sono limitati a questo esperimento. Non riusare i permessi o il namespace per altri scopi.

## Esercizio quotidiano su stato persistente

Applicare in ordine le migrazioni da 0001 a 0010 prima di usare questa versione. Per un aggiornamento dalla 0008 applicare 0009 e 0010 a processi fermi. La migrazione non ricostruisce selezioni dai dati correnti. Una vecchia edizione chiusa senza fotografia segnala storico indisponibile. Per un'edizione aperta durante l'aggiornamento i contatori precedenti restano ignoti.

Dal processo privato descritto in «Esecuzione isolata» usare [operations.py](operations.py). Esempio di integrazione con un trasporto del lettore già isolato, senza registrare la risposta su stdout.

```python
from jw_backend import operations

routes = operations.routes_for(["Amazon", "Qonto", "Adyen", "Roland Berger", "Scalapay"])
result = operations.supervise(host, routes, read=reader_transport, steps=32)
```

- Il supervisore fidato crea `host` con `runner.remote` e preflight effettivo. Il callback di trasporto riceve il pacchetto e l'indice del tentativo a partire da zero. Restituisce la riga jw.fit.1. Non eseguire codice fornito dal lettore. Senza callback, il comando `daily` con un `--company` per azienda avanza fino alla richiesta di valutazione o al primo arresto. Usare il canale `reader` separato e richiamare `daily`. Il comando `monitor --day YYYY-MM-DD` restituisce le metriche. Stessi due descrittori privati delle altre azioni.
- Una sola edizione aperta. Si riprende la giornata originaria anche dopo mezzanotte. La chiamata successiva può aprire oggi. Conservare il manifesto fino alla chiusura. Una presa del supervisore dura 300 secondi, rinnovata per passo. Le prenotazioni delle fonti, delle JD e dei pacchetti restano indipendenti. Nessuna attesa attiva tra finestre.
- Selezionare solo estrattori misurabili. Nessun tetto a cinque fonti o venti annunci per edizione. Il limite di venti riguarda il singolo gruppo di lavoro. Per il turno di raccolta ordinario dimensionare il budget anche per 20 testi da 131072 byte più riferimenti, dettagli, query e margini. I feed singoli grandi vengono riletti e confrontati tramite impronta prima di proseguire. Una divergenza produce copertura parziale. Le sorgenti con testo integrato usano la riga verificata. Per le altre si ricontrolla il dettaglio ogni giorno per cogliere modifiche al solo testo. Una ripresa nella stessa edizione riusa il controllo già registrato. A parità di contenuto e metadati non si riscrive in KV né si richiede un altro giudizio.
- La 0009 scrive nella stessa transazione di chiusura solo le selezioni, con id, revisione, quattro campi descrittivi e sei campi del giudizio. Nessun riferimento KV, testo integrale o prova letterale. L'anteprima per data funziona anche dopo la consegna. `current_state` segnala revisione originale, cambiata o chiusa. Salvataggi e candidature correnti restano separati in `saved` e `already_handled`. Una URL storica non dimostra che la posizione sia ancora aperta. Il riepilogo senza data omette le candidature già gestite.
- Il controllo giornaliero mantiene in modo transitorio le identità osservate in area, poi solo conteggi aggregati e selezioni. `fresh`, `modified` e `unchanged` distinguono identità nuove o riaperte, cambiate e invariate. `available` conta i testi verificati nel ciclo anche dopo lo scarto. `evaluations` include `second_reads`. `consumed` somma i turni contabilizzati per data con le riserve di controllo, esclusi preflight, operazioni globali, canali esterni e turni incerti. `caps` riporta i massimali prudenziali dell'ultima misura, non il saldo. L'ammissione effettiva sottrae le prenotazioni condivise e conserva gli addebiti incerti. Il giorno di quota UTC e la data della Daily sono distinti.
- Lo stato `complete` richiede chiusura e copertura verificata. `partial` mantiene gli esiti e distingue fonte incompleta e JD esaurita. Dopo i tentativi previsti una JD non disponibile resta recuperabile come `unavailable`. Non equivale a uno scarto. `processing`, `busy`, `evaluate` ed `expired_batch` richiedono un'altra attivazione o il lettore. `backoff` e `missing_jd` riportano il termine utile in secondi Unix. Al massimo tre risposte per lotto e attivazione. Su conferma incerta si ripete una volta la stessa risposta e si verifica la ricevuta. `invalid_reply`, `temporary_error`, `unconfirmed` e `quota_paused` mantengono lo stato persistito. Ripartire da una misura valida dopo la scadenza applicabile. `integrity_error` e `failed` richiedono verifica della causa. Nessun recupero automatico forza un risultato. `more_cleanup` indica un ulteriore passaggio di manutenzione consigliato.
- Per l'esercizio si propone un'unica task ricorrente con finestre di ripresa e verifica di `next_attempt`. Una sola esecuzione mattutina non coprirebbe i 429 lunghi. Non sono stati configurati timer permanenti. L'orario di avvio e i consumi ChatGPT restano da misurare.

### Collaudo autonomo da autorizzare

L'opzione `operation=acceptance` di scheduled.js usa il supervisore quotidiano con perimetro di prova e preflight temporaneo. Solo su risorse Free vuote, con un commit fissato e un operatore autorizzato. Il connettore non espone il residuo REST completo. Il tetto locale non va esteso al servizio persistente. Possibile una sola continuazione interna per attesa o JD mancante entro 25 minuti dalla misura iniziale, senza aumentare quote o durata del preflight di 30 minuti. L'host deve mantenere il processo in vita. La prova richiede `accepted=true`, 15–20 identità, cinque fonti con codice SAMPLE, ricevute coerenti, nessuna pendenza e verifica esterna di integrità e pulizia. La copertura del campione resta parziale. Un esito tecnico dello scheduler non prova il risultato applicativo. L'opzione storica senza `acceptance` mantiene il pilot precedente.

Le verifiche di accesso riguardano il socket Linux, le operazioni ammesse e il formato delle risposte. Il codice non può revocare alla task i permessi del connettore generico. Per l'esercizio continuativo serve un'identità tecnicamente limitata al protocollo del lettore o un trasporto equivalente dimostrato. Nessun Worker aggiunto senza un metodo di autenticazione verificato.

Riferimenti Cloudflare verificati il 19 dicembre 2026 per [D1](https://developers.cloudflare.com/d1/platform/pricing/), [dimensioni](https://developers.cloudflare.com/d1/platform/limits/), [KV](https://developers.cloudflare.com/kv/platform/pricing/) e [API](https://developers.cloudflare.com/fundamentals/api/reference/limits/). Restano i margini di budget.py. Per cinque testi una sola verifica D1 di disponibilità per lettura sostituisce cinque richieste. Ogni oggetto KV viene ancora controllato per revisione, dimensione e digest. Dopo le DELETE confermate basta una sola cancellazione D1 per gruppo.

## Runner privato e pilot limitato del 19 dicembre 2026

Il punto di ingresso per la CLI privata è [runner.py](runner.py). La PR contiene il codice. Nessun servizio o calendario viene avviato all'importazione. Il collaudo notturno ChatGPT già riuscito riguardava il protocollo semantico su dati inventati. Una prova interattiva successiva ha collegato il codice Python a D1 e KV temporanei su dati reali. I risultati e i limiti sono in [HANDOFF.md](HANDOFF.md). La successiva task diurna ha letto una JD da KV e confermato una decisione su D1 senza operatore. Il connettore generico ha poteri più estesi del protocollo di lettura. Il runner ha accettato quella decisione in una fase separata. Il successivo campione su 18 annunci ha collegato davvero task, runner e backend remoto. Ha richiesto un intervento sul lettore e una ripresa. La convalida su un solo commit senza interventi e la separazione tecnica dei permessi restano aperte. I tre inventari Workday hanno risposto al secondo controllo, con 429 ancora presenti sui dettagli.

### Prova singola nell'ambiente della task

[scheduled.py](scheduled.py) riusa shortlist, pages, prenotazione 0005, archivio, lettore, validazione, SEAL e anteprima. [scheduled.js](scheduled.js) è l'adattatore dell'operatore per questo ambiente di prova. Richiede un checkout da commit GitHub immutabile, Python con requests, processo interattivo privato e connettore Cloudflare già autenticato. Non è un Worker da pubblicare. Nessuna credenziale è inviata a Python o al lettore. Il connettore mantiene comunque privilegi più ampi di quelli necessari. Il controllo dei percorsi nel codice non sostituisce una credenziale con permessi limitati.

L'operatore prepara prima un database vuoto migrato e un namespace temporaneo sul piano Free confermato. Controlla l'utilizzo giornaliero aggregato e applica margini per ritardo delle misure, spazio e altre attività. Il connettore non espone l'header del residuo REST. Per il solo esperimento isolato si impone quindi un limite locale separato fino a 490 chiamate dati, di cui al massimo 420 query, 20 PUT, 120 GET e 20 DELETE. Il tetto è una misura prudenziale, non una conferma della disponibilità effettiva del token. Il controllo ordinario in usage.snapshot rimane invariato. Il trasporto si ferma su errore o risposta non confermata.

La task parte senza annunci precaricati. Cinque fonti, massimo quattro identificativi per fonte. Il lettore riceve estratti privati con riferimenti numerati. Risponde con una riga per posizione nell'ordine ricevuto. I dieci valori sono punteggio, motivazione, indice intero di un passaggio della posizione, competenze, anzianità, retribuzione, direzione, sfida, ostacoli e crescita. L'indice sostituisce la trascrizione manuale solo nel trasporto della prova. Un eventuale undicesimo oggetto può usare esclusivamente le opzioni definite in scheduled.DEFAULTS. Il backend ricostruisce il formato jw.fit.1 e convalida le prove sul testo completo in KV. Il test richiede un campione di 10–20 identificativi, ricrea il primo pacchetto da D1 e KV, ripete la prima conferma, legge due volte l'anteprima e pulisce i documenti eleggibili. L'eliminazione finale delle due risorse è compito dell'operatore dopo la verifica. Nessun invio o attivazione ricorrente. Si tratta di una prova senza storico, inadatta a stimare la frequenza giornaliera di nuovi annunci o la percentuale di scarti errati.

### Scelta del collegamento

Un solo operatore Python temporaneo conserva i privilegi. D1 coordina le edizioni e KV conserva le JD. Il processo di lettura può chiedere un lotto e restituire la risposta. La Daily si consulta per data nel canale privato dell'operatore. Nessun pacchetto in Git, artifact di passaggio, secondo database o webhook pubblico.

| Opzione | Costi, tempi e manutenzione | Decisione |
| --- | --- | --- |
| Connettori GitHub e Cloudflare | Già disponibili per ispezione e prove interattive. Cloudflare limita le destinazioni alle proprie API. La sessione dispone di operazioni più ampie di quelle di un valutatore. Una singola scrittura autonoma è riuscita sul DB di prova. Il permesso effettivo non è limitato a quella query. | Usarli per preflight e prove autorizzate. Non affidare al lettore un esecutore SQL. |
| Runner Python effimero | Riusa parser, D1 e KV. REST comporta latenza per ogni operazione, circa tre richieste aggiuntive per misura. Richiede rete verso gli ATS, segreti del solo operatore, isolamento e un host a costo verificato zero. | Implementato come processo a turni. La disponibilità di un host con tutti questi requisiti resta da provare. |
| Worker autenticato e limitato | Può separare un client remoto dal database. Workers Free ha 10 ms CPU, 50 subrequest per invocazione e 100.000 richieste al giorno. Richiede una vera identità client utilizzabile dalle task, oltre a rilascio, binding e manutenzione. | Niente deploy. Valutarlo come ingresso solo se la task dispone di un client autenticabile e il processo privato non è raggiungibile. Non duplicare il collector in JavaScript. |
| Actions | Utile per CI e, con disponibilità dei minuti gratuiti verificata, per un collector a durata limitata. Lo scheduler può ritardare o perdere eventi. Il job è temporaneo e non offre di per sé un canale verso ChatGPT. | Lasciare la CI esistente. Nessun cron di produzione, workflow o segreto aggiunto. |

Riferimenti controllati il 19 dicembre 2026 su [task, permessi, orari e limiti](https://help.openai.com/en/articles/10291617-scheduled-tasks-in-chatgpt), [GitHub schedule](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule), [Workers](https://developers.cloudflare.com/workers/platform/limits/), [D1](https://developers.cloudflare.com/d1/platform/limits/), [KV](https://developers.cloudflare.com/kv/platform/pricing/) e [header REST](https://developers.cloudflare.com/fundamentals/api/reference/limits/). Una task puntuale può iniziare oltre la finestra indicativa. Il numero di task disponibili dipende dal piano. L'account deve consentire ogni operazione senza richieste interattive per dichiarare autonomia.

### Esecuzione isolata

1. Prima di un pilot autorizzato verificare Workers Free, assenza di checkout, limiti, account e identificativi dedicati. Usare un D1 vuoto con le migrazioni fino alla 0010 e un namespace KV dedicato. Le risorse precedenti restano escluse. Il modulo non crea, migra o distrugge risorse.
2. Il supervisore fidato chiama `runner.remote` oppure `python -B -m jw_backend.runner ACTION --day YYYY-MM-DD --config-fd N --channel-fd M`. Servono due descrittori ereditati distinti, maggiori di 2. Il primo è una pipe privata JSON chiusa a fine configurazione. Il secondo è il canale di risposta privato, mai stdout di un job. Non inserire segreti in comandi, cartelle condivise, log o prompt.
3. Il JSON del supervisore contiene `account`, `database`, `namespace`, `d1_token`, `kv_token`, `analytics_token`, `reader_uid`, `plan`, `margin` e `units`. Le credenziali sono fornite all'operatore dal gestore dei segreti. Usare permessi minimi separati per query D1, valori KV e letture GraphQL e inventari. `plan` è un'attestazione esterna verificata di workers_free. `margin` descrive riserve ulteriori, `units` contiene preventivi budget.Units per tick, next, answer, maintain e preview. Dimensionarli su misure del pilot. Per quattro JD al limite prevedere almeno 4 PUT e 4 × (131072 + 118) byte, oltre alle eventuali riparazioni. Un gruppo di cinque richiede fino a 5 GET per presentazione e altri 5 per conferma. Includere API, D1, inventario, dettagli e margini per errori.
4. `advance` rilegge l'edizione aperta e riprende anche quella del giorno precedente a parità di configurazione. Pianifica una sola volta e avanza per massimo 12 turni per invocazione. Si ferma per valutazione, attesa, integrità, tentativi esauriti, chiusura o limite di turni. Il supervisore riparte dal giorno restituito. Una richiesta per una data già chiusa non ricrea l'edizione.
5. Con `evaluate` aprire un canale `reader` per ogni richiesta. Su Linux il supervisore passa un socket AF_UNIX connesso a un processo distinto, senza privilegi e senza accesso ai segreti. L'operatore verifica il peer con SO_PEERCRED. Un socketpair creato dal solo operatore prima del cambio di utente non identifica correttamente il lettore. Consentire solo NEXT e una riga di risposta come in [EVALUATOR.md](EVALUATOR.md). NEXT recupera il lotto ancora valido dopo un'interruzione. Una replica identica restituisce la ricevuta. Su esito incerto riconciliare prima di chiedere altro lavoro. Un risultato null richiede un nuovo controllo di stato. Usare un solo lettore per questa prova.
6. Il socket autentica processi locali sullo stesso host cloud. ChatGPT Scheduled Tasks non dispone qui di un collegamento dimostrato a quel socket. Occorre un adattatore fidato dell'host o una app autenticata e limitata con gli stessi due comandi. La disponibilità dei connettori generici in chat non prova questa proprietà. Non aggirare il problema passando chiavi Cloudflare a ChatGPT.
7. `status` legge fonti, pagine in corso, offset, totale del segmento, errori, scadenze, recuperi ed edizione. `preview` per data include la copertura e non cambia lo stato di consegna. L'API Python senza data mantiene la prima edizione pronta. `maintain` elimina fino a 20 oggetti eleggibili e rimuove i contatori e le ricevute scadute. Ripetere entro il budget se il lotto è pieno. Su PAUSED attendere il ripristino del prerequisito. Su UNCONFIRMED riconciliare lo stato persistito. Non esiste un invio esterno.

### Misure e paginazione

[usage.py](usage.py) usa GraphQL per le righe D1 del giorno UTC, le operazioni KV e il massimo spazio per namespace. Controlla tutti i DB e i namespace visibili, la dimensione del DB e il residuo Ratelimit sul catalogo REST. Il registro 0005 continua a prenotare atomicamente. La misura di account comprende anche questo progetto e può conteggiare due volte parte del consumo. È una stima prudenziale con ritardo di telemetria, non una garanzia di capienza. Le tre chiamate di preflight precedono la prenotazione. Tenerne conto nel margine. Se l'account è inattivo, un nuovo namespace è assente dalle statistiche, il catalogo è troncato o manca l'header, il turno si ferma. Verificare anche la quota del token effettivamente usato se diversa da quella del lettore analytics.

[pages.py](pages.py) usa un passo per pagina Workday o SmartRecruiters del campione e per scoperta o pagina di località Amazon. Il cursore contiene posizione, totale, segmento e impronte degli identificativi. È aggiornato e rilasciato atomicamente dopo la scrittura degli annunci. Un arresto precedente ripete la pagina, le impronte già confermate evitano la seconda PUT. Un 429 conserva la scadenza. Totali incompatibili, duplicati nello stesso segmento, pagine mancanti e dati non verificabili impediscono la certificazione di completezza. Il conteggio osservato riguarda le osservazioni, una posizione Amazon può apparire in più segmenti. La chiave stabile rimane unica nel backend. Nessuna garanzia di snapshot dell'ATS se l'ordine cambia senza variazione del totale. Gli altri adattatori conservano la granularità originaria.

### Misura del campione

Il comando `advance` senza opzioni usa `shortlist()` con le cinque aziende iniziali. Mastercard, Visa e Nike usano Workday, Amazon usa Amazon Jobs e Prima usa la lista ufficiale italiana. La località effettiva segue le aziende attive, quindi Londra resta esclusa per Nike e Visa. Quattro identificativi per fonte al massimo, prenotati prima del dettaglio e conservati tra tentativi. Per Prima anche le sonde di località sono limitate ai quattro collegamenti. Ordine di arrivo, nessuna selezione basata sul giudizio. Il campione può rimanere sotto dieci e va dichiarato insufficiente in quel caso. Un esito SAMPLE è sempre parziale.

Per un campione autorizzato diverso specificare da una a cinque aziende distinte con opzioni ripetute, per esempio `--company "Roland Berger" --company Qonto --company Scalapay`. Sostituiscono il gruppo iniziale. Ripassare lo stesso elenco a ogni ripresa. Sono ammessi anche Wise, Adyen e N26. Massimo 20 identificativi per edizione. Il comando non modifica il registro operativo.

- Roland Berger e Wise usano pagine pubbliche SmartRecruiters fino a 100 record. L'offset avanza anche attraverso pagine senza località di interesse. La Daily punta al sito carriere e non all'API JSON.
- Adyen, Scalapay e N26 usano il collector Greenhouse con controllo del totale e del risultato prima della scelta degli slot. Un errore non autorizza il passaggio di tutte le righe parziali.
- Per Qonto solo il pilot sostituisce la mappa Lever con la [bacheca Ashby](https://developers.ashbyhq.com/docs/public-job-posting-api). La risposta contiene già le JD. Si considerano le sedi secondarie, il flag pubblico, l'identità e il collegamento ufficiale. Le descrizioni rimangono in memoria nel turno e solo quelle selezionate e ammissibili passano a KV. Un recupero successivo legge di nuovo la bacheca, contabilizzando una richiesta di dettaglio. Un elenco vuoto non prova che le offerte siano chiuse. Nessun collegamento automatico fra vecchie e nuove identità.

Misurare separatamente ATS raggiunti, numero di identificativi, filtri prima del download, JD disponibili e mancanti, errori, tentativi, secondi e quote. Confrontare prima della cancellazione anche i filtri deterministici con una lettura indipendente, includendo i dubbi Amazon e i requisiti preferenziali. `compare_sample(turn, day, reference)` riceve in memoria 10–20 chiavi e giudizi booleani indipendenti, restituisce TP, TN, FP, FN e irrisolti. Su DB dedicato vuoto contare solo chiavi del campione. Non usare il medesimo punteggio come verità di riferimento. Provare una ripartenza durante la raccolta e una dopo la presentazione, poi verificare ricevute e anteprima unica. Le metriche del campione non stimano il richiamo sull'universo delle 207 aziende.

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
- SEAL può chiudere dalla mezzanotte locale quando fonti e coda sono risolte. SEND resta vincolato alle 09:00 italiane. I lavori history non bloccano e gli esiti positivi entrano nella prima edizione utile. NEXT individua un'edizione pronta anche dopo le 09:00. Leggere REPORT e verificare la cardinalità tramite SEND prima dell'invio esterno. Se una rimozione ha cambiato l'elenco, SEND blocca l'invio e occorre riconciliare. UNKNOWN richiede una verifica esterna del token, CONFIRM registra la conferma. Nessuna rispedizione automatica per esiti incerti. Non è integrato alcun canale di notifica.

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

`details.details` riutilizza le rotte e la pulizia HTML del progetto. Legge Workday, Greenhouse, Lever e SmartRecruiters solo da endpoint ricostruiti dalla mappatura, con controllo di identità, senza redirect. Un 429 congela il dettaglio per host e il collector applica la sospensione della fonte. Risposte non verificabili, testi inferiori a 120 caratteri normalizzati o rotte non supportate restano senza JD. Per Amazon, la raccolta paginata prova prima i tre campi completi della stessa riga ufficiale, senza registrare la risposta nel cursore. Verifica identificativo, titolo e URL, rifiuta il riassunto e richiede entrambi i gruppi di qualifiche. In alternativa mantiene il controllo sulla pagina. In caso di JD mancante nel campione milanese, il recupero consulta la prima pagina dell'inventario, limitandosi alle revisioni già prenotate con identica impronta, senza creare altre osservazioni. Un'identità non ritrovata resta mancante. Per le pagine di Amazon, Prima e SuccessFactors il lettore richiede HTTPS, host e percorso ammessi. Sui template Amazon con intestazioni verifica il titolo e il Job ID della pagina, poi legge Description, Basic Qualifications e Preferred Qualifications fino a Job details. Su Prima verifica canonical, titolo, datore e introduzione del JobPosting e legge la sezione visibile della descrizione, inclusi requisiti e retribuzione quando presente. Il solo JSON-LD di Prima nel pilot conteneva soltanto l'introduzione. Un template con intestazioni incomplete viene rifiutato. Per le pagine senza queste intestazioni e per SuccessFactors rimane la verifica di un solo testo JSON-LD coerente con titolo e URL o identificativo. Le altre famiglie richiedono un lettore verificato. Il contratto alternativo è `load(job_key, job) -> str` o FileNotFoundError per un dettaglio assente. Gli errori di quota o di trasporto dell'archivio devono propagarsi. Non passare payload ATS interi.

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

Il canale del processo è descritto in apertura. L'accesso da una task cloud rimane da dimostrare. Per un collaudo senza token, siti, database esterni o dipendenze aggiuntive, seguire [EVALUATOR.md](EVALUATOR.md). Verifica offline del pacchetto dalla radice con `python tools/offline_unittest.py discover -s jw_backend -t . -q`.
