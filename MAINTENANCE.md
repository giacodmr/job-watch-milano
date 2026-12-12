# Manutenzione Job Watch

`current_jobs_jw*.json` è lo stato ufficiale corrente in perimetro; `job_memory_jw*.json` conserva semantic/user/surfacing. Queue e analysis sono funzioni in memoria. `daily_worklist.json` è una proiezione piccola. JD recuperate just-in-time, senza cache versionata. `archive/vacancies_YYYY_MM.jsonl` contiene soltanto metadata storici compatti e non viene letto da collection, worker, Daily o certification.

La memoria conserva anche il fingerprint delle revisioni ammesse alla valutazione Daily. Una revisione ancora aperta e pendente mantiene la priorità quando il Collector la riclassifica come `STILL_OPEN`. Con copertura incerta resta in memoria e torna nella worklist quando è nuovamente verificata aperta. Una review valida o una scelta utente che sopprime l'annuncio la esclude dalla valutazione ordinaria. La chiusura verificata rimuove il marker. Il Worker esamina prima le revisioni pendenti della Daily e poi il resto della coda, applicando le priorità ordinarie in ciascun gruppo.

Prima di aggiornare gli inventari, i comandi `collect` e `amazon` richiedono la lettura di tutti i batch e il salvataggio dei pendenti. Se questa operazione fallisce, verificare l'integrità delle memorie e riprovare dopo il ripristino. Il controllo precede le richieste alle fonti.

La configurazione `companies_job_watch_v2.json` contiene `allowed_locations`. Le vecchie indicazioni descrittive `locations` non autorizzano London/Luxembourg. Per abilitarle modifica esplicitamente l'allowlist della società canonica; nessuna categoria CORE/SELECTIVE/TIER governa il filtro.

- London: Mastercard, Amazon, Prima Assicurazioni, American Express, Uber, Revolut, Satispay, EssilorLuxottica, Snam, Webuild, Campari Group (alias Campari).
- Luxembourg: Amazon, Mastercard, Ferrero.

Le ricerche italiane mantengono lo scope precedente. Le soglie esistenti sono 70 Milano/Roma e 80 London/Luxembourg, ora in `reporting_thresholds_by_geography`: nessuna nuova soglia inventata. Fonti che espongono soltanto link senza location possono ancora richiedere una richiesta alla pagina di dettaglio per leggere la location. Dopo quella verifica non parte alcun enrichment/analisi per le location escluse. Per inventory strutturati il filtro viene applicato nel loop metadata, prima di qualsiasi JD fetch del worker.

Settimanalmente leggi `partial_remediation` nell'audit. Priorità Amazon/Mastercard e mapping FULL con coverage PARTIAL; verifica adapter/paginazione/ID su fonte ufficiale senza promuovere label artificialmente. Source/record errors restano warning; batch errors bloccano solo il batch interessato. Le vacancy UNKNOWN non vengono dichiarate chiuse senza evidenza; le scelte attive con location ancora ignota conservano una minima riga UNKNOWN e la decisione.

I collector conservano `first_seen_at`, aggiornano `last_seen_at` e archiviano i CLOSED durante sync, con la stessa transazione che li rimuove dal current. Le memorie conservano tutte le decisioni pregresse, anche per vacancy chiuse, per evitare perdita di scelte e consentire deduplica su identità. Le vecchie UUID Amazon sono riconciliate al public job ID tramite URL; le scelte più recenti governano la proiezione e le originali restano intatte.

Tutti i writer usano il lock/journal locale. Gli append all'archivio registrano un offset nel journal: un crash ripristina l'offset e completa l'append senza duplicarlo. Gli snapshot worker includono soltanto current/memory del proprio batch, regole, routing e configurazione aziendale. Per checkouts Git diversi, il lock locale non basta: integra i quattro file disgiunti attraverso Git e mantieni la serializzazione Actions per la pubblicazione condivisa. Non sovrascrivere main da un vecchio checkout.

Controlli prima di pubblicare:

```sh
python preflight_job_watch.py
python validate_job_watch_inputs.py
python -m unittest -q
python job_watch.py sync
python validate_job_watch_state.py --strict
```

Per restaurare un checkout dello schema precedente, esegui esplicitamente `python job_watch.py migrate` prima del sync. L'upgrade verifica equivalenza e ownership prima di rimuovere il legacy; rifiuta stati misti e non sostituisce memorie già esistenti. Il modulo resta come upgrade testabile per restore/rebase e per i fixture permanenti; nessun reader legacy è attivo nel runtime. `state_migration_report.json` è un receipt freddo, con hash sorgenti, conteggi e decisioni irriconciliabili: non caricarlo nella Daily. ION Group esclusa conserva lì la sua scelta storica.

## Riduzione delle evidenze storiche

`python compact_job_memory.py` simula; `python compact_job_memory.py --apply` applica la riduzione sotto lock e in una sola transazione. È una manutenzione esplicita, non una fase aggiuntiva della Daily. Conserva complete tutte le identità presenti nel current (anche UNKNOWN), i loro alias URL e le scelte INTERESTED/TO_REVIEW. Per le altre review accorcia soltanto le evidenze verbose quando risparmia almeno 128 byte: esperienza/scope fino a 200 caratteri; requisiti fino a tre elementi per lista, ciascuno fino a 140 caratteri, con omissioni indicate. Non riscrive punteggio, rationale, anni obbligatori/preferiti, booleani di responsabilità, livello, esperienza finale, salary/fonti, L.68/99 o twin checks; identity/user/surfacing restano identici.

Una review abbreviata contiene `historical_evidence` con hash della decisione originale e riassunti estratti, senza inferenze nuove. Se torna aperta non vale come analisi corrente, anche con fingerprint identico. Il packet segnala `requires_full_jd_review`; triage e title-metadata vengono rifiutati finché non arriva una nuova decisione completa su JD. APPLIED/NOT_INTERESTED continuano a sopprimere l'identità.

Lo storage salva una sola copia dei testi semantic ripetuti nel `semantic_evidence` dello stesso batch; `{"$e":"hash"}` è un riferimento interno. `load_memory` verifica hash/referenze e ricostruisce gli esatti valori per i guardrail. Riferimenti mancanti/alterati bloccano il batch; nessun fallback interpreta evidenza assente come review valida. Le patch ChatGPT devono sempre contenere i normali campi completi e non riferimenti o receipt storici. Tutti i writer ricostruiscono il pool, eliminando testi non più usati. I file hanno un record per riga per ridurre indentazione e mantenere diff localizzati.

Il receipt `semantic_compaction_report.json` e [SEMANTIC_COMPACTION.md](SEMANTIC_COMPACTION.md) documentano misure e invarianti. Il testo originale abbreviato resta recuperabile nella storia Git; non viene letto nel runtime e non è duplicato in un nuovo archivio.

## Recupero automatico delle fonti (S2)

La giornata di raccolta cambia alle 23:00 di Roma. Il primo passaggio può partire anche in ritardo. Fino alle 08:45 escluse, un altro avvio ordinario può recuperare una volta le singole fonti FAILED o NOT_CHECKED e le città Amazon incomplete. Un PARTIAL ordinario resta visibile e viene ritentato solo se dovuto a limitazione HTTP 429. Un batch senza snapshot aggiornato per un errore di esecuzione può essere ripetuto una volta. Una fonte già verificata conserva i propri dati durante il recupero delle altre. Gli orari dei tentativi e dell'ultima verifica sono distinti dall'orario del primo inventario.

Per Workday, HTTP 429 interrompe le richieste alla fonte, compresa la riconciliazione. Si rispetta Retry-After in secondi o come data HTTP, con 15 minuti di attesa se assente o illeggibile. Il runner termina senza attendere. Serve un altro evento utile per riprovare. Il calendario Actions rimane invariato. Alle 09:00 i dati disponibili conservano gli avvisi di copertura. Le posizioni non verificabili restano in memoria con stato incerto fino alla riconferma.

Il contatore in `pipeline_execution.json` sotto `collection_attempts` sopravvive a sync e vale per i risultati pubblicati. Se il runner si interrompe prima della pubblicazione, il tentativo può ripetersi. Il push della sentinella ordinaria `.job_watch_run` rispetta il piano automatico. Il dispatch esplicito del Collector e `.job_watch_manual_run` forzano un passaggio completo, rispettando comunque le attese HTTP.

Se main avanza solo per una sentinella o una richiesta bridge, si ripubblica lo stesso risultato senza interrogare le fonti. Per altri cambiamenti la pubblicazione si ferma. Confrontare l'artefatto job-watch-checkpoints del run con main prima del recupero, senza sovrascrivere le decisioni più recenti.

Copertura offline in `test_source_recovery.py`. In una copia isolata eseguire `python -m unittest -q test_source_recovery`. Base analizzata per S2 a partire dalla PR #58, commit `861c358c0af31357cb9079626d1370af293163f0`.

## Test offline e diagnostica live (S2.1)

I workflow ATS su pull request esercitano i contratti con fixture. Il runner
`tools/offline_unittest.py` fa fallire la suite se i test Python nel suo
processo tentano una connessione, anche quando un adapter cattura l'errore.
Per controllare le fonti reali, eseguire manualmente il workflow ATS pertinente
da un ref autorizzato. I risultati di ciascuna sonda restano nello step summary.
I controlli successivi partono anche se una sonda precedente fallisce. Uno
snapshot PARTIAL con evidenza utile resta PARTIAL. I controlli esplorativi
riportano osservazioni e la certificazione rimane affidata all'adapter.

Un future fallito o una risposta malformata diventa un'anomalia della singola
fonte. Il batch riconcilia le altre fonti e conserva le posizioni pregresse
come UNKNOWN quando non c'è prova di chiusura. Il budget HTTP per fonte limita
le richieste successive e le attese Retry-After durante la raccolta. È un
limite cooperativo, soggetto ai timeout del trasporto e ai limiti del runner.

## S4 · Prototipo locale di recupero mattutino

Base di confronto PR #60, commit 21c682eaa3503321802c9dd02b18ea2d5545f375.
Il comando `python tools/offline_unittest.py -q test_recovery_trigger test_scheduler_recovery`
prova la scelta con un orologio simulato. Il trasporto di recovery_trigger.py
registra la richiesta in memoria. Il ramo di recupero in Actions resta spento
finché JOB_WATCH_RECOVERY_ENABLED non vale esattamente true.

### Orari e criteri

Il cron GitHub delle 23:07, 23:17, 23:32 e 23:47 si riferisce a Europe/Rome.
Nell'audit dell'11 dicembre lo scarto tra slot e runner era 5h13–13h23.
Mancavano i dati per attribuirlo a scheduler o attesa in coda. Dal comando
Python al push trascorrevano 5m28s–11m56s. Questi estremi descrivono il campione.
Alle 08:30 resterebbero 3m04s oltre la durata più lunga osservata entro le 08:45.

Proposta di controllo alle 08:00 di Roma, con accettazione del segnale esterno
fino alle 08:15 escluse. Il runner ricontrolla main e il piano prima delle
08:25 escluse. All'ultimo avvio utile restano circa 8m04s di margine oltre
11m56s. La coda può esaurire questo margine. In quel caso S3 usa i dati
disponibili o espone l'avviso di indisponibilità alle 09:00. Le normali
pianificazioni S2 e la raccolta manuale conservano la loro semantica.

### Piano di attivazione futura

1. Dopo approvazione, verificare i limiti gratuiti di Workers, del registro
   di prenotazione e di Actions, insieme alla disponibilità del runner.
   Se è richiesto un piano a pagamento mantenere il prototipo spento.
2. Valutare un Cron Trigger Cloudflare con espressione UTC `0 6,7 * * *`.
   Filtrare subito l'ora Europe/Rome, anche nei cambi di ora. Per il servizio
   reale predisporre una proiezione compatta dello stato legata allo SHA di
   main, oppure eseguire la lettura e il calcolo su un host esistente.
   Verificare il costo CPU prima di trattare i file reali. La simulazione
   Python usa un checkout locale ed esegue la logica S2 direttamente.
3. Leggere stato delle run e dati pubblicati su un unico commit. Stato
   ignoto, coda o lavoro attivo sospendono l'invio. Implementare una
   prenotazione atomica durevole su chiave collect:<giorno>:morning prima
   del dispatch. Il lock locale dimostra solo la concorrenza nel processo.
   Registrare separatamente risposta, ID run, avvio e SHA pubblicato.
   Una risposta incerta richiede riconciliazione con run e commit, senza
   ripetere l'invio. Un run terminato da solo non prova la pubblicazione.
4. Usare una credenziale limitata al repository, Actions in scrittura per
   il dispatch e Contents in lettura per lo stato. Tenere il segreto
   nel servizio esterno. Validare in sola lettura, poi verificare che il
   workflow su main riconosca mode e recovery_day prima di abilitare il
   flag. Inviare esclusivamente al workflow collect_jobs.yml su main con
   stage=collect, mode=recovery e recovery_day nel formato YYYY-MM-DD.
   Autorizzare a parte la prima esecuzione e misurare i tempi effettivi.
5. Per disattivare, spegnere il trigger esterno, rimuovere il flag,
   riconciliare le richieste in volo e revocare la credenziale dedicata.
   Per ripristinare il codice revertire il solo commit S4.

Il trigger esterno usa ancora i runner GitHub. Un'esecuzione indipendente
richiederebbe un host già disponibile e acceso nella finestra, con controllo
del writer e pubblicazione sicura. Non è stata collaudata in questa fase.

Riferimenti tecnici per l'attivazione

- [Cloudflare Cron Triggers](https://developers.cloudflare.com/workers/configuration/cron-triggers/)
- [Limiti Workers](https://developers.cloudflare.com/workers/platform/limits/)
- [GitHub workflow dispatch](https://docs.github.com/en/rest/actions/workflows#create-a-workflow-dispatch-event)

Verifica locale su copia isolata con Python 3.12.16. Superati 45 test mirati.
Suite offline di 283 test con uno skip per age. Superati preflight, input,
sync, strict e confronto byte per byte dopo un secondo sync. YAML validato
localmente. Tempi di dispatch e consegna reale restano da misurare.

## S5 · Monitoraggio in sola lettura

`python job_watch_monitor.py` legge un checkout e restituisce JSON su stdout.
`--at` accetta un orario ISO con fuso per ripetere lo stesso controllo.
`--evidence` carica un elenco facoltativo di prove già raccolte.
`--previous` confronta gli allarmi con il JSON precedente. Una causa
invariata resta visibile in active_alarms e non produce un nuovo cambio.

| Campo | Prova e interpretazione |
| --- | --- |
| expected_slots_rome | Slot nominali del workflow Collector per la sera che precede la Daily |
| event, run_created | Evento confermato e orario di creazione della run su GitHub |
| runner_started | Primo log che prova l'avvio del job sul runner |
| python_started, collection_finished | Log all'inizio e alla fine della raccolta. Il push è una fase separata |
| published | Ricevuta del push o altra conferma del commit remoto. Indicare commit e checkout locale immutato per verificare snapshot e orari |
| report_ready, delivered | Evidenza dell'effettiva disponibilità del report e ricevuta del canale utente. Per delivered indicare mode ORDINARY, DEGRADED o UNAVAILABLE |
| interval_seconds | Differenza tra eventi osservati e in ordine nella stessa traccia |
| collection, daily | Prima pubblicazione utilizzabile entro le 08:45 e prima Daily utile entro le 09:00 di Roma, incluse le soglie. L'avviso tecnico resta in technical_notices |
| coverage, sources | Reconciliation tra mapping e inventario. Amazon è esposto per città. Orari di ultimo tentativo e verifica sono quelli già persistiti quando presenti |
| freshness | Timestamp delle fonti dallo snapshot corrente. Il vecchio generated_at globale dell'audit è esposto solo come dato legacy. Le riscritture dell'audit lo rimuovono |
| projection | Pendenti e storico separati. I contatori richiedono corrispondenza di snapshot e hash della worklist |
| active_alarms, alarm_changes | Per causa, fonti interessate e relativo file o ricevuta. Il confronto segnala fonti entrate e rientrate |

Esempio sintetico per `--evidence`

```json
[
  {
    "id": "daily-2026-12-12",
    "day": "2026-12-12",
    "report_ready": {"at": "2026-12-12T07:57:00Z", "ref": "example/report"},
    "delivered": {"at": "2026-12-12T08:00:00Z", "ref": "example/receipt", "mode": "DEGRADED"}
  }
]
```

La Daily risulta puntuale nella sola giornata di esempio. La raccolta rimane
ignota. Per contare una pubblicazione aggiungere un evento published con
at, ref, commit e checkout. Una pubblicazione fallita esplicitamente
documentata va in publication_failure. Ogni riga identifica un tentativo
o un report tramite id. Per aggiornare una prova, usare lo stesso id e
ripetere tutti i campi ancora validi. Mantenere separate le run quando
manca il collegamento tra le loro prove. Il monitor non scarica dati e
non autentica le ricevute fornite. Verifica localmente il checkout
pubblicato. Gli input devono provenire da osservazioni attendibili.

Il riepilogo non può dedurre l'orario di un evento assente, l'attesa in
coda da slot e stato del runner, l'ora del push dalla data del commit
o la consegna dalla generazione del file. I 14 giorni mantengono il
denominatore anche se mancano prove. Un giorno con esito ignoto richiede
evidenza e non viene contato come puntuale. Allarmi di copertura e azioni di
recupero sono locali. Per ripristinare S5 revertire il commit dedicato.
