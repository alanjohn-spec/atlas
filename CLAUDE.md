# ATLAS — Claude operating context

Read in this order: `docs/HANDOFF.md` (state, how to run, gotchas, history) ->
`docs/COMPLETION_PLAN.md` (what to build next) -> `docs/PROPOSAL_STATUS.md` (what is built,
where to find it) -> `docs/CAUSATION_PLAN.md` (detailed log, numbers).

Non-negotiables:
- Work only in this repo. No Claude/Anthropic API key without the owner's approval.
- Personal-use data stays operator-only. Every number is a range with a cited or labelled-fitted
  size; misses are kept and explained, never tuned away.
- A change is done when: all checks pass locally (command in HANDOFF.md section 3), Chrome checked
  light and dark for UI, docs updated in the same commit, pushed, and **GitHub CI watched to green**.
- Commit and push when a piece is done; refresh the shared app; report honestly.
