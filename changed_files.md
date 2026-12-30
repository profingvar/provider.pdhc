# Changed Files

| File | Action | Date |
|------|--------|------|
| provider_portal/docker-compose.yml | Ticket #76: pinned `127.0.0.1:` on 9070/9071 so app/db ports are localhost-only (were binding to 0.0.0.0 → LAN-exposed via colima ssh-mux). Containers recreated; LAN refuses; https://provider1.pdhc.se/api/v1/health returns 200. | 2026-04-16 |
| readme.md | Created | 2026-03-20 |
| progress.md | Created/Updated | 2026-03-20 |
| changed_files.md | Created/Updated | 2026-03-20 |
| start.sh | Created | 2026-03-20 |
| safe_restart.sh | Created | 2026-03-20 |
| provider_portal/CLAUDE.md | Created | 2026-03-20 |
| provider_portal/requirements.txt | Created | 2026-03-20 |
| provider_portal/.env | Created | 2026-03-20 |
| provider_portal/.env.production | Created | 2026-03-20 |
| provider_portal/config.py | Created | 2026-03-20 |
| provider_portal/Dockerfile | Created | 2026-03-20 |
| provider_portal/docker-compose.yml | Created | 2026-03-20 |
| provider_portal/static/css/pdhc.css | Copied | 2026-03-20 |
| provider_portal/app/__init__.py | Created | 2026-03-20 |
| provider_portal/app/extensions.py | Created | 2026-03-20 |
| provider_portal/app/errors.py | Created/Updated | 2026-03-20 |
| provider_portal/app/models/__init__.py | Created | 2026-03-20 |
| provider_portal/app/models/provider.py | Created | 2026-03-20 |
| provider_portal/app/models/api_key.py | Created/Updated | 2026-03-20 |
| provider_portal/app/models/provider_task.py | Created | 2026-03-20 |
| provider_portal/app/models/task_audit_log.py | Created | 2026-03-20 |
| provider_portal/app/models/submission_receipt.py | Created | 2026-03-20 |
| provider_portal/app/models/careplan_cache.py | Created/Updated | 2026-03-20 |
| provider_portal/app/services/__init__.py | Created | 2026-03-20 |
| provider_portal/app/services/access_session.py | Created | 2026-03-20 |
| provider_portal/app/services/task_intake.py | Created | 2026-03-20 |
| provider_portal/app/services/queue_management.py | Created | 2026-03-20 |
| provider_portal/app/services/acknowledgement.py | Created | 2026-03-20 |
| provider_portal/app/services/careplan_details.py | Created | 2026-03-20 |
| provider_portal/app/services/guided_response.py | Created | 2026-03-20 |
| provider_portal/app/services/report_submission.py | Created | 2026-03-20 |
| provider_portal/app/services/receipt.py | Created | 2026-03-20 |
| provider_portal/app/api/__init__.py | Created/Updated | 2026-03-20 |
| provider_portal/app/api/auth.py | Created | 2026-03-20 |
| provider_portal/app/api/provider_tasks.py | Created | 2026-03-20 |
| provider_portal/app/api/audit.py | Created | 2026-03-20 |
| provider_portal/app/api/keys.py | Created | 2026-03-20 |
| provider_portal/app/web/__init__.py | Created | 2026-03-20 |
| provider_portal/app/web/views.py | Created/Updated | 2026-03-20 |
| provider_portal/templates/base.html | Created/Updated | 2026-03-20 |
| provider_portal/templates/dashboard.html | Created/Updated | 2026-03-20 |
| provider_portal/templates/login.html | Created | 2026-03-20 |
| provider_portal/templates/tasks.html | Created | 2026-03-20 |
| provider_portal/templates/task_detail.html | Created | 2026-03-20 |
| provider_portal/templates/report_form.html | Created | 2026-03-20 |
| provider_portal/templates/receipts.html | Created | 2026-03-20 |
| provider_portal/templates/audit.html | Created | 2026-03-20 |
| provider_portal/templates/404.html | Created | 2026-03-20 |
| provider_portal/docs/api_contract.md | Created | 2026-03-20 |
| provider_portal/docs/auth_scope_matrix.md | Created | 2026-03-20 |
| provider_portal/docs/operational_runbook.md | Created | 2026-03-20 |
| provider_portal/tests/__init__.py | Created | 2026-03-20 |
| provider_portal/tests/conftest.py | Created/Updated | 2026-03-20 |
| provider_portal/tests/test_auth.py | Created/Updated | 2026-03-20 |
| provider_portal/tests/test_task_intake.py | Created/Updated | 2026-03-20 |
| provider_portal/tests/test_acknowledgement.py | Created/Updated | 2026-03-20 |
| provider_portal/tests/test_report_submission.py | Created/Updated | 2026-03-20 |
| provider_portal/tests/test_guided_response.py | Created | 2026-03-20 |
| provider_portal/tests/test_error_handling.py | Created | 2026-03-20 |
| provider_portal/tests/test_audit.py | Created | 2026-03-20 |
| provider_portal/tests/test_security.py | Created | 2026-03-20 |
| provider_portal/tests/test_all_endpoints.py | Created | 2026-03-20 |
| provider_portal/config.py | Modified — added PROVIDER_TOKEN, PUSH_SECRET | 2026-03-24 |
| provider_portal/app/models/inbound_request.py | Modified — added fhir_resource, patient_guid, contract_guid, grant_token columns | 2026-03-24 |
| provider_portal/app/services/upstream_client.py | Rewritten — PAT auth, feed/download/report/ack methods + legacy kept | 2026-03-24 |
| provider_portal/app/services/subscription.py | Rewritten — two-path sync: feed (PAT) vs legacy (API key) | 2026-03-24 |
| provider_portal/app/services/request_mapper.py | Updated — added from_feed_item(), from_downloaded_bundle() for FHIR format | 2026-03-24 |
| provider_portal/app/services/status_callback.py | Rewritten — composite key report submission + legacy fallback | 2026-03-24 |
| provider_portal/app/services/report_submission.py | Modified — passes report_payload to upstream callback | 2026-03-24 |
| provider_portal/app/api/__init__.py | Modified — registered inbound module | 2026-03-24 |
| provider_portal/app/api/inbound.py | Created — push receiver: POST /inbound/push with X-Push-Secret validation | 2026-03-24 |
| provider_portal/app/web/views.py | Modified — added /docs page and /docs/download routes | 2026-03-24 |
| provider_portal/templates/base.html | Modified — added Docs nav link (logged in + logged out) | 2026-03-24 |
| provider_portal/templates/docs.html | Created — documentation download page | 2026-03-24 |
| docs/provider_user_guide.md | Created — non-technical user guide for providers | 2026-03-24 |
| docs/provider_technical_guide.md | Created — technical integration guide (API, auth, FHIR, security) | 2026-03-24 |
| provider_portal/tests/test_subscription.py | Updated — added 5 feed-based tests, legacy tests use _make_legacy_svc() | 2026-03-24 |
| provider_portal/app/models/inbound_request.py | Modified — added organisation_guid, grant_expires_at columns | 2026-04-01 |
| provider_portal/app/models/gateway_receipt.py | Created — GatewayReceipt model for observation receipts from gateway.pdhc | 2026-04-01 |
| provider_portal/app/models/__init__.py | Modified — registered GatewayReceipt | 2026-04-01 |
| provider_portal/app/api/receipts.py | Created — POST /receipts/ingest endpoint for gateway receipt ingestion | 2026-04-01 |
| provider_portal/app/api/__init__.py | Modified — registered receipts module | 2026-04-01 |
| provider_portal/app/api/inbound.py | Modified — extended meta.tag extraction (contract_guid, organisation_guid, expires_at) | 2026-04-01 |
| provider_portal/config.py | Modified — added GATEWAY_SERVICE_KEY | 2026-04-01 |
| provider_portal/app/web/views.py | Modified — added gateway_receipts page and count to dashboard | 2026-04-01 |
| provider_portal/templates/base.html | Modified — added Gateway nav link | 2026-04-01 |
| provider_portal/templates/dashboard.html | Modified — added Gateway Receipts card | 2026-04-01 |
| provider_portal/templates/gateway_receipts.html | Created — gateway receipts list page | 2026-04-01 |
| provider_portal/migrations/versions/a3f9e2b71c04_add_gateway_receipts_and_grant_fields.py | Created — migration for gateway_receipts table + inbound_requests grant columns | 2026-04-01 |
| provider_portal/tests/test_gateway_receipts.py | Created — 8 tests for receipts ingest + push meta.tag extraction | 2026-04-01 |
| provider_portal/docs/api_contract.md | Updated — added inbound/push and receipts/ingest endpoint docs | 2026-04-01 |
| provider_portal/docs/auth_scope_matrix.md | Updated — added push and gateway service key auth rules | 2026-04-01 |
| progress.md | Updated — Phase 7 results | 2026-04-01 |
| changed_files.md | Updated | 2026-04-01 |
| docs/widget_content_design.md | Created — FHIR packaging design for provider visual content to CDR/patient dashboard | 2026-04-01 |
| docs/data_package_reference.md | Created — Inbound/outbound data package reference with ** marking for echoed fields | 2026-04-02 |
| docs/data_package_reference.md | Revised — added Sections 8-12: reform specs for contract.pdhc, request.pdhc, gateway.pdhc | 2026-04-02 |
| docs/data_package_reference.docx | Regenerated — Word version with reform sections | 2026-04-02 |
| docs/data_package_reference.md | Revised — added resolvable contract URLs, two-list scope (request_scope + return_scope), vocabulary API reference | 2026-04-02 |
| docs/data_package_reference.docx | Regenerated — Word version with latest revisions | 2026-04-02 |
| provider_portal/migrations/versions/c08785713a09_initial_migration.py | Fixed — added missing create_table for inbound_requests (#65) | 2026-04-16 |
| provider_portal/.env | Quoted PROVIDER_NAME value with space so bash source doesn't fail | 2026-04-16 |
| start.sh | Split DB port (9071) out of APP_PORTS kill list — killing it broke colima docker tunnel; added OBJC_DISABLE_INITIALIZE_FORK_SAFETY=YES for gunicorn forks on macOS | 2026-04-16 |
| provider_portal/app/__init__.py | Ticket #70 — /api/v1/health adds Access-Control-Allow-Origin https://www.pdhc.se + Methods GET + Vary: Origin + Cache-Control: no-store so services.html can use mode:'cors'. Local was stale: pulled server version first (had ticket 7 reconcile + ticket 9 Stockholm filter), then added CORS. | 2026-04-16 |
| provider_portal/app/services/status_callback.py | 2026-05-13 — Fixed silent observation-loss bug: when `report_payload` is present, REQUIRE `GATEWAY_SERVICE_URL` (+ PAT, grant_token, patient_guid). Missing any → loud ERROR log + keep data local. No more silent fallback to request.pdhc (which 200 OKs but discards observations). Status-only path now passes `path='/provider/status'` (canonical on request.pdhc). |
| provider_portal/app/services/upstream_client.py | 2026-05-13 — `submit_report()` gained optional `path` parameter (default `/provider/report`). Used to direct status-only calls to request.pdhc's canonical `/provider/status` path. |
| provider_portal/tests/test_status_callback.py | 2026-05-13 — NEW. 4 tests covering: (1) missing GATEWAY_SERVICE_URL with payload → no upstream push + ERROR log, (2) full config → push goes to gateway not request, (3) status-only routes to request.pdhc, (4) missing grant_token blocks the push. Tests pass when isolated; bundled-run fails on pre-existing `keyauth_users` table-redef issue. |
- provider.pdhc/docs/provider_technical_guide.md (Port Allocation section)

## 2026-10-15 — #708 sibling smoke
- deploy/smoke_siblings.py  (NEW: 11 read-only checks against request, gateway, plan)

#930 — bare `postgresql://` DSN converted to `+psycopg2` (2026-11-05)
---------------------------------------------------------------------
/Users/martiningvar/T7_sidewinder/provider.pdhc/provider_portal/docker-compose.yml:32

SQLAlchemy==2.0.52 pinned. `requirements.txt` already carried #785's comment
block explaining this mitigation while the compose did not apply it.

WHY. SQLAlchemy 2.1 resolves a bare `postgresql://` to psycopg **v3** (#711).
This service installs `psycopg2-binary` and not psycopg v3, so a bare scheme
lets the INSTALLED SQLAlchemy pick a driver that is absent and the app
crash-loops on the next `--build`. Verified it passes nothing to a raw
`psycopg2.connect()` (which cannot parse a `+driver` scheme) — the DSN goes to
SQLAlchemy only.

NOT DEPLOYED and nothing regresses without it: a config-only compose change
needs `docker-compose up -d` WITHOUT `--build`. The deployed compose still has
to be compared (#940) — gateway's deployed copy already said `+psycopg2` while its
repo copy did not, which is how this drift was found at all.

Guarded by `tools/audit_dsn_drivers.py` (exit 1 on any bare DSN, 20 paired
tests). The claim "all 21 services now use +psycopg2 explicitly (#711)" was
false for 11 files; a hand survey cannot be the gate here.

#941 — pdhc_keyauth is version-controlled at last (2026-11-05)
--------------------------------------------------------------
NO FILE IN THIS REPO CHANGED. Recorded here because this service's auth comes
from a directory outside it.

`provider.pdhc/pdhc_keyauth` is a symlink to `~/T7_sidewinder/pdhc_keyauth`, which held
680 lines of Flask auth code under NO version control from 2026-04-05 until
now — tracked by no repo, invisible to `git status`. It is a git repo of its
own as of 355016e, with a README carrying the measurements.

Nothing changed at runtime: same inode, symlink untouched, and this suite is
green afterwards. No production change either — the one unreleased fix in
there (#563's idempotent `define_models`) is test-only, because a deployed
process calls `create_app()` once per gunicorn worker.

Worth knowing about this service specifically: on miserver the three consumers
have THREE INDEPENDENT real directories, not symlinks, all holding the
pre-#563 copy. So a fix made on the Mac does not propagate to production here,
and a fix made in production to one service does not reach the other two.

Open: whether to consume it as a submodule or a package. This line used to say
"#943 holds that decision, since it is the same question as the 14 modules
copied across repos". #943 was CLOSED 2026-11-06 with its premise disproved:
there is no 14-module problem (its largest group was Flask-Migrate's generated
migrations/env.py, in 14 repos), session_headers.py has ONE code variant across
seven repos rather than four, and the copies are a documented deliberate choice.
So pdhc_keyauth is now the only live instance of this question and must be
decided on its own merits. See CLAUDE.md §4.


--- 2026-11-06 — #945: rotation test asserted a flag, not a decision ---

provider_portal/tests/test_security.py   test_key_rotation_api strengthened

Found by mutation-testing the cgm.pdhc port of this file. Of the six tests,
test_key_rotation_api was the ONLY one that could not see the enforcement being
removed: under a mutation making ApiKey.is_valid() always return True, and
under one making authenticate() stop calling it, this test still passed. It
asserted `api_key.revoked is True` — a field value — and that the NEW key
works, but never that the OLD secret stops working, which is the whole point of
rotating.

Added that assertion. It now fails under both mutations, as the other three
rejection tests already did.

The enforcement modules are byte-identical between the two services: restoring
them after each mutation produced the same sha256 in both repos
(api_key.py 54b0059bf189, access_session.py 12b3c98bbaee).

Suite: 97 passed, before and after (an assertion was added, not a test).


--- 2026-11-06 — #946 step 1: this repo is one half of a DELIBERATE fork ---

No files changed. Measurement only, recorded because the next person to edit a
shared file needs it.

cgm.pdhc and provider.pdhc are one codebase forked into two repos: same layout
under two top names, distinct inodes, no symlinks. 46 tracked .py files share a
relative path — 23 have IDENTICAL code, 23 have DRIFTED.

Step 1 asked whether the drift is deliberate feature work or accidental edit
drift. It is deliberate, and the evidence is that the vocabularies are DISJOINT:

  monitoring     cgm 51 occurrences in 11 files   provider 0
  in_progress    cgm 0                            provider 2
  observe        cgm 25 in 6 files                provider 0
  monitoring_interval_seconds / total_observations_submitted / last_observation_at
                 cgm 5 / 15 / 9                   provider 0 / 0 / 0

A half-finished rename leaves BOTH vocabularies in one repo. These do not
overlap at all. cgm also carries four extra provider_task columns for
continuous monitoring, so converging would undo real feature work.

The three equal-length drifted files, diffed in full: tests/conftest.py differs
only in a fixture NAME, and app/models/task_audit_log.py and
app/services/report_submission.py each differ by one domain word
('observe' in VALID_ACTIONS; 'monitoring' vs 'in_progress' in the accepted
status tuple). No accidental drift among them.

TWO INSTRUMENT ERRORS WORTH NOT REPEATING. Both repos have an UNTRACKED venv/
inside <name>_portal/, so a `grep --include='*.py'` of the directory counts
pygments' own keyword lists — that is how a first pass reported 'observe' in
provider, where there is none. Count on `git ls-files`. And the first control
chosen was 'observe' itself, which appears in only one repo, so it could not
prove the reader had opened the other repo's files at all; replaced with real
positive controls (acknowledge 55, dispatched 55, receipt_token 247 in
provider) and a negative one (a nonsense symbol, 0 in both).

THE RULE THIS ESTABLISHES. The 23 identical files are shared infrastructure —
app/api/auth.py, app/api/keys.py, app/models/api_key.py, audit.py, receipt.py,
sync_state.py, access_session.py and the rest — kept byte-identical by hand with
nothing recording that they must be. MIRROR a change to those. Do NOT mirror
the drifted 23; the two services mean different things by that code.

#945 the same day is the live precedent: a test written for cgm exposed a weak
assertion in provider's identical module, and the fix went into both. Restoring
those modules produced the same sha256 in each repo (api_key.py 54b0059bf189,
access_session.py 12b3c98bbaee) — a cheap way to check a file is still shared.

RATIFIED by the operator 2026-11-06: the two services DIVERGE. The drifted 23
are deliberate domain difference, not debt, and are not to be reconciled. The
identical 23 REMAIN a hand-mirrored shared set — ratifying divergence did not
dissolve them, so "diverge" does not mean "mirror nothing". Replacing the hand
with a mechanism is a separate decision. Recorded in CLAUDE.md §4.

## #1011 — plan_client sends the read_only plan key (2026-11-23)
- /Users/martiningvar/T7_sidewinder/provider.pdhc/provider_portal/app/services/plan_client.py — plan_read_headers(), sent on every plan read; warn once when unset
- /Users/martiningvar/T7_sidewinder/provider.pdhc/provider_portal/config.py — PLAN_SOURCE_SERVICE, PLAN_SERVICE_KEY
- /Users/martiningvar/T7_sidewinder/provider.pdhc/provider_portal/.env.example — PLAN_BASE_URL, PLAN_SOURCE_SERVICE, PLAN_SERVICE_KEY
- /Users/martiningvar/T7_sidewinder/provider.pdhc/deploy/smoke_siblings.py — keyed plan probes; key-accepted check
- /Users/martiningvar/T7_sidewinder/provider.pdhc/provider_portal/tests/test_plan_client_key_1011.py (NEW)
- /Users/martiningvar/T7_sidewinder/provider.pdhc/progress.md, /Users/martiningvar/T7_sidewinder/provider.pdhc/changed_files.md

## 2026-12-30 — T-0015: PDHC Clinical Note v1.0
- changed_files.md
- progress.md
- provider_portal/app/api/inbound.py
- provider_portal/app/api/provider_tasks.py
- provider_portal/app/services/__init__.py
- provider_portal/app/services/clinical_note.py
- provider_portal/app/services/guided_response.py
- provider_portal/app/services/plan_client.py
- provider_portal/app/services/report_submission.py
- provider_portal/app/services/request_mapper.py
- provider_portal/app/services/upstream_client.py
- provider_portal/app/web/views.py
- provider_portal/docs/api_contract.md
- provider_portal/docs/provider_user_guide.md
- provider_portal/static/js/clinical-note.js
- provider_portal/templates/_clinical_note_field.html
- provider_portal/templates/base.html
- provider_portal/templates/clinical_note_form.html
- provider_portal/templates/clinical_note_unsaved.html
- provider_portal/templates/receipts.html
- provider_portal/templates/report_form.html
- provider_portal/templates/task_detail.html
- provider_portal/tests/test_clinical_note_0015.py
- provider_portal/tests/test_qc_provider_hardening.py
