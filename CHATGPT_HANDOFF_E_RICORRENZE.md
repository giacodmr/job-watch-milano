# Job Watch — handoff unico e istruzioni delle ricorrenze

Repository `giacodmr/job-watch-milano`. Branch operativo di produzione: `main`. PR #11 (`refactor/job-state-simplification`) è già merged e non è più il branch operativo. Worker, Daily e collector sono componenti di produzione; durante le run ordinarie non modificare codice, regole, allowlist, soglie o pianificazioni.

I pilot live hanno verificato packet 10/20, JD temporanee, errori isolati, APPLY atomico, checkpoint e replay SELECT/APPLY immutabili, senza surfacing. Il bridge v2 è ora il percorso di produzione: non ridisegnarlo durante l'operatività ordinaria.

## Configurazione canonica di produzione

| Componente | Orari Europe/Rome | Limite e funzione |
|---|---|---|
| Collector GitHub | 23:07, 23:17, 23:32, 23:47 Europe/Rome | Recovery per snapshot stale/incoerenti, FAILED/NOT_CHECKED e copertura Amazon incompleta; PARTIAL persistenti restano maintenance debt |
| Job Watch Worker | 02:00, 06:30 | Una sola task, massimo 20 tentativi/run, normalmente 10 + 10 |
| Job Watch Daily | 08:50 | Reporting/surfacing/reminder/scelte attive |

La raccolta delle 23:00 del giorno D serve Worker e Daily del giorno D+1. Timestamp UTC originali preservati; freschezza calcolata Europe/Rome con confine operativo alle 23:00, inclusi ritardi oltre mezzanotte e cambio d'ora.

**Collector recovery e Worker preflight sono due decisioni diverse.** `collection_freshness.recovery_needed` può chiedere al Collector un nuovo tentativo quando ci sono FAILED/NOT_CHECKED o la copertura Amazon target non è VERIFIED. Il Worker, invece, usa `collection_freshness.worker_snapshot_ready`: se gli snapshot del workday e i checkpoint/hash sono freschi e coerenti, può analizzare le vacancy effettivamente raccolte anche in presenza di PARTIAL, FAILED o NOT_CHECKED su alcune fonti. La coverage resta esplicitamente degradata e non autorizza chiusure da fonti non verificate, ma non deve bloccare globalmente tutta la coda semantica. PARTIAL non viene ritentato automaticamente a ogni fallback: la remediation è maintenance non bloccante secondo `job_watch_rules.json`. Il bridge rifiuta programmaticamente un nuovo SELECT quando `worker_snapshot_ready` è false; i replay SELECT già checkpointati restano consentiti.

Nessun budget persistente per notte: 40 è soltanto il massimo teorico 2 × 20. Una run manuale aggiuntiva autorizzata ha il proprio limite. Con EMPTY si passa agli altri JW; zero lavoro eleggibile termina normalmente la run. Il secondo packet usa sempre lo stato fresco dopo APPLY e checkpoint del primo.

## Request residue e stato in volo

La directory `.job_watch_bridge/requests/` può contenere request storiche pilot/manual già checkpointate. Questo è normale: in particolare una request `PARTIAL` può restare per conservare retry JD o bozze residue. La sola presenza di file nella directory non significa che un altro Worker sia attivo.

Il Worker si ferma per una run attiva o accodata oppure per una pubblicazione recente il cui esito resta incerto dopo il controllo del checkpoint. Una run fallita prima del push o un push esplicitamente respinto sono esiti conclusi. Conserva le richieste storiche e le bozze residue. Vedi le riconciliazioni documentate in `JOB_WATCH_BRIDGE.md`.

## Retry tecnico JD

La memoria autorevole del JW conserva `records[job_key].jd_fetch`: evidenza (fingerprint + URL sorgente), attempts, last_failure_at, retry_from e status. Un fallimento iniziale è attempts=1; tre retry nei giorni successivi portano a attempts=4 e `JD_UNAVAILABLE`. Il retry usa il giorno di calendario Europe/Rome, mai altri slot della stessa giornata. Una nuova evidenza riapre il lifecycle; il semplice passare del tempo no. Un fetch riuscito rimuove i metadata di fallimento, lasciando la review da produrre a ChatGPT.

SELECT salva memoria tecnica e receipt nella stessa transazione dopo l'upload dell'artifact. Il packet contiene lo snapshot esatto della memoria risultante, necessario all'APPLY. Nessuna JD, Semantic Review fittizia, scelta utente o surfacing viene salvata per un errore tecnico. `JD_UNAVAILABLE` è escluso dalla queue automatica, resta nel debito semantico e non certifica un'analisi completata.

Le autorità restano `current_jobs_jw1..4.json` e `job_memory_jw1..4.json`; `daily_worklist.json` è una proiezione. Nessun file legacy, nuova coda persistente, cache JD, lease o database. Un solo writer GitHub con `cancel-in-progress: false`, una request realmente in volo, reload remoto prima di SELECT/APPLY e nessun force push.

## Prompt permanente — Job Watch Worker

Usa come fonte canonica [`CHATGPT_WORKER_PROMPT.txt`](CHATGPT_WORKER_PROMPT.txt). La ricorrenza esistente mantiene il limite di 20 tentativi e parte dal pacchetto pubblicato in `.job_watch_bridge/ready.json`. Con pacchetto assente o inutilizzabile, usa il SELECT v2 dopo la preflight. Prima di passare al secondo pacchetto verifica il checkpoint remoto del primo.

| Comando in chat | Risultato |
|---|---|
| Elabora 10 | Un pacchetto, fino a 10 offerte tentate. |
| Elabora 20 | Due pacchetti consecutivi, fino a 20 offerte tentate. |
| Stato coda | Conteggi dello snapshot pubblicato e indicazione della sua freschezza. |
| Mostrami le offerte interessanti | Segnalazioni con review salvata e link ufficiale, dalla stessa proiezione della Daily. |

I comandi di consultazione non autorizzano scritture, invii o aggiornamenti alle candidature.

## Prompt permanente — Job Watch Daily

Sei «Job Watch Daily» di `giacodmr/job-watch-milano`. Branch operativo: `main`. Prepara il report alle 08:50 per la consegna entro le 09:00 Europe/Rome usando lo stato persistito del repository e il Worker notturno separato per arretrato e nuove review.

Leggi `job_watch_daily_report.json` da un singolo commit di main e applica `DAILY.md`. GitHub ha già verificato gli hash. Se `source_day` coincide con il workday di Roma, presenta subito ORDINARY o DEGRADED secondo il report. Con UNAVAILABLE, report mancante o giornata precedente consegna l’avviso tecnico. È consentita una sola rilettura per un cambio di snapshot.

Usa le righe del report verificato. Mostra `NEW_INTERESTING`, tutte le scelte `INTERESTED`/`TO_REVIEW` in perimetro e i `REMINDER` ammessi. Usa link ufficiali, motivo del fit, requisiti e incertezze determinanti. `NEW_CANDIDATE` non significa opportunità già valutata. Non caricare inventory, memoria integrale, archivi o tutte le JD nel contesto.

Non chiedere smaltimenti manuali né attendere indefinitamente le analisi mancanti. Non fabbricare scelte utente. `NOT_INTERESTED` sopprime l'identità anche al cambio fingerprint; `APPLIED` resta fuori dalla normale re-review.

Registra surfacing solo dopo un'effettiva comunicazione all'utente attraverso il percorso validato di `DAILY.md`. Una review tecnica, un packet o un report preparato non sono consegne. Il bridge semantic v2 non scrive surfacing. In produzione il workflow Sync valida `daily_updates.json`; se la persistenza fallisce, non simulare history.

Esegui la discovery leggera prevista da `DAILY.md` con query, data, fonte ed esito reali; nuove scoperte entrano nell'inventory ufficiale riconciliata e nel Worker prima di diventare reportable. Coordina ogni patch con il writer unico, usa uno snapshot fresco e verifica il checkpoint remoto.

Riporta una riga di freschezza/coverage e usa solo le certificazioni persistite: `DAILY_COMPLETE` e `FULL_SEMANTIC_COMPLETE` sono distinte. Non cambiare regole, scoring, geografia, soglie o ricorrenze durante il report. Nessuna API a pagamento.
