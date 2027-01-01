---
description: Arm (or disarm) the ladder live gate, for TODAY or standing until stopped when live.arm_persists is set, behind a required literal YES confirmation. The ladder's order path ships in dry-run and off
argument-hint: [--login NAME] [--stop]
---

`--login NAME` arms (or with `--stop` disarms) the ladder's real account on another broker login instead of the
main one: its `live_accounts.<NAME>` entry, with its own funds, limits, `dry_run`, `arm_persists` and designated
account. Add `--login NAME` to every `live_loop` command below, and read `live` below as that entry. Its arm
record is `~/.cherrypick/state/ladder.<NAME>-live-arm.json` and its job `ladder-live.<NAME>`; the main account's
arm neither covers it nor changes. Name the login and the masked account from `--status` in the readout, in the
question and in the report. A YES for one account never covers another.

Arm the ladder's live gate. **The ladder has an order path (issue #1337) that ships in
dry-run and off.** Arming writes the arm record. While `live.dry_run` is true (the shipped value) a
tick reads the broker and journals the orders it would send, and places and cancels nothing. Real
orders need `live.dry_run: false` set by hand, with every gate held. The arm record starts the
supervisor's `ladder-live` job (from the suite config's `modules.ladder.live`): one `live_loop --once`
tick a minute until `disarm_at` plus its grace, and no job without an arm record. A suite config
with no `live.task_name` for the ladder derives no job, and arming then ticks nothing.

The arm record is `~/.cherrypick/state/ladder-live-arm.json`. Which kind of arm this run gives depends on
the live config's `arm_persists`, which `--status` reports:

- **Per-day** (`arm_persists` false, the shipped value): the record is good for its date only; `disarm_at`
  (default 20:00 ET) ends the day, and tomorrow needs a fresh run of this command.
- **Standing** (`arm_persists` true): the arm holds every trading day until it is stopped (`--stop`, the
  console's switch, or `live_loop --disarm`). Each `disarm_at` still ends that session's buys. It also
  ends by itself when a person switches off `live.enabled`, the `gate0_confirmed` attestation or `modules.ladder.enabled`, or when it was given in dry-run and
  `live.dry_run` is later set to false.

`--stop`: disarm, see "Stop" below. Anything else: the arm flow.

## Arm (default)

0. **Is ladder switched on?** Run the status readout (step 2) first and read the gate
   `modules.ladder.enabled`. If it is failing, stop here and say so; arm nothing and ask nothing.
   (`--install-task` repeats the check, and also refuses while `live.enabled` or `live.gate0_confirmed`
   is off.)

1. **Never reuse an old confirmation.** Ask fresh every time this command runs. A prior "YES", in this
   conversation or any past one, covers nothing.

2. **Pre-flight status readout**, shown before asking so the YES is informed:
   ```bash
   python -m cherrypick.ladder.live_loop --status
   ```
   Present in plain language: every gate with its verdict and reason; the designated account (masked,
   `****1234`); `mode` (`dry-run` or `live`, from `live.dry_run`); `arm_persists` (per-day or standing,
   as above; if a standing arm is already in force, `standing` and `armed_since` say so); `held` (anything an uncertain
   submit is holding); `halt_flag` (it blocks new buys only and never touches resting sells; while it
   is true, **stop here**: arm nothing and ask nothing, since the module refuses to arm under a halt
   and arming never clears one. The person clears it themselves, with the typed `RESUME LIVE` on the
   console's Config page or in the settings tool, and runs this command again. Never delete the file,
   and never send the clearing phrase on their behalf. A standing arm already in force is not ended
   by a halt); the
   symbols the arm covers and the ones added since (`arm_symbols`: `covered`, `new` and `off`; a `new` one buys nothing
   until this run arms it, which needs no disarm first, and an `off` one is switched off in `ladders`, so this
   arm does not cover it); what other real accounts trade too (`overlap`: say each line, it stops
   nothing); the live block's `arm`, `symbols`, `lot_dollars`, any symbol's own settings (`ladders`), the lot caps, `max_open_dollars`
   and the drawdown breaker. A failing config gate, an unset account or an unknown arm is not
   fixed here: report it.
   Check `~/.cherrypick/state/supervisor.last.json` is fresh (under about 90 s old). A stale or absent
   heartbeat means arming is refused.

3. **Show the disclaimer, verbatim, every time** (`DISCLAIMER.md` at the repo root; never paraphrase
   or shorten it). Then ask for explicit confirmation with the AskUserQuestion tool, naming the masked
   account, the arm, every symbol (saying which are new to the arm) and the self-disarm time, with exactly two options: **"YES, I accept
   the disclaimer; arm the ladder for today"** (or, while `arm_persists` is true, **"YES, I accept the
   disclaimer; arm the ladder standing until stopped"**) and **"No, cancel"**. Say plainly in the
   question whether the loop is in dry-run (it sends nothing) or live (`live.dry_run` false: it places
   and cancels real orders), and whether the arm is for today or standing until stopped. Anything but the
   literal YES option stops here with no action taken.

4. **Arm.** Once YES is confirmed:
   ```bash
   python -m cherrypick.ladder.live_loop --install-task
   ```
   This is the agent path: it prompts for nothing, because the YES above is the confirmation. (A person
   without Claude Code arms with `--arm --confirm YES`, which prints the disclaimer itself; never pass
   that flag on a YES you did not get this run.) A refusal (`ok: false`: a config gate off, the module
   off, no supervisor) is final: report it and do not work around it.

5. **Verify and report**: `--status` now shows `armed_today` true. Report the armed-for date, the
   self-disarm time (per-day) or that the arm stands until stopped (`standing` true), and the mode: in
   dry-run nothing will trade. Stop early with
   `/live-ladder-start --stop`, or `python -m cherrypick.ladder.live_loop --disarm`.

## Stop / disarm (`--stop`)

1. Show `python -m cherrypick.ladder.live_loop --status`.
2. Confirm with a plain question.
3. ```bash
   python -m cherrypick.ladder.live_loop --disarm
   ```
   It buys nothing new from then on. The next tick, within a minute, cancels the resting buys and removes the
   arm record; in dry-run, or outside its hours with no buy resting, the record goes at once.
4. When the answer says `disarming`, run `--status` again after a minute and report it: `disarming` null means
   it is done, and `disarming.resting_buys` is how many are left. Report any `warning` as it is worded.

## Escape hatch

`python -m cherrypick.ladder.live_loop --once` runs one tick: it reads the broker and reconciles the
live ledger always, and plans orders only while armed. In dry-run (the shipped value) it sends nothing.
