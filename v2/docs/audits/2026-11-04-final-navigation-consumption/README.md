# E6 final-contract consumption acceptance

Date: 2026-11-04. Experiment only; production code, database, configuration and real Vault unchanged.

## Scope and provenance

Input: the frozen 39-article screening/navigation batch, 106 unique article/object pairs (74 related, 19 unknown, 13 excluded), 35 object profiles and existing research bindings. All successful decisions are reused. `plan.json` freezes input hashes and three selected pairs before requests.

The offline page reuses the previous consumer prototype, with article-bound final results and unknown tags added. It is not the production React application. It displays the provided news material, not an invented full article. The page has no request-generating buttons: requests represent six explicit simulated user questions in the backend, then the actual saved answers are displayed.

## Real on-demand research

- Solid-state battery news -> power battery cell: positive/negative mechanisms.
- Polysilicon price and solar trading news -> Tongwei: company endpoint, positive/negative mechanisms.
- Shanghai Xiba risk disclosure -> battery pack: unknown association, kept pending.

Reuse the existing general research prompt, two questions per case. DeepSeek official only, no transmission automatic retry, no new navigation/schema prompt. All six responses completed. First sandbox socket attempt failed with WinError 10013 before any response; preserved under `mixed/sandbox-denied-q1`. Explicit sandbox-external execution then completed six requests, not six plus a repeated successful answer.

Input 17,754 + output 11,969 = **29,723 tokens**. Repeat with OpenAI client creation forbidden: zero requests; changing the profile version rejects cached content. Source/profile/navigation hashes unchanged. The cache key includes model parameters, prompt, question history, source/object context, identity and profile version.

## Semantic review

The cell answer distinguishes policy and concept-market facts from conditional substitution/technology opportunities. The company answer distinguishes sector prices from the company's actual transactions and product mix, preserving opposite possible mechanisms. The pending answer does not create a confirmed relation or write back to navigation. Follow-up questions can challenge the preceding answer without replacing frozen first-pass classification.

Limitations: free-form research is not perfectly factual. The cell response sometimes describes a product-category object as if it were a specific company with announcements/orders; the pending second answer says missing any listed material prevents confirmation, an overly strong wording for optional due diligence. Some hypotheses (e.g. packaging simplification) extend beyond supplied facts but are explicitly conditional. No new schema/task is added to force exhaustive correctness, and no answer is promoted to verified fact or automatic score. This is a small usability sample, not a semantic accuracy benchmark.

## Knowledge handoff

Two related-case proposals contain source text, article/object binding, all positive/negative paths and saved Q&A. Unknown case is not exported as a confirmed impact. Proposal content is saved only here; the existing change-set repository is exercised against a fresh isolated database. Both remain `previewed`, operations `pending`. No acceptance is forged, no target Vault directory is created.

**Integration gap found:** production `standard_text_patch._load` requires legacy stdrel/A/B/confidence fields. Repository `source_kind` recognizes only old stdrel/driver prefixes and otherwise labels the new proposal `evidence_relation`. Thus this verifies only content preparation + pending metadata persistence, NOT production eligibility/dispatch/adoption/rollback. Do not fabricate A/B values or add a compatibility fallback. Formal adoption needs a native navigation-research source adapter, using existing change-set transaction/conflict/rollback primitives, tested in a temporary Vault only after its scope is authorized.

## Cost boundary

Matched eight articles/fourteen pairs: old 122,256 vs new 28,829 tokens, -76.4%, at different default analysis depths.

Current 39-article navigation: 116,122 tokens. Add this selectively requested six-turn research: **145,845 tokens**, +25.6% versus navigation alone. This is 3 selected pairs out of 106, not universal deep reading. Source parsing, JEV, graph/profile/card construction are excluded. Do not claim these totals are the entire billing amount or an equal-depth whole-batch baseline.

## Remaining boundary

One of original forty source profiles remains invalid; no forced citation repair. Real company-edge propagation remains uncovered (zero company edges); twelve existing traversal unit tests pass, including terminal-stop behavior, but synthetic tests do not prove real edge coverage. No neighbor-recall counterfactual or population accuracy claim.

Browser verification completed: 1440x1000 desktop and 390x844 mobile each passed all 106 tag states, dual direction, pending-not-related wording, source display, six saved answers, expand/jump, reload and no horizontal overflow. Zero page errors and zero remote requests. Desktop company drawer and mobile mixed drawer screenshots were visually inspected. Initial sandbox browser startup stalled and was interrupted without results; explicit external execution completed. This is a saved-answer offline UI, not a live user-submit chat endpoint or production React acceptance.

`verification.json` contains actual request/cache counters; `knowledge-verification.json` preserves the detected source-kind limitation. Existing traversal regression: 12 passed (one pytest cache_dir warning because cache provider was disabled).
