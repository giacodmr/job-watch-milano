# ChatGPT Job Watch bridge — batch v2.0, immutable checkpoints

The production bridge accepts request pushes on `main`.
Check the saved ChatGPT schedules for actual activation and latest results.
ChatGPT supplies the actual semantic judgment; Actions only fetches, validates and persists.

## Batch protocol

For an ordinary review, read `.job_watch_bridge/ready.json` on `main` first. The
Collector prepares up to 10 records after publishing a coherent snapshot. A
published APPLY with saved decisions prepares the next packet. Both use the
existing writer slot. The ready file contains the current SELECT receipt and
no descriptions. Download its artifact and pass its `request_id` as the
APPLY `parent_request_id`. Its originating workflow attempt must be successful.
Use the receipt in the ready file to check the packet identity, membership,
snapshot and SHA-256 of the downloaded JSON bytes. Then review the descriptions
and submit APPLY. APPLY checks the published receipt, exact run and attempt,
workflow, artifact, hash, workday and current source and memory snapshot. It
also rechecks vacancy eligibility. The client can use the published snapshot
directly for a ready packet. Recomputing snapshot input hashes in the client
belongs to the preflight for a new manual SELECT.

If the ready file is absent, EMPTY, stale, or the artifact is expired, use
manual SELECT after the Worker preflight. An automatic SELECT has no request
file.

Write one request per commit under `.job_watch_bridge/requests/<request_id>.json`.
IDs contain letters, digits, underscores or hyphens and are at most 120 characters.
Process one request at a time and verify its remote checkpoint before the next request.

Select example:

```json
{"version":"2.0","request_id":"night-20261008-0200-jw1-select","action":"select","batch":"jw1","limit":10,"fetch":true,"exclude_keys":[]}
```

Both select and apply accept 1–20 records; `semantic_worker` continues to support 1–30.
A packet is scoped to one JW. The initial Worker budget is two sequential packets of
10 per scheduled run, 20 attempted vacancies overall. Optional expected_job_key and
expected_fingerprint are assertions on the first selected record, not target selectors.

Every selected record is in the same packet artifact with its complete fetched JD or
jd_error. One failed fetch no longer aborts the successful records. EMPTY is a normal
no-work result. Full JD text is not silently truncated. Do not force 20 very long JDs
into model context by shortening them; reduce packet size instead.

The select receipt includes the run ID and attempt, pinned artifact ID/name, snapshot,
exact packet SHA-256, keys, fingerprints, ready count, fetch errors and UTC creation time.
Actions uploads the packet before finalizing this metadata. Artifact names include the
run ID and attempt; an already-published SELECT skips fetching and uploading entirely. This metadata-only receipt is committed
under `.job_watch_bridge/receipts/`; no JD is stored there. It supports recovery and
finite retry cooldowns even after the artifact expires. Replaying a SELECT returns its
original receipt unchanged, regardless of later memory/source changes or expiry. It
never silently creates another packet. Expiry requires a NEW SELECT ID and fresh JD.

The packet exists only in Actions temporary storage and an artifact with one-day
retention. ChatGPT downloads it once through the connector and verifies its byte hash.
Normal and error logs must never print packet stdout, JD text or decoded JSON failures.
Failure diagnostics also expire after one day. No new versioned JD cache is introduced.

Apply example:

```json
{
  "version":"2.0", "request_id":"night-20261008-0200-jw1-apply",
  "action":"apply", "batch":"jw1",
  "parent_request_id":"night-20261008-0200-jw1-select",
  "select_run_id":123456789,
  "packet_sha256":"<exact 64-character packet hash>",
  "patch":{"batch":"jw1","snapshot":{"...":"copy exact packet snapshot"},
           "semantic_decisions":{"Company::ID":{"...":"real complete semantic fields"}}}
}
```

The runner loads the latest branch state before BOTH queued SELECT and APPLY, and
rejects changed request content. APPLY downloads the canonical artifact from the
successful select run and checks repository/branch/workflow, original request digest,
pinned artifact ID/name, SHA, packet snapshot, keys, fingerprints and selected membership.
Legacy v2 receipts without the new artifact fields remain bound to their original
run, original artifact name, exact packet hash and selected keys/fingerprints. The packet hash is now verified, rather
than merely carried as a traceability field. Expired/missing artifacts require a new select.
Protocol v1 pending requests must be regenerated with v2 and a fresh select; do not
relabel old packets as v2 or fabricate the run ID.

## Atomic persistence and partial retry

Snapshot/global/packet errors fail the whole request without publishing semantic state.
Within a valid packet, the bridge prevalidates each review with the existing semantic
guardrails and passes all valid reviews to ONE worker apply with the same all-or-nothing semantics.
Invalid/omitted reviews and failed JD fetches are listed individually in `retry`.

The worker transaction writes its own batch memory and the metadata request receipt
together in one journal. Every bridge entry recovers the journal under the writer lock BEFORE looking for
a receipt or checking snapshots. Even an interruption after memory was written and
before its receipt was written resumes as a replay, without downloading another JD. No user decision or surfacing event is created by this path. A receipt is a
published checkpoint only after its commit is confirmed on the remote branch.

The persistent apply receipt records request-content hash, accepted-patch hash,
applied keys, retry reasons and pending before. The emitted receipt additionally
contains pending after and the verified remote commit SHA. COMPLETE requests are
cleaned up; PARTIAL requests remain intact so unresolved review drafts are not lost.
Replaying the same request returns zero applications, even after the artifact expires
or a later user choice changes memory. Reusing an ID with different content is rejected.

Old pilot/manual request files with a matching remote receipt are checkpointed history,
not proof that another Worker is currently in flight. In particular, PARTIAL request
files may remain intentionally while their residual JD retries or review drafts are still
useful. The Worker blocks on a queued or running Actions execution or on a recently attempted publication whose outcome is still uncertain. A failed run before publication or an explicitly rejected push can be treated as closed after checking its run outcome. Historical request files remain available for audit.

Correct a residual review with a NEW select/snapshot and NEW apply request ID. An apply
changes its memory snapshot, so the original snapshot cannot simply be reused for the
residual. Preserve and explicitly revalidate earlier judgments; never replace hashes
blindly. The Worker reconciles and deletes older partial requests only after all their
residuals have been validly resolved. Receipts do not authorize overwriting newer choices.

### Richieste storiche riconciliate il 12 dicembre 2026

Le sette run qui sotto sono concluse. Cinque sono fallite prima dello step di pubblicazione. Nelle due che hanno raggiunto il push, GitHub ha respinto l'aggiornamento di main e il commit tentato non risultava antenato del remoto. Le ricevute mancano perché questi tentativi non sono stati pubblicati. Conservare i file come storico senza bloccare nuovi SELECT. La coda derivata da main mantiene eleggibili le revisioni tuttora in attesa.

| Richiesta | Esito verificato |
| --- | --- |
| `manual-20261130-2301-jw4-select10` | Errore prima del push · [Run](https://github.com/giacodmr/job-watch-milano/actions/runs/46522664830) |
| `manual-20261017-1136-r10-jw4-apply-p02` | Errore prima del push · [Run](https://github.com/giacodmr/job-watch-milano/actions/runs/39021993998) |
| `manual-20261202-2203-jw2-apply16` | Push respinto · [Run](https://github.com/giacodmr/job-watch-milano/actions/runs/46969996044) |
| `manual-20261119-2335-jw2-select20` | Errore prima del push · [Run](https://github.com/giacodmr/job-watch-milano/actions/runs/44629819776) |
| `manual-20261116-2232-jw2-apply10` | Errore prima del push · [Run](https://github.com/giacodmr/job-watch-milano/actions/runs/43961155574) |
| `manual-20261029-2205-jw4-apply-d` | Errore prima del push · [Run](https://github.com/giacodmr/job-watch-milano/actions/runs/40952836788) |
| `jw-20261103-jw1-select20-1023` | Push respinto · [Run](https://github.com/giacodmr/job-watch-milano/actions/runs/41615755584) |

## Finite technical JD retry

The authoritative batch memory stores `records[job_key].jd_fetch` separately from
semantic/user/surfacing. Exact schema:

```json
{"evidence":{"fingerprint":"current fingerprint","source_url":"canonical URL or apply URL"},"attempts":1,"last_failure_at":"2026-10-08T00:00:00Z","retry_from":"2026-10-09","status":"RETRY_PENDING"}
```

`attempts` counts the initial failed fetch plus subsequent failed retries; retries
used = attempts - 1. Maximum 4: initial + 3. Each next attempt becomes eligible on
the next calendar day Europe/Rome. At 4 the status is `JD_UNAVAILABLE` and retry_from
is null. Time alone never reopens it; a changed fingerprint or source URL does.
A successful fetch clears failure metadata without creating a semantic decision.
Identity aliases sharing the same evidence cannot bypass this bound.

SELECT receipt technical_retry exposes the selected failure outcomes without loading
full memory. SELECT predicts the exact post-update memory hash in the temporary packet snapshot.
After upload succeeds, finalization verifies the original source snapshot and writes
technical memory plus its immutable SELECT receipt in ONE journal transaction.
Git publishes them together. APPLY uses that packet snapshot, which already includes
the technical checkpoint; it does not increment counters again. Replay skips fetching
and preserves counters. All-failed packets still publish technical metadata; they
require no empty APPLY. Successful JD rows in PARTIAL remain reviewable normally.

The queue filters deferred and terminal technical states. `needs_analysis` remains
true and full semantic debt includes them: they are not analyzed or user-rejected.
Daily, audit and health separately expose processable pending, deferred retries and
JD_UNAVAILABLE. Explicit active user choices remain visible. No quota, global/night
ledger, slot state machine, custom lock or distributed lease is introduced.


## Validation, publication and concurrency

Each apply runs preflight, input validation, the complete unittest suite ONCE,
`job_watch.py project`, strict state validation, a second projection/worklist stability
comparison, and diff checking. This projection does not consume `daily_updates.json`,
maintain inventories, archive roles, modify user/surfacing/activity, or change other JW
memories. Publication stages only the reviewed JW memory, the read models including the verified Daily report, its receipt
and completed-request deletions. SELECT can publish its own technical memory and the
same read models after input/strict validation; it runs no semantic suite per record.
Daily retains its existing separate sync path.
There is no per-vacancy suite or extra sync inside bridge.apply.

PR CI can reuse a successful ancestral validation only when code/static inputs have
identical hashes and the new commit contains transport metadata alone. A bot-generated
state checkpoint requires proof that the exact parent apply run completed the full
validation step successfully. Missing proof or API errors fall back to full validation.
Code/config changes always get the full suite. Occasional fallback revalidation is
intentional; the guarantee is one suite in each apply, never skipping an unproven check.

All state writers retain `job-watch-state-writer`, `cancel-in-progress: false` and
`queue: max`. The queue can still saturate, and request creation advances the branch;
the Worker therefore keeps only one request in flight and reconciles missing receipts.
Publication uses an explicit state-file set and ordinary fast-forward push, verifies
the checkpoint as an ancestor of the fetched remote branch and compares the receipt
there, and never force pushes. A later remote commit is a valid acknowledgement if
the receipt is unchanged. A lost push response is reconciled the same way. A genuine
non-fast-forward rejection fails without publishing; the request and review draft
remain in Git for a guarded retry. There is no blind generated-state rebase.
Retry a failed delivery by rerunning its Actions run with the UNCHANGED command.
If the connector cannot rerun it, a formatting-only request-file change can create a
new push without changing its canonical JSON digest. Do not increment `retry_attempt`
on an existing ID: it is command content, not a transport counter. A changed command
requires a new ID. Send one command per push; the workflow reads the complete push
range rather than silently ignoring requests in earlier commits.
Only dependencies use a pip cache; full JDs never do. Select still fetches sequentially;
bounded HTTP concurrency is deferred until real per-host timings justify it.

## Canonical production schedule

- Collector GitHub: **23:07, 23:17, 23:32, 23:47 Europe/Rome**, active on `main`.
- One **Job Watch Worker**: **02:00, 06:30 Europe/Rome**.
- Maximum **20 attempts per run**, normally two sequential packets of 10 across all
  JW; stop early when all queues are EMPTY. No global nightly counter. 40 is merely
  2 × 20; an authorized extra manual run has its own limit.
- Existing **Job Watch Daily**: **08:50 Europe/Rome**, targeting delivery by 09:00.

The 23:00 collection on D supplies the workday D+1. Freshness uses this Rome boundary
for both recovery and Daily certification, including DST and delayed recovery after
midnight. Earlier same-day morning snapshots do not skip the new evening collection.
FAILED/NOT_CHECKED sources require recovery. PARTIAL remains visible as incomplete coverage but does not by itself require repeated recovery when the workday snapshots are fresh and coherent. Timestamps
remain actual UTC collection times; no synthetic next-day inventory date is written.
Schedules execute from GitHub's default branch `main`; production is active.

Use the exact Worker prompt in `CHATGPT_WORKER_PROMPT.txt` or the single combined
`CHATGPT_HANDOFF_E_RICORRENZE.md`. Keep the two intended times explicit in the task
semantics. One request at a time; SELECT the next packet only after APPLY and the remote
checkpoint. EMPTY/all-failed packets finish at their technical SELECT checkpoint. A
failed entire run terminates; the next scheduled run reconciles remote state without a
complex recovery system.

Live bridge pilots and replay fixes PASS: 10/10, 18/20 and then 8/10 saved reviews;
pending 70→60→42→34. Failures remain technical, not fabricated reviews. The canonical
original SELECT receipt was restored from commit c0cf97a9e67ffdf0fdfc802869f57de6d7896cb3;
Git history retains the earlier erroneous replay. PR #11 was subsequently merged to
`main`, and production Worker/Daily activation was completed separately.

## Timing model to measure

The observed v1 pilot was ~12s select/fetch and ~40s apply/validation/sync/push.
Do not multiply the one-off ~20-minute bridge development session by vacancy count.
v2 adds an original-artifact download and a small select-receipt commit; measure those.
Keep separate select, model review, transfer, apply, queue time, failures and retries.
A planning range was 5–13 min for 10 and 8–24 min for 20 including model work, not a
benchmark or an SLA. Two 10-record checkpoints trade an extra apply setup for earlier
persistence and smaller model context. Do not claim throughput until live measurements.
