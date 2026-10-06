# Prompt to start the next session

Paste this into a new Claude Code session started in `~/Downloads/atlas`:

---

You are continuing work on ATLAS, my commodity-intelligence app in `~/Downloads/atlas`, which we
are turning into the energy "causation map" from my client's proposal
(`~/Downloads/ATLAS_Causation_Map_Proposal.docx`).

Before anything else, read `CLAUDE.md`, then `docs/HANDOFF.md` (state, how to run it, gotchas,
history), `docs/COMPLETION_PLAN.md` (the plan to finish), and `docs/PROPOSAL_STATUS.md` (what is
built and where to find it). `docs/CAUSATION_PLAN.md` is the detailed log with numbers.

Phase A is done (2026-10-07; HANDOFF.md section 6 lists what it left open). Once I have
reviewed it, start **phase B** of the completion plan:
1. US and Indian states: fuel use by sector for every state (EIA SEDS; PPAC state-wise sales),
   with the Kerala/Tennessee pattern as the template.
2. A consumer template for every country: the eight endpoints in COMPLETION_PLAN.md row 6, each
   weighted from data and labelled "estimated" where the weight is national.

Rules (also in CLAUDE.md): work only in this repo; no Claude API key without asking me; personal-
use data stays operator-only; every size cited or labelled as fitted; each increment checked in
Chrome light and dark, docs updated in the same commit, pushed, and GitHub CI watched to green;
keep `docs/HANDOFF.md`, `docs/PROPOSAL_STATUS.md` and `docs/CAUSATION_PLAN.md` current. Work
autonomously, stop for my review at the end of phase B, and report honestly what was and was
not verified.

Check first that the database container `atlas-db-1` and the worker are running (see HANDOFF.md
section 3); start them if not.

---
