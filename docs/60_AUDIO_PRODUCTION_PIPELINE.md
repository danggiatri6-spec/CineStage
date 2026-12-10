# CineStage Audio Production Pipeline

## Status and scope

This document defines the next production milestone after the native audio/MP4 end-to-end showcase. The showcase proves that native CelStudio animation, episode audio import, timeline persistence, waveform retrieval, mixing, and MP4 muxing can run together. It does not establish production dialogue quality: the current showcase uses eSpeak NG Mandarin speech and a synthetic tone bed.

The goal is to make dialogue and sound design production-ready without making AI a requirement for native editing or export.

## Product requirements

1. A project remains fully editable and exportable when no AI provider is configured, unavailable, or out of credit.
2. Dialogue generation is provider-neutral. Never hard-code a provider endpoint, authentication scheme, request body, or response shape without a verified provider contract.
3. Each character has a reusable voice profile. A voice profile is a project-level creative identity, not a promise that every provider can reproduce it exactly.
4. Each line can carry acting direction: emotion, delivery, pace, pitch intent, emphasis spans, pauses, pronunciation hints, and locale.
5. Generated speech must return or be paired with word/phoneme alignment when the provider supports it. If alignment is unavailable, mark it unavailable; do not fabricate timestamps. Permit manual alignment and later forced-alignment adapters.
6. Every generated take is an asset with provider/model metadata, voice-profile revision, prompt/settings provenance, duration, sample rate, channel layout, checksum, and review status.
7. Preserve take selection and re-generation history. Re-generating one line must not silently replace a previously approved take.
8. Dialogue, ambience, Foley/SFX, music, and room tone remain separate editable tracks. Final mix is a derived render, never a destructive rewrite of source clips.
9. Support native offline recording/import/editing/export independently of AI.
10. Keep the existing canonical editorial timeline and sample-clock model authoritative. Frame/sample conversion must remain rational and deterministic.

## Milestone sequence

### M1 — Dialogue and voice data model

Add typed, versioned project records for:
- VoiceProfile: stable id, character id, locale, descriptive voice brief, optional provider voice binding, pronunciation dictionary, and revision.
- DialogueLine: stable line id, speaker, text, locale, acting direction, shot/scene association, and editorial timing intent.
- SpeechTake: immutable generated/imported audio asset reference, generation provenance, alignment status, duration/sample metadata, checksum, and review state.
- WordAlignment / PhonemeAlignment: explicit start/end sample or rational time boundaries, source take id, and alignment method/confidence where supplied.
- DialogueRenderRequest: provider-neutral request with line text, voice profile, acting direction, and requested output constraints.

Validation must reject negative or inverted intervals, unknown speakers, duplicate IDs, invalid sample metadata, and alignment outside the take duration. Unknown provider capability must remain unknown, not be inferred.

### M2 — Provider capability and adapter seam

Define a SpeechProvider protocol and capability declaration covering supported locales/languages, voice selection or voice cloning availability, acting controls, pronunciation dictionary support, output formats/sample rates, word/phoneme alignment support, streaming vs asynchronous generation, maximum text length and request limits.

The gateway must negotiate required controls before submission. If a requested control is unsupported, report it as omitted or block the request when required. Do not silently pretend that emotion, voice identity, or alignment is supported.

Provider adapters own their verified transport details. The core must not contain guessed URLs, API keys, or provider-specific request schemas. Secrets stay in server-side secret storage and are never written to project files or logs.

### M3 — Dialogue generation and take review

Implement asynchronous job lifecycle: queued, submitted, running, succeeded, failed, cancelled. Persist provider job identifiers and sanitized errors. Support cancellation, bounded retries, idempotency keys, and explicit retry/fallback policy.

A successful provider response is not automatically approved. Store it as a new take; users or an explicit quality gate select the approved take. Preserve previous takes and their provenance.

### M4 — Alignment to native CelStudio performance

Use provider-supplied alignment only when it is valid and tied to the exact audio take. Add a forced-alignment adapter seam for providers/tools that can align text to existing audio. Convert explicit phoneme/viseme labels into the existing PerformanceTrack and CelStudio mouth keyframes. Do not derive visemes from raw text or guessed phoneme timing.

If no alignment is available, the audio remains usable; lip-sync is marked pending and can be aligned manually.

### M5 — Sound design and mix quality

Add track roles and non-destructive mix controls for dialogue, ambience, Foley/SFX, music, and room tone. Add a reproducible final-mix pipeline with dialogue intelligibility priority and ducking side-chain; clip/track gain, pan, fades, automation; peak and true-peak measurement where tooling supports it; integrated loudness measurement and configurable delivery targets; clipping detection, silence/gap checks, and duration validation; explicit export profile (sample rate, channel layout, codec/bitrate).

Do not apply one universal loudness target to every platform; delivery profiles must define their own targets. Keep original source media untouched.

## Quality gates

A dialogue take must pass technical validation (decodable, non-empty, finite samples, expected channel/sample metadata, no unexpected clipping) before it can be auditioned. Human approval remains the default for creative quality.

An episode mix must pass: no missing referenced media; no unintended timeline gaps in required dialogue; no clipping above configured threshold; expected duration and frame/sample boundary checks; codec/channel/sample-rate checks after mux; loudness report attached to export metadata.

CI should test deterministic fixtures and fake providers. It must not call paid external speech APIs or require credentials. A separate opt-in integration suite may run only when a real provider contract and credentials are configured.

## First implementation slice

Start with M1 typed models and validators, plus provider capability contracts and fake-provider tests. This is the safest useful increment: it gives the project a stable speech representation before any commercial TTS integration is chosen. Keep the current eSpeak showcase explicitly labelled as an engineering fixture, not a quality baseline.

## Non-goals for this milestone

- Do not claim a provider delivers natural acting until real listening evaluation confirms it.
- Do not implement voice cloning without consent, rights, and provider-policy checks.
- Do not synthesize phoneme timestamps from character count or average speaking rate.
- Do not replace CelStudio's native animation or audio editing with an AI-only workflow.
- Do not introduce a dependency on a specific cloud vendor or TTS provider.
## Current implementation status

The first provider-neutral dialogue slice now includes:
- immutable voice-profile, dialogue-line, acting-direction, speech-take and sample-alignment records;
- capability negotiation and a provider protocol that rejects unsupported required controls;
- strict result checks for line identity, voice revision, provider identity, declared sample rate, media URI scheme and review state;
- a SQLite job store for desktop/single-host execution, with tenant/project-scoped idempotency keys, request-digest conflict detection, lease claims, persisted takes and stale-worker fencing;
- an async speech worker that reuses successful idempotent takes, reports a live lease as in-progress, renews leases during long provider calls, and persists accepted results; provider-side idempotency is still required for safe recovery across the external-submit/local-commit crash window;
- explicit phoneme/viseme fields on alignment records and a bridge into the renderer-neutral PerformanceTrack plus CelStudio's native three-channel mouth-key adapter; unknown viseme labels and unaligned takes fail closed;
- lease renewal and expiry fencing primitives; a future worker integration must actively heartbeat during long-running synthesis before claiming it is crash-safe end to end;
- fake-provider tests only. No paid TTS service is called by CI.

SQLite connections are closed deterministically. SQLite remains a local/single-host implementation, not a cloud multi-worker database. Cloud deployment must implement the same atomic store contract on shared transactional storage. A provider-side idempotency key is passed through, but exactly-once billing cannot be guaranteed unless the provider itself guarantees idempotent submission.

A failed job currently requires a new idempotency key. Automatic retries are deliberately not enabled until provider failure classes and provider-side idempotency semantics are defined. Lease recovery prevents expired/stale workers from renewing or committing, but the worker now renews its lease while synthesis is active. A provider request may still be in flight when a lease is lost, so the adapter must honor the same idempotency key.

## Next integration boundary: native lip sync

Speech alignment records currently preserve explicit sample intervals and labels; they do not guess phonemes or mouth shapes. The bridge now maps explicit phoneme/viseme annotations into PerformanceTrack and native CelStudio mouth actions. A production aligner must still bind its alignment to the exact SpeechTake checksum and supply calibrated viseme labels; the current bridge does not perform forced alignment or infer mouth shapes. Generated dialogue audio remains usable independently and lip sync stays pending when no valid alignment is available.


## Provider research and first live-adapter candidates (2026-12-10)

A documentation review identifies two complementary candidates; neither is enabled by default and CI must remain credential-free.

| Candidate | Verified documented capability | CineStage implication |
| --- | --- | --- |
| ElevenLabs | Multilingual TTS includes Chinese; the stream-with-timestamps endpoint returns generated audio plus character-level alignment; its Forced Alignment service lists Chinese among supported languages. | Strong candidate for an expressive Mandarin voice benchmark and character/word timing. Character timing is not phoneme timing or viseme output, so do not feed it directly into the mouth-shape adapter. |
| Azure AI Speech | SSML and SDK synthesis events expose word boundaries and viseme events. Its FacialExpression output is documented for zh-CN and supplies 55 facial blend-shape channels at 60 FPS. | Strong candidate for a Mandarin lip-sync benchmark. The 55-channel 3D facial data must be calibrated/down-projected to the existing 2D/2.5D Puppet controls; it is not a drop-in replacement for the three native mouth channels. |
| Tencent Cloud TTS | Long-text asynchronous synthesis documents Mandarin/Cantonese support, SSML, and 8/16 kHz output. | Possible bulk narration adapter, but not the first short-drama performance target without separate higher-rate mastering and alignment validation. |

The first live evaluation should compare Mandarin dramatic lines (neutral, anger, whisper, crying, fast dialogue) across ElevenLabs and Azure using identical scripts and human listening review. Keep TTS generation and alignment as separate provider capabilities so the project can use the best audio provider with a compatible aligner. Do not claim either provider is superior before listening tests. No paid request is made by CI, and no provider credentials are stored in the repository.

## Native lip-sync bridge implementation

The audio-production branch now contains the renderer-neutral PerformanceTrack and the pinned CelStudio mouth-channel adapter. `speech_performance.py` converts a SpeechTake into explicit phoneme events only when alignment status is provider-supplied, forced, or manually reviewed and every interval has both phoneme and viseme labels.

The shot-aware bridge also checks take-to-line identity, line placement inside the shot, take duration against the allocated dialogue frames, and shot bounds. It converts the take-relative sample clock to the shot-local sample clock, creates viseme keyframes, and projects only the three verified Puppet channels: `mouth_open`, `mouth_w`, and `mouth_round`.

Validation includes deterministic bridge tests and an opt-in real pinned CelStudio smoke test that compiles the resulting keys into the actual Puppet channels. This validates the native integration path, not the quality or accuracy of an upstream aligner. No speech recognition, forced aligner, or production TTS provider is bundled or claimed.


Production import gate: the Episode lip-sync commit endpoint now requires the SpeechTake review state to be explicitly `approved`. If a DialogueLine declares a `shot_id`, it must match the target Episode shot. This prevents unreviewed provider output or a line accidentally routed to another shot from silently changing a native Puppet timeline. The operation remains revision-checked and requires explicit approval before replacing existing mouth keys.


Multi-line shots: lip-sync commits are scoped to the DialogueLine frame interval. Replacing keys for one line removes only that actor's mouth keys inside the line's half-open interval; mouth keys belonging to other dialogue lines in the same shot are preserved. Neutral start boundaries from a preceding line can be safely replaced, while an already-authored next-line key at the exclusive end boundary is preserved. Each line receives neutral boundary keys where no adjacent line owns that boundary, preventing mouth poses from leaking into silence.


## Server-authoritative speech review

A local SQLite review ledger now stores SpeechTakes under authenticated tenant/project scope. Registration always rewrites any client-provided review status to `needs_review`; the submitted `approved` value is never trusted. A separate reviewer endpoint requires the `speech:review` scope, records the authenticated reviewer user ID, decision, note and optimistic revision, and permits only a single transition out of `needs_review`.

The native lip-sync import endpoint no longer trusts the request body's review flag. It loads the take from this ledger, requires the stored status to be approved, and verifies that the submitted content hash matches the registered immutable take. New scopes are `speech:write` for registration, `speech:review` for review, and `speech:read` for importing an approved take. The ledger must be installed with `configure_speech_review_store`; without it, registration/import fail closed with service unavailable.

The ledger is local/single-host SQLite, matching the current desktop MVP. Cloud deployment must use a shared transactional implementation with the same tenant/project isolation, compare-and-swap review transition, immutable content binding and reviewer audit fields. The dialogue line itself is still supplied by the caller and checked against the native shot/actor; a server-authoritative screenplay/dialogue-line registry is a subsequent hardening step.


## Authoritative dialogue-line registry

Dialogue lines can now be registered through the authenticated Series API under tenant/project scope. A line ID is immutable: re-registering identical content is idempotent, while reusing the ID with changed text, speaker, voice profile, timing, scene or shot binding returns a conflict. The server records the authenticated creator and a SHA-256 digest of the canonical line payload.

The lip-sync import request now carries only `line_id`, `take_id` and the take content digest plus the intended native actor/shot and expected Episode revision. It no longer supplies authoritative dialogue text or timing. The API retrieves both the approved take and dialogue line from their server-side registries, checks that the take is bound to that exact line, then invokes the native bridge. Registration requires `dialogue:write`; import additionally requires `dialogue:read`.

This closes the client-forged-line gap for the native lip-sync import boundary. The registry is immutable for now; screenplay editing/versioning will need an explicit new line revision/ID and a migration policy for existing takes. The current registry is local SQLite and must be replaced by a shared transactional implementation for multi-worker cloud deployment.


## Desktop speech media integrity adapter

A filesystem content-addressed speech media store is now available for the desktop/single-host runtime. It stores non-empty audio blobs under their SHA-256 digest, returns an `asset://sha256/<digest>` URI, refuses to overwrite an existing digest object, enforces a configurable byte limit, and re-hashes bytes on every verified read. The store rejects malformed digests, URI/digest mismatches, missing blobs, corrupted blobs, and symlink escapes from its configured root.

This is a storage primitive, not yet the end-to-end trust boundary: the speech-take registration API still accepts a submitted media URI and digest and does not yet require that the URI resolve through this store. The next integration must upload bytes to this store, derive the URI and digest server-side, and make registration/import resolve and verify the stored bytes before review or lip-sync commit. Cloud deployment needs an object-storage adapter with equivalent immutable content-addressed semantics.


### HTTP integration and trusted media boundary

The desktop HTTP flow now exposes `POST /api/v1/celstudio/series/{series_id}/speech-media` for raw `application/octet-stream` uploads. The authenticated server writes the bytes to the configured content-addressed media store and returns the server-computed `asset://sha256/<digest>` URI and digest. Uploads are bounded by the 100 MiB route limit and the store's own configured limit.

Speech-take registration now fails closed unless the configured media store can resolve the take URI and independently re-hash the stored bytes to the submitted digest. Lip-sync import repeats that byte-level verification immediately before using the approved take. A missing blob, URI/digest mismatch, or tampered file blocks registration/import.

Application startup must configure `app.state.speech_media_store` with a `FileSystemSpeechMediaStore` rooted in a trusted writable directory for desktop use. The route deliberately returns 503 when it is absent. Cloud deployments must inject an object-store adapter implementing the same `put_bytes` and `read_verified` contract; do not mount a local filesystem store across distributed workers.
