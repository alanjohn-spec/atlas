# Prompt to start the next session

Paste this into a new Claude Code session started in `~/Downloads/atlas`:

---

You are continuing work on ATLAS, my commodity-intelligence app in `~/Downloads/atlas`, which we
are turning into the energy "causation map" from my client's proposal
(`~/Downloads/ATLAS_Causation_Map_Proposal.docx`).

Before anything else, read `CLAUDE.md`, then `docs/HANDOFF.md` (state, how to run it, gotchas,
history), `docs/COMPLETION_PLAN.md` (the plan to finish), and `docs/PROPOSAL_STATUS.md` (what is
built and where to find it). `docs/CAUSATION_PLAN.md` is the detailed log with numbers.

Phases A, B and C are done, and the Overview and menu were revised to explain the product to
clients (all 2026-10-07; HANDOFF.md section 6 lists what each left open). Every remaining step is
in `docs/COMPLETION_PLAN.md` > **Remaining steps**. Once I have reviewed them, start **phase D**
of the completion plan (steps D10a-D11): producers and refiners with
sized exposure (SEC filings for US refiners and producers; Indian oil marketing companies from
cited annual reports; link GEM and OpenStreetMap owners to companies), and basins and fields if
I have downloaded GEM's Global Oil and Gas Extraction Tracker.

Rules (also in CLAUDE.md): work only in this repo; no Claude API key without asking me; personal-
use data stays operator-only; every size cited or labelled as fitted; each increment checked in
Chrome light and dark, docs updated in the same commit, pushed, and GitHub CI watched to green;
keep `docs/HANDOFF.md`, `docs/PROPOSAL_STATUS.md` and `docs/CAUSATION_PLAN.md` current. Work
autonomously, stop for my review at the end of phase D, and report honestly what was and was
not verified. When a step lands, move its "Coming next" box on the Overview into the module it
belongs to, with live numbers.

Check first that the database container `atlas-db-1` and the worker are running (see HANDOFF.md
section 3); start them if not.

---
