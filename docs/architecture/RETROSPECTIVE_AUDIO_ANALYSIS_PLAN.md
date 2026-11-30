# Stargrad Voice: retrospective audio analysis plan

Status: product/architecture direction for the data-collection MVP. This document records the agreed approach; it does not claim that downstream analytics or iiko integration are implemented.

## North Star

Collect continuous, unfiltered audio from all assigned staff phones first. Preserve enough timing and device metadata to reconstruct a restaurant-wide timeline later. Transcription, speaker identity, dialogue boundaries, table/order attribution, and service-quality analysis are derived layers that can be improved and rerun without changing the original recordings.

Do not block data collection on a final dialogue/table-identification architecture.

## Phase 1 — collect raw audio

- Each phone records continuously during its configured operating window.
- Keep five-minute transport segments, including silence and background sound. Do not gate capture with VAD.
- Finalize a segment before enqueue/upload. Never upload an active `.part` file.
- Keep source audio immutable; derived artifacts are separate.
- Keep per-device sequence numbers monotonic and durable.
- Preserve overlapping recordings from different phones. They may help identify the same conversation acoustically; deduplication happens in analysis, not by deleting source audio.

## Filename and time contract

Canonical example:

`rec_mid4153_dt20261201_tm002302+0300_ms763_utc1796073782_seq00000053.m4a`

Fields are self-labelled and may appear in any order:

- `mid`: short device identifier (last four characters of app-scoped Android ID; not a SIM number).
- `dt`: local calendar date at recording start, `yyyyMMdd`.
- `tm`: local wall-clock time plus numeric UTC offset, `HHmmss+HHMM` or `HHmmss-HHMM`. The colon is omitted because it is not legal in Windows filenames.
- `ms`: millisecond fraction `000..999`.
- `utc`: Unix epoch seconds at segment start, UTC.
- `seq`: monotonically increasing sequence per device, zero-padded to eight digits.

The authoritative cross-device ordering key is `utc * 1000 + ms` (epoch milliseconds). The local `dt/tm/ms` plus offset is retained for human inspection and timezone interpretation. `seq` orders a device's stream and detects gaps; it is not a cross-device clock.

Do not use Google Drive upload/creation time or server discovery time as the audio start time. Record them separately as ingestion metadata.

For every segment, retain:
- source filename, device ID/model and sequence;
- local timestamp, UTC offset and epoch start;
- actual duration and file size;
- Drive file ID and ingestion time;
- SHA-256 after download/ingestion;
- decode/validation status.

Clock drift and incorrect device clocks must be measured. A timezone offset identifies the wall-clock offset, but does not by itself guarantee that two devices' clocks are synchronized.

## Phase 2 — transcribe and locate speech

- Run WhisperX on finalized source segments.
- Preserve word-level timestamps and segment-relative offsets.
- Store transcription, VAD intervals, diarization and model/config versions as derived artifacts.
- Convert each word/utterance to absolute time using segment epoch start plus its audio-relative offset.
- A five-minute file is a transport unit, not a conversation. A conversation may cross segment boundaries; a segment may contain several conversations.
- Speaker labels such as `SPEAKER_00` are local to an inference result and are not employee identities.

## Phase 3 — reconstruct people and conversations

- Associate each recording device with the employee assigned to it for the relevant shift; preserve assignment history and confidence.
- Build voice profiles from confirmed employee speech and reconcile speakers across files/devices only when evidence is sufficient.
- A device owner is not automatically the speaker: guest and ambient voices are also recorded.
- Detect candidate dialogue boundaries from VAD, speaker turns and conversational/semantic signals. Keep uncertain boundaries reviewable.
- Preserve unknown speakers and uncertain matches; never force an identity.

## Phase 4 — bring in iiko events retrospectively

Import available order and audit events independently of audio:
- order creation/open and close;
- employee/waiter;
- table;
- item additions/removals and modifications;
- transfers between tables;
- event timestamps and source identifiers.

Place iiko events and all audio-derived events on one timeline. Generate candidate links between dialogue, employee, order and table using time, employee assignment, order activity and conversational evidence.

A temporal overlap is evidence, not proof. If several open orders or tables are plausible, keep the table/order unknown or request manual review. Preserve the source event and confidence for every inferred association.

## Phase 5 — first business analytics

Start with measurable, reviewable indicators before demanding perfect table attribution:
- count of eligible orders and count of detected promotion mentions;
- upsell and add-on offers;
- greetings and service-standard phrases;
- complaints, refusals and service-recovery cases;
- coverage and audio/transcription quality by device and shift.

Do not compare raw mention count with total order count without defining eligibility and the unit of analysis. One order may have multiple conversations; one conversation may cover multiple orders; one mention may be repeated. Report denominators, confidence, missed-audio coverage and reviewed samples. Treat absence of a detected phrase as "not detected", not automatically as a proven violation.

## Phase 6 — review interface

A later review UI should show:
- a restaurant-wide timeline with one audio lane per device;
- iiko order/event lanes;
- transcript words and speaker turns;
- candidate dialogue groupings and cross-segment boundaries;
- employee/table/order attribution with confidence and provenance;
- audio playback seeking to the selected word/utterance;
- manual corrections with reviewer and audit history.

Metabase is suitable for aggregated KPIs. Detailed audio/transcript review needs a dedicated authenticated interface with access controls and private audio delivery.

## Data integrity and privacy

- Never modify or overwrite original audio during transcription or analysis.
- Make processing idempotent and version model/config metadata.
- Retain raw data and derived data separately; define retention and access policy before production rollout.
- Recording must have an appropriate legal basis; inform employees and guests as required, restrict access, and define retention/deletion rules.
- Collect only what is necessary and protect voice recordings and voice profiles as sensitive personal data.

## First-week validation

1. Confirm every phone records and uploads finalized segments.
2. Verify filename parsing, timezone offset, epoch start, millisecond precision and sequence continuity.
3. Measure clock offset/drift across phones; do not assume Android clocks are synchronized.
4. Transcribe a representative sample and inspect word timestamps, speaker turns and noise.
5. Export a small iiko event sample and map its timestamp semantics/timezone.
6. Build a prototype timeline and manually inspect a sample of cross-device/order matches.
7. Decide next architecture changes from measured gaps, not assumptions.

## Explicit non-goals for the collection MVP

- No on-device VAD that stops or filters recording.
- No forced table inference from a single wearable/phone microphone.
- No assumption that diarization labels identify employees.
- No requirement to finish the final UI, speaker recognition or POS integration before collecting audio.
