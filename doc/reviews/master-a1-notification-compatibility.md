# Focused review — RTX-NOTIF-ENVELOPE-001

2026-11-19 Asia/Taipei; `wayfinder-spec`; baseline `2f48a49`; implementation `7cacf8334e007eab8749cac7de3aa9818c0d2c2d`, owner evidence `332eee8`. **APPROVED for local handoff**, not an integration, release, or device approval.

| AC | Independent review and observed evidence |
| --- | --- |
| A1-1 | Owner baseline lint `NewApi` (API 30 vs minSdk 24, 1 error) and genuine API 24 `IllegalAccessError` were recorded before the production change. The changed A1 leaf no longer calls the bulk decoder; minSdk and lint config are unchanged. Final owner lint: 0 errors, 47 existing warnings. |
| A1-2 | `readsOrderedCurrentAndHistoricThroughA1` reaches both A1 downstream candidate/evidence consumers using constructed synthetic Android objects. The shared leaf keeps ordered duplicates, exact current/historic isolation, trimming and input immutability. `skipsMalformedEntriesWithoutLosingLaterValidOnes` verifies empty-equivalent forms and continuing after malformed items; `unexpectedTextFailureIsNotSilentlyConvertedToSuccess` pins exception propagation. API 24/29/30: 9/9 after restoration. |
| A1-3 | Reviewed scope is the A1 decoder/constants, test-only pinned catalog dependency, focused tests, and the architecture row. No parser, ETA, dedup or manifest change. Full owner suite 207/207, debug APK built. Synthetic A1 entry smoke passes. |

Independent counter-mutation in review worktree: changed the real traversal to `envelopes.reversedArray().mapNotNull`, separate from the owner's missing-`time` mutation. Direct unfiltered Gradle test output: 6/9 red (ordered input and malformed-plus-valid case, on each of API 24/29/30); exact observed assertion included `[第一, 第二]` reordered to `[第二, 第一]`. Restored the original A1 blob `71c45781f8686237fe6346b495182a6d8bbef4a6`; the same offline command returned 9/9 green. No mutation remains.

CodeReview §2.1: filesystem-path/token/authorization N/A (no new routing or access); null and invalid shapes, fixed candidate/evidence output, unexpected exception propagation and test truthfulness all mapped to the focused tests above. Named nullable Android inputs are checked at the decoder boundary; typed string lists leave it; private-method inspection is confined to the synthetic test harness. No new logging or runtime dependency. No device, LINE, remote write, or rollout.

## Dependency recheck — GitHub #3 / ETA single send

In the review workspace only, verified the ETA A2 Git blob `071e30ce6e4fbbc9e2f1c56957f38264060e479f` matches the prior reviewed candidate, and the test-dependency catalog/build blobs agree. The A2 source, policy and test were read-only copies; neither implementation worktree was modified. Combined offline Gradle test + assemble + lint exited 0: 214/214 JVM tests (20 suites), aggressive debug APK built, lint XML 0 errors and 47 warnings. #3 SDK 30 replay still reports 102/102 successful timely single sends, zero deadline misses, P95/P99/max 200 ms; API 27 and 28 positives/negative also pass. These are synthetic results. ADB reported zero ready targets. The A2 overlay was not staged/committed and no product source was merged, pushed or installed.
