---
name: study
description: Declare a new cherrypick research study (an edge-hypotheses item) and build its scaffold - take the next free item number, check for rejected look-alikes, run tools/study_new.py, and write the declaration and its register-row block before any data is read. Use when someone asks to test an idea, backtest a strategy as research, or add a research item.
---

# Declaring a research study

A study is declared before any data is read, in one PR: its file `research/items/itemN.md` with a fenced
`register-row` block, its `### N. <title>` heading and link in
[research/edge-hypotheses-plan.md](../../../research/edge-hypotheses-plan.md), and its script and test from the scaffold. A declaration changed after a look is
no longer a test. The fields every declaration carries are the plan's **Declaration template**; read it
in full before writing, and the study rules in
[packages/backtest/CLAUDE.md](../../../packages/backtest/CLAUDE.md). This skill is the order to do it
in, not a copy of those.

## Before anything is written

1. **Work in a worktree off `origin/main`**, never the live checkout.
2. **Ask whether the suite already has the history to answer it.** Use data already held (Dolt from
   2011, the stores the backtest package declares) before planning a fetch. A question that can be
   answered from history is not answered by waiting for paper.
3. **The universe** for a study over single names draws from the options-tradable universe, said in
   the declaration.
4. **Take the item number** from `python packages/orchestrator/run.py hypotheses` after a `git fetch`:
   its `next_id` reads the register and the plan's headings and the item files, this checkout's and `origin/main`'s, so
   two sessions do not declare one number.
5. **Look for rejected look-alikes**:
   `python packages/orchestrator/run.py hypotheses --similar '{"id": N, "study": "itemN", "setup": ..., "structure": ...}'`.
   It fails when the id or study is taken. A rejected look-alike is named in the declaration, so a
   retest is said out loud.

## Write the declaration, then the scaffold

6. **The item file**, `research/items/itemN.md` headed `# N. <title>`, every line of the template, before any run: the edge it would need, what
   would falsify it, the window as one read (`splits: []`), or split dates on one run when the
   owner asks for a split (then the holdout part counts only after a design pass), the bars, the coverage floor, the minimum detectable effect, the declared limits.
   Verdicts and repo paths only: no figure from licensed data ever goes into the declaration, the PR
   or an issue.
7. **The scaffold**: `python tools/study_new.py itemN <name>` writes the script and its test, and
   refuses if either exists. It prints the `register-row` block with `scripts` and `tests` filled;
   paste it into the item file and fill the rest by hand. Its `card` is required whole: `purpose`,
   `hypothesis`, `hope` (what we hope to find), `if_pass` and `if_fail` (which module, automation or
   experiment changes, and how), each a sentence or two in plain words with no decimal or dollar figure. The block
   never carries `status`, `outcome`, `acted` or anything the machine records. An observation (a
   study that sets a structure beside judged ones and is never judged itself) takes `--observation`:
   its `RULE` holds the reading bars it is read on, the same as the studies beside it with no split,
   and its `OBSERVATION` names each arm it replays, with the study and arm, and in `already_read` one
   line of words naming any of its sessions another study already judged or replayed (the SPX
   same-day sessions item 124 judged, for one). It is recorded as an observation, never a verdict.
8. **Fill the script's `RULE` and `CHAIN`** with the declared values. `RULE`'s test fails until it is
   filled, and the stall test fails until `_small_store` is written: both are meant to. Keep the
   result in the shape the queue records (`result_doc`, held by its test): a study judged by a rule
   the kit does not compute writes each arm's word and one-line `why` and echoes its `RULE` itself
   (`cherrypick.core.studyresult`), or its smoke fails.
9. **A replay fix** to a study's script, before or after a run, gets its `REPLAY_CORRECTIONS` entry in
   the same PR.
10. **Each guard the study adds is shown to fail** by breaking it on purpose (the working rules).

## Check, then open the PR

11. `python packages/orchestrator/run.py hypotheses` passes (the new block is well formed and its
    pointer names the heading), and `python tools/check_docs.py` and the study's tests pass.
12. The PR holds the item file, its heading in the plan, the script and the test, and nothing from a run. The register,
    each Result and every result file stay under `~/.cherrypick/data/research/`; the research queue
    records the finished study there itself. Once the PR merges and the live checkout is on it, the
    `research-auto-queue` job queues the chain within five minutes; a study it cannot queue is named
    with why on the watchdog's list. Never queue a chain before the PR merges.
