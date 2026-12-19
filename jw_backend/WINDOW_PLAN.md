# Pianificazione offline delle finestre scale

`window_plan.py` valuta se una nuova finestra del collaudo fissato può avanzare a partire da uno snapshot sintetico o già disponibile localmente. Il modulo non legge servizi, non scrive stato e non modifica il calendario. Riferimento analizzato `5f07c61c64e15993e9fb95ca7322ff04b37c0c47`.

```sh
/usr/bin/python3 -B -m jw_backend.window_plan --demo
/usr/bin/python3 -B tools/offline_unittest.py jw_backend.test_window_plan -q
```

## Decisione di ripresa

| Evidenza disponibile prima dello slot | Decisione |
| --- | --- |
| Stato persistito `integrity_error` o `failed`, inclusa una precedente finestra del collaudo | Stop. La scadenza di una lease non autorizza la ripresa. |
| Integrità, quote, storico delle aperture o attività da fare non confermati | Attesa di una verifica. Evitare di classificare lo slot come utile o garantito. |
| Flusso interamente in attesa, compreso HTTP 429 con `Retry-After` | Rivalutare al prossimo `next_attempt` solo dopo la fine del vincolo più lungo fra retry, sovrapposizione e lease. Se resta lavoro indipendente eseguibile, lo snapshot è `ready`. |
| Meno di 1.850 secondi dall'ultimo avvio, anche fra date diverse | Evitare l'apertura fino alla scadenza dell'intervallo. A 1.850 secondi esatti questo vincolo è soddisfatto. |
| Otto finestre già aperte per la data richiesta, o prima opportunità fuori dall'intervallo ammesso | Saltare gli slot residui per quella data. |
| Edizione sigillata e assenza confermata di documenti con `phase!='live'` | Saltare. Il controllo dei documenti è esteso a tutto il database temporaneo. |
| Edizione sigillata con documenti non live e margine confermato | La manutenzione dei documenti giustifica una finestra scale. |
| Lavoro pronto o retry arrivato a scadenza, con tutte le precondizioni soddisfatte | Proporre la ripresa. |

Per integrare una valutazione locale, passare uno `Snapshot` a `decide(now, snapshot)` usando secondi Unix. Gli intervalli fissati in `scale.js` sono il 19 dicembre 2026 dalle 16:00 alle 23:55 e il 20 dicembre dalle 04:00 alle 12:40 (UTC+1 fisso, estremo finale escluso). Il contatore di otto riguarda le righe per data richiesta in `jw_scale_window`. `starts_today` va fornito da uno storico confermato, conteggiando le finestre effettivamente aperte. `recent_start` è l'ultimo avvio confermato. `lease_until` è la scadenza di un blocco rilevante già osservato. `earliest` indica un vincolo temporale in secondi Unix e richiede una nuova lettura dello stato prima di decidere.

`operations.report` espone `next_attempt` nei casi di attesa e può restituire `reason='retry_after'`. In altri esiti `next_attempt` indica la scadenza della lease, come per `quota_paused` e `unconfirmed`. Trattare questi esiti come margine insufficiente, misura non confermata o necessità di verificare lo stato persistito, secondo il caso. Usare `headroom='confirmed'` soltanto con evidenza sufficiente sui controlli di catalogo, uso e riserva applicabili alla finestra. Se ereditiamo soltanto lo stato dell'ultima esecuzione, una lease scaduta o un timestamp trascorso indicano quando riesaminare lo stato. Il timer automatico in `scheduled.py` è specifico della prova `acceptance`. La modalità `scale` non lo usa. Il planner riguarda solo una nuova apertura. Le risposte a pacchetti già aperti seguono il percorso del runtime dentro la finestra originale.

La chiusura del collaudo resta un'operazione distinta. `scale.js` ammette `close` e `backup` dalle 13:00 UTC+1 del 20 dicembre e verifica l'assenza di `jw_control` attivi. `closing_inspection` riproduce questi due prerequisiti per l'ispezione. La verifica di identità, relazione fra D1 e KV, rimozione e riscontro sul catalogo resta nel percorso di chiusura del runtime. Un'edizione sigillata o una decisione `stop` non dimostrano che le risorse temporanee siano già state rimosse.

## Limiti e lettura dei contatori

| Livello | Limite applicato |
| --- | --- |
| Supervisore Python `scheduled.py` | Al controllo `room()` le chiamate devono essere `<540`, i pacchetti di lettura `<12` e il tempo trascorso `<1200` secondi. Il controllo è una soglia di prosecuzione. Una singola operazione già iniziata può attraversarla. Il supervisore riceve fino a 96 passi per invocazione e può proseguire sull'edizione corrente dopo aver sigillato quella precedente, se c'è ancora margine e la manutenzione è conclusa. |
| Harness JavaScript `scheduled.js` | Tetto locale per finestra di 720 operazioni aggregate e 1.500 secondi. Per tipo applica anche 720 query, 220 put, 220 get, 120 delete. Per le righe D1 richiede meno di 300.000 letture e meno di 15.000 scritture dopo la query. |
| Finestra mobile JavaScript | Il prossimo tentativo è rifiutato quando ci sono già 500 operazioni locali negli ultimi 300.000 ms. Gli eventi di esattamente cinque minuti prima escono dal conteggio. Le operazioni del preflight e di chiusura esterne a questo percorso, gli altri carichi dell'account e le richieste ATS non sono inclusi in questo contatore. |

`call_limits` richiede i timestamp completi e ordinati, in millisecondi, per calcolare il picco locale di cinque minuti. Con lo stesso totale sintetico di 550 operazioni, un burst genera un picco di 550 e una richiesta al secondo genera un picco di 300. Il burst rappresenta domanda ipotetica che il guard rifiuterebbe dalla 501ª operazione, se il contatore fosse attivo. Dal solo totale il picco rimane indeterminato. Anche con i timestamp completi del percorso locale, il picco dell'intero account richiede i dati delle altre richieste.

## Calendario fisso e piano adattivo

La simulazione confronta gli stessi 12 slot e mantiene fisse le osservazioni sintetiche, così il criterio di selezione si può verificare separatamente dagli effetti dell'avanzamento. Include lavoro pronto, sovrapposizione, un 429 prima e dopo la scadenza, margine insufficiente e ignoto, edizione sigillata con e senza manutenzione, limite giornaliero, retry oltre il termine e stop d'integrità. I tre casi di chiusura sono separati dal conteggio scale.

| Metrica della simulazione | Valore |
| --- | ---: |
| Accensioni del calendario fisso | 12 |
| Slot utili secondo il piano | 3 |
| Accensioni evitabili se il calendario potesse esprimere o accettare la decisione prima dell'avvio | 9 (75%) |
| Accensioni effettivamente evitate mantenendo il calendario fisso | 0 |

Con un calendario fisso già attivo, un eventuale controllo che esce presto può ridurre il lavoro dopo l'accensione solo se dispone di evidenza aggiornata. La demo non misura chiamate, costi, durata o quota risparmiata da questa uscita anticipata. Una verifica dello stato svolta da una nuova accensione va conteggiata a sua volta. Le decisioni del simulatore non autorizzano cambi di calendario, modifiche del runtime o esecuzioni esterne.
