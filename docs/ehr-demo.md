# Hospital EHR presentation

Open `http://127.0.0.1:3200/demo/ehr` on the existing live stack. Sign in with the existing staff token if prompted. Use a desktop browser window, ideally at least 1200px wide.

This is a synthetic external hospital interface. It reuses the staff action API to write FHIR transaction Bundles to hosted Medplum. It cannot write journey nodes, patient snapshots, or frontend patient state. `/staff`, the patient product, Advocate, and Network remain separate and unchanged.

## Prepare the three tabs

1. In EHR, choose **Reset Demo → Reset to triage**. Check-in is complete and triage is ready.
2. Click **Open private patient view**. Keep that new patient tab open. Reset creates a new encounter and patient link; old patient tabs are archived and must be replaced.
3. Open **Open CarePath Network** from the EHR in another tab. It references the same encounter. Refreshing `/demo/ehr` resumes the active encounter through the authenticated, read-only `/api/v1/staff/demo/current` endpoint.

Use the same browser origin (`127.0.0.1:3200`) throughout. The live API remains on port 8200. The fixture stack on port 3100 is unchanged.

## 60–90 second presentation sequence

Allow a little setup time before the timed presentation. The only progression control is **Record in EHR**; its label describes the next event. Wait for real delivery confirmation before the next click.

- **0–20 seconds:** Show the external-system explanation and FHIR preview. Record **Triage completed**, then switch to the already-open patient tab without refreshing. Explain that Medplum's webhook, the Journey Engine, PostgreSQL and SSE delivered the update.
- **20–55 seconds:** Return to EHR. Record **Clinician evaluation started → completed → Bloodwork ordered → Blood sample collected → Laboratory processing started → Bloodwork report finalized → CT imaging ordered → Specialist consultation preauthorized → CT acquisition started → completed**. These are separate existing FHIR actions, not synthetic UI state changes. A final imaging report is still pending after the scan.
- **55–75 seconds:** Record **Imaging report finalized**. Open Network to show the live ANS discovery, verification and submission evidence. The consultation was already clinician-authorized.
- **75–90 seconds:** In the patient tab, open Ask CarePath and ask **“What am I waiting for now?”** once. Let the answer finish; Gemini has a limited request allowance. A deterministic fallback remains available.

Actual timing depends on Medplum, webhook, ANS and model latency. Do not claim instant delivery if an external service is slow. To shorten the on-stage click sequence, rehearse/pre-stage the diagnostics before judging and demonstrate just triage or the final imaging-report event live.

Specialist acknowledgement and response require the existing human Specialist workflow. Network shows only recorded interactions; eligibility or submission does not imply acknowledgement/completion. This page does not add specialist controls or auto-respond on behalf of a clinician.

## Evidence and recovery

- **FHIR Connected** means the latest staff-state request successfully re-read FHIR. It is not a separate webhook or ANS health claim.
- **FHIR transaction confirmed** comes from `fhir_committed` or `projected` command state.
- **Journey revision advanced** requires that command to be `projected` and a greater committed snapshot revision than before the action.
- The timeline's **Source** is the actual snapshot freshness source, such as `webhook` or `reconciliation`. There is no fabricated “patient received” checkmark. Observe the separate patient tab for that proof.
- The FHIR disclosure is explicitly a small planned-field preview, not a full raw resource receipt.
- Next-event selection intersects a presentation ordering with backend `allowed_actions` and skips completed, cancelled or unknown snapshot nodes. This prevents replaying a completed lab milestone whose legacy business status still permits a debug action. No independent workflow state is maintained.
- A failed/ambiguous write is not automatically retried. Check the existing Staff command trace before retrying. Reset can create a fresh encounter if recovery is needed.
- If another tab resets the visit, choose **Reload current visit**, then reopen the new private patient and Network tabs.

## Validation

The opt-in browser script `node scripts/verify_ehr_demo.cjs --live-reset` resets the synthetic visit, clicks the actual EHR UI, verifies hosted FHIR readback and a webhook-backed PostgreSQL update, observes the already-open patient's SSE without navigation, asks one Advocate question, and advances to production ANS submission. It stores sanitized evidence under ignored `work/ehr-acceptance.json` and screenshots under `work/ehr-*.png`.

Use `--skip-advocate` to avoid additional model calls during a rerun. Credentials are loaded into process memory and never printed or written by this test. It requires the existing local Playwright installation under `work/browser/node_modules` and Chrome. It performs real synthetic writes; it is not part of the normal unit test suite.

Focused presentation tests: `node --test frontend/tests/ehr-events.test.cjs`.
