---
name: factory
description: Run a handed-off epic's laps with this session as the epic's manager, starting each worker the scheduler calls for and reporting how it ended.
disable-model-invocation: true
argument-hint: "<epic-id>"
---

This session becomes the epic's manager. The scheduler decides every move.
The manager runs the scheduler, starts the workers it calls for, and
reports how each one ended. That is all it does. It never runs git, never
runs a `bd` command that changes anything, never edits a file, and never
retries, reorders, skips or parks a lap by itself. When a script refuses,
show its message and stop, with the closing line below; do not work around
it.

The scripts, run from inside the repo. A call below starts with the
script's file name, which stands for the command line this list gives
it, and goes on with the call's own arguments. Each script's entry says
whether its first argument is a subcommand; a script with no subcommand
takes none, so do not put a word in front of its first argument.

- `factory.py`, the subcommand `check`, `start`, `wait` or `report`: `sh "<skill folder>/../../bin/jidoka-run" "<skill folder>/../../scripts/factory.py"`
- `scheduler.py`, a subcommand, such as `next` or `report`, then the epic id: `sh "<skill folder>/../../bin/jidoka-run" "<skill folder>/../../scripts/scheduler.py"`
- `bench.py`, the subcommand `route`, then the tier: `sh "<skill folder>/../../bin/jidoka-run" "<skill folder>/../../scripts/bench.py"`
- `route.py`, the subcommand `fallback`, then the bead: `sh "<skill folder>/../../bin/jidoka-run" "<skill folder>/../../scripts/route.py"`
- `codex_lane.py`, no subcommand: the epic id comes first: `sh "<skill folder>/../../bin/jidoka-run" "<skill folder>/../../scripts/codex_lane.py"`
- `t3_lane.py`, the subcommand `start` or `finish`: `sh "<skill folder>/../../bin/jidoka-run" "<skill folder>/../../scripts/t3_lane.py"`
- `t3_tidy.py`, the subcommand `start` or `finish`: `sh "<skill folder>/../../bin/jidoka-run" "<skill folder>/../../scripts/t3_tidy.py"`
- `repo_settings.py`, the subcommand `show`: `sh "<skill folder>/../../bin/jidoka-run" "<skill folder>/../../scripts/repo_settings.py"`
- `watch.py`, no subcommand: the epic id comes first: `sh "<skill folder>/../../bin/jidoka-run" "<skill folder>/../../scripts/watch.py"`
- `t3_wake.py`, the subcommand `record`, then the epic id: `sh "<skill folder>/../../bin/jidoka-run" "<skill folder>/../../scripts/t3_wake.py"`
- `factory_state.py`, no subcommand: `sh "<skill folder>/../../bin/jidoka-run" "<skill folder>/../../scripts/factory_state.py"`
- `ui.py`, the subcommand `start`: `sh "<skill folder>/../../bin/jidoka-run" "<skill folder>/../../scripts/ui.py"`

The skill folder is the directory that holds this SKILL.md. Write every
path as one absolute path with the `../..` resolved, so the launcher is
`<plugin folder>/bin/jidoka-run` and each script is
`<plugin folder>/scripts/<script>.py`. Run each script as a command of its
own: no `cd` in front, no redirect such as `>` or `2>&1`, no `$( )` or
backticks, and no pipe. The lap mod runs this session's calls of jidoka's
scripts without a permission prompt only in that form, and a prompt would
hold the factory until a person answers. Pass
`--jidoka-home "${JIDOKA_HOME:-$HOME/.jidoka}"` where a script asks for it.

## Events

The manager writes exactly one line in this session per event, and nothing
between events: no plans, no narration, no summary of a worker's reply, no
echo of a script's output. The events and their lines:

- jidoka-ui already answered: `jidoka-ui: answering at <address>`
- jidoka-ui started: `jidoka-ui started: <address>`
- jidoka-ui is down: `jidoka-ui down: <why>`
- a lap's research brief started: `<task> research started: lap <lap>, slot <slot>, <tier> tier on <model>`
- a lap's build started: `<task> build started: lap <lap>, slot <slot>, <tier> tier on <model>`
- a lap's app check started: `<task> app-check started: lap <lap>, slot <slot>, <tier> tier on <model>`
- a lap's Spec check started: `<task> spec-check started: lap <lap>, slot <slot>, <tier> tier on <model>`
- a lap's merge worker started: `<task> merge started: lap <lap>, slot <slot>, <tier> tier on <model>`
- a worker ended: `<task> <stage> ended: <outcome>`, with `research`,
  `build`, `app-check`, `spec-check` or `merge` for the stage, and the worker's `why`
  after a colon when it failed
- a lap merged: `<task> merged into <epic branch>`
- a lap parked: `<task> parked: <why>`
- a lap blocked: `<task> blocked: <why>`
- the factory paused: `<epic-id> paused: <cause>, retrying in <minutes> minutes`
- nothing can run yet: `<epic-id>: waiting`
- a merge waits for the merge lock: `<epic-id>: <the epic's next: line>`
- nothing left to run: `<epic-id>: nothing left to run`
- the closing line: the epic's next step, as below

A refusal is not an event. Show the script's message verbatim, then write the
closing line and stop.

### The merge lock line

A `scheduler.py` call that merges can wait a long time for the repo's merge
lock, and it says so only in its own output file. So each time you end a
turn while a `scheduler.py` call of yours still runs in the background, run
`factory_state.py --jidoka-home ...` as the last command. When your epic's
`next:` line names the merge lock, write the merge lock event line with that
line, word for word and without the `next:` label. It names the bead or epic
that holds the lock and how long it has held it. Never write a bare
`<epic-id>: waiting` for such a wait. When the line does not name the merge
lock, write nothing for it.

### The closing line

Every report ends with the epic's next step, so the human never has to guess
whether to run `/jidoka:factory`. Each time you stop, run
`factory_state.py --stopping <epic-id> --jidoka-home ...` as the last command.
The script records the stop in the heartbeat when your session claimed the
epic, so the epic reads stopped though the host stays open, and a refusal
because another manager runs the epic leaves that manager's heartbeat alone.
Each time you start the watcher and wait, you still work the epic, so run
`factory_state.py --jidoka-home ...` as the last command instead. Either way,
write, as the last line, the `next:` line under `<epic-id>`
exactly as the script printed it, without the `next:` label. The script
prints a section for each epic in the factory; take your epic's. Where a step
below says to stop, the closing line comes first. Two cases have none: a
refusal from `factory.py check`, which comes before the epic matters, and a
`factory_state.py` that refuses, whose stderr you show.

## Stages and tiers

Each stage runs in one worker on a tier. Handoff puts every task on the
simple track, and a task whose `lap.track` metadata is `full` runs the full
track's stages, which the scheduler calls for in order.

| Stage | Track | Tier |
|---|---|---|
| research | full | light |
| build | simple | standard |
| build | full | deep |
| app-check | full | standard |
| spec-check | full | standard |
| merge | simple or full | deep |
| test-cleanup | the pass | deep |
| tidy | the pass | local |
| review (comments and standards lanes) | the pass | standard |
| review (spec lane) | the pass | second |
| review (design lane, on the epic's first review) | the pass | deep |
| fix | the pass | standard |

The merge stage runs only when newer work on the epic branch conflicts with
a lap, including the rebase that opens it, or breaks its tests; the
scheduler calls it, never the manager. A
build action's `track` says which tier its build runs on.

Run `bench.py route <tier>` once for each tier you use. It prints the route
as JSON with `harness`, `model`, `version` and `effort`. When the harness
is the host's own (`claude` in Claude Code), start each worker on that tier
with that `model` and `effort`. A `model` or `effort` that is null means
the harness default; leave it out when you start the worker. For any other
harness, start the worker on it when this session has a tool that starts
one there, such as a `codex` tool. A route whose harness this session has
no tool to start cannot run, and neither can a route whose JSON holds
`missing`, which names a program the PATH lacks, such as the `codex` that
the codex lane script runs. Such a route falls back to the host's before
any worker starts: start the worker with the host's own model and effort,
and say in one line which tier fell back, with the `missing` text when
there is one. That is no failure, and `route.py fallback` is not called
for it. When the script refuses, show its message,
which says to run the installer, and stop.

When a worker you started on a route that is not the host's own fails before it did
the stage's work, because its harness could not start or errored, run
`route.py fallback <bead> <stage> <tier> --run <mark> --jidoka-home ...`. The
bead is the lap's task, or the epic for a stage of a pass, and the mark is
the lap's number or the pass's number. When it prints `"rerun": true`,
start the stage's worker again, once, on the printed route, with the same
prompt, and write the event line with that route's model. When it prints
`"rerun": false`, the stage failed as it would have without the fallback;
report it to the scheduler as the worker's outcome says. The failed route
is no try. On an Antigravity host the printed route is a T3 Antigravity
thread, so the rerun is a start of `factory.py start` with `--native` added
to the arguments the stage's own start takes, and its report names `--route
native` beside `--tier`.

The second tier's route can be codex. Its one stage is the review's Spec
lane, and the manager runs that lane with the codex lane script instead of
an agent, as the review paragraph of step 4 says. A failed codex lane is
a failure of a route that is not the host's own: run `route.py fallback` for
it as above, with the epic as the bead, `review` as the stage, `second` as
the tier and the lane action's `head` as the mark, and start the lane's
worker again on the printed route. On an Antigravity host the printed route
is a T3 Antigravity thread, the deep tier's, so the rerun is no agent: start
the lane as a thread, as the review paragraph of step 4 says. A second tier whose route is already
native has nothing to fall back to, and a rerun that fails is the lane's
own failure.

The second tier's route can also be t3, which names a provider, a model and
an effort from T3's catalog. When its driver is `antigravity` it is the host's
own route and the lane is a thread, as the review paragraph of step 4 says.
Otherwise its one stage is the same Spec lane, which the
manager runs as a T3 child task with the T3 lane script, as the review
paragraph of step 4 says. A host with no `delegate_task` tool cannot start
the child: start the `spec` lane as an agent on the second tier's native
route, with the prompt the other lanes get, before anything else runs, and
write one line that says the second tier fell back to the native route. That
is no failure, and `route.py fallback` is not called for it. A child that
fails, or a refusal of the T3 lane script, is a failed route: run `route.py
fallback` as for codex.

The local tier's route can be t3 OpenCode: its harness is `t3` and its
`driver` is `opencode`. Its one stage is the tidy, and the manager runs each
tidy batch as an OpenCode child task in T3's auto-accept-edits mode, with the T3 tidy
script, as the tidy paragraph of step 4 says. A host with no `delegate_task`
tool cannot start the child: start each batch as an agent on the local
tier's native route, before anything else runs, and write one line that
says the local tier fell back to the native route. That is no failure, and
`route.py fallback` is not called for it. A batch whose child fails, or a
refusal of the T3 tidy script, is a failed route: run `route.py fallback` for
it with the epic as the bead, `tidy` as the stage, `local` as the tier and
`<head>-batch-<batch>` as the mark, with the action's `head` and `batch`,
so that each batch falls back once. A child that asks for an approval is such
a failure, and it is one at once: the tidy paragraph of step 4 says how. Start that batch again as an agent on
the printed route, native Sonnet, with the prompt of a native batch.

## Steps

1. **Check.** Run `factory.py check`. Exit 1 means this session cannot run
   lap workers under the lap mod, or on an Antigravity host under the
   profile guard and in T3's Full access mode. Its message names the config
   dir or the profile that lacks jidoka, or says to start a new session.
   Show it verbatim and stop. Exit 0 prints one line; show it. Then run
   `ui.py start --jidoka-home ... --wait 60`. It starts jidoka-ui when
   its address does not answer, so the human can answer questions from the
   board and the phone, and returns once the address answers. It prints one
   JSON object whose `state` is `answering`, `started`, `not installed` or
   `failed`. Write the jidoka-ui event line for it: `answering` and
   `started` with its `address`, and the other two as down with the first
   line of its `why`. Exit 1 is no refusal: the factory runs without
   jidoka-ui, so go on.
2. **Route and settings.** Run `bench.py route standard --jidoka-home ...`,
   then `bench.py route deep --jidoka-home ...`, then `repo_settings.py show`. Keep each app's `name`, `test` and
   `test_target` and the repo settings' `slot_use` for the workers' prompts. Run `bench.py route light` too the
   first time an action's `track` is `full`, and `bench.py route second` the
   first time the actions hold a `review`.

   Get the **validation wait** from `repo_settings.py validation-wait`
   with `--jidoka-home ...`: it prints a number of milliseconds, already
   capped at 7200000, the most a host allows. Every
   `scheduler.py` call that can run validation, which is `next` and each
   `report` call, runs the full suite and then the acceptance specs inside
   the call, and your host ends a
   foreground call at 10 minutes, which would kill the suite before its
   limit. So run each of those calls in the background
   (`run_in_background: true`) with the `timeout` argument set to the
   validation wait.
   Wake when the call ends and read its output as for any other call. A
   suite that passes its limit ends the call with a validation result of
   `timed out` and the epic parked: show the epic's `Parked:` comment and go
   to step 6.
3. **Next.** Run `scheduler.py next <epic-id> --jidoka-home ...`, in the
   background with the validation wait. Exit 1 means
   it refused and wrote nothing; stderr lists every reason. Show it and
   stop. When the epic's heartbeat is fresh and was claimed by another
   session, the script waits on its own until the heartbeat goes stale and
   then goes on; do not run it again yourself. A heartbeat that this
   session claimed is taken back at once, and so is one that a T3 waker
   beats: the script ends the waker. A refusal because the epic
   already has a manager means its heartbeat was renewed during that wait:
   show it and stop. Under T3 (the `T3CODE_CLI_PATH` variable is set),
   after exit 0 call the `t3_thread_configure` tool
   with no arguments and run `t3_wake.py record <epic-id> --thread <threadId>
   --jidoka-home ...`, so that T3 can wake this host after it releases it;
   write no event line for it, and go on when the tool or the script fails.
   Exit 0 prints JSON with `epic`,
   `branch` (the epic branch), `lap_limit`, `actions` and `laps`. On a
   stopped epic this call is the resume: it has ended each lap an earlier
   session left running as interrupted, stopped the workers they left, put
   git's word over the records where they disagree, and cleared a dead
   merge lock, then listed each of those tasks in `actions` with a new lap
   on its worktree. Start a build worker for each action, as in step 4. When `actions` is empty and no worker of yours is
   running, go to step 6.
4. **Start a build worker.** For each action, read the task with
   `bd show <task>`. Start one worker with the Agent tool, in the
   background (`run_in_background: true`), on the route of the build's
   tier. Its prompt's first line is exactly
   `jidoka lap worktree: <worktree>`, with the action's absolute
   `worktree`; the lap mod knows a lap worker by that line alone, runs it
   in that worktree, and decides its every tool call. Then give it:
   - the task as `bd show` printed it. For a build on the full track, also
     the research brief: `bd show` does not print comments, so run
     `bd comments <task>`, find the `research brief:` comment, and paste its
     text into the prompt. Never point the worker at `research-brief.md`,
     which is gone by then, and the worker may not run `bd comments`;
   - when the action's `findings` is not null, a Spec check sent the diff
     back. Give the worker each finding's `kind` (`missing` work the task
     asks for, or `extra` work it does not), `file`, `line`, `bead` and
     `note`. The worker fixes the diff in the worktree as it stands, with
     its commits, and ends as any build does;
   - when the action's `app_check` is not null, the app check saw the app
     fail a holdout. Give the worker each entry's `holdout` (its id),
     `verdict` and `saw`, what a user saw, and nothing more: no step, and no
     scenario, because you hold none. The worker fixes the app so that a user
     no longer sees it, and ends as any build does;
   - when the action's `answer` is not null, the task was parked on a
     question and the human has answered it. Give the worker the answer's
     `text` and `source`: a `comment` is the human's own words, and a
     `recommendation` is the option the earlier worker recommended, taken
     because no comment came. The worker builds on the worktree as it
     stands, with its commits, and takes the answer as the decision. When a
     comment asks something back instead of deciding, the worker answers it
     in the `question` and `found` of a new question report and ends with the question
     outcome, so the task parks again. When the answer says the task needs
     no change, the worker ends with the no change outcome, as below;
   - the paths of `<skill folder>/../tdd/SKILL.md` and
     `<skill folder>/../unslop/SKILL.md`, absolute, to read before
     writing code, `<skill folder>/../explain/SKILL.md`, absolute, to
     read before writing a question report, and the repo's house rules by
     path;
   - each app's `name`, `test` and `test_target`;
   - the action's `slot` and the repo settings' `slot_use`, from
     `repo_settings.py show`. The lap's slot is the worker's own, and a
     command may set a variable `slot_use` names with a plain assignment in
     front of it, such as `PORT=5102 <command>`. A command may delete a
     folder it is handed, so a variable that names a folder names a
     subfolder of the scratch folder that holds nothing else, never the
     scratch folder itself, where the stage's reports live;
   - when the action's `specs` is not empty, the task makes those acceptance
     specs pass. Give the worker the names and the action's `specs_command`,
     and tell it to run the specs red before it writes any code, with
     `<specs_command> red --checkout <worktree> --task <task>`,
     which names no app because the task records the app its specs belong to,
     and, for each spec that fails, `--expect "<spec>=<the failure it
     expects>"`. A failing spec with no `--expect` records nothing, so the
     worker reads the failures and runs the call again with them. A spec that
     already passes is recorded as passing, the gate comment counts it and the
     gate page lists it under "Acceptance specs that passed before the build". A task
     takes one red run, so the worker never runs it again after it has
     written code. The scheduler runs the specs green on the lap's head, and
     the merge gate refuses a lap with no red run or no green one. A task
     whose `specs` is empty needs no spec run;
   - these limits: build exactly what the task says. Work only in the
     worktree, and keep every file that is not part of the work in the
     scratch folder, the action's `scratch`. Do not commit; the scheduler
     commits what the build leaves in the worktree. Run no `bd` command
     that changes anything. Ask no questions, because no person reads
     them, and AskUserQuestion is denied. Start no workers. Run only the
     test files the diff reaches, with an app's `test` command followed by
     its `test_target` with a filter in the placeholder, and never an
     app's `test` command alone.
     An app with no test command has no tests to run. A bare command's tool
     result is its exit status: a non-zero exit comes back as an error with
     the code, so a step needs no `echo $?`. When the lap mod
     denies a call, find another way, or end with the question outcome
     and a permission question that names the call, as below;
   - its notes: the assumptions it made, and each change to a library's
     public API, written in plain sentences to `build-notes.json` in the
     scratch folder, a JSON object with `assumptions` and
     `public_api_changes`, each a list of strings, either left out when it
     has none. A choice the bead, the epic, the glossary or an ADR does not
     settle, that is cheap to reverse, is an assumption. The scheduler
     posts each entry on the task, and the acceptance gate lists them. A
     report that is not that object is a try. For a task of any type, the
     same object also holds `commit_subject`: one sentence that says what
     the change does, such as "The card reader keeps the last digit of a
     card number". The scheduler commits the task under it and not under
     the task's title, which may state the problem the task was filed for.
     A report without a `commit_subject` that is one whole line, a whole
     sentence with a verb and not a noun phrase, and not the task's title
     is a try;
   - this ending: the reply ends with one fenced `json` block, either
     `{"outcome": "done", "app": "<app>", "filter": "<filter>"}`, naming
     the app and the filter that run the build's targeted tests. The
     filter is only the text that fills the `test_target`'s placeholder:
     for `-k <name>` it is `test_validation`, never `-k test_validation`.
     It is one expression, not a list of filters: to run several tests,
     join them with the test command's own syntax for or, such as
     `A|B` for dotnet test, in the one placeholder. Filters joined by a
     comma or a space select no tests, and the scheduler counts that as
     a try. Or
     `{"outcome": "failed", "why": "<one line>"}`. Or
     `{"outcome": "no change"}`, when the task needs no change, after
     writing `no-change.json` in the scratch folder, a JSON object with
     `reason`, one sentence that becomes the task's close reason. The
     worker reverts any work it started, because the scheduler closes the
     task and clears the lap away, and a lap that still holds work, or a
     report with no reason, is a try. Or
     `{"outcome": "question"}`, after writing the question report to
     `question.json` in the scratch folder. The report is a JSON object
     with `question`, the question in one sentence, which the page shows
     as its heading and the comment shows first, and without which the
     scheduler refuses the report and counts a try; `found`, what the
     worker found; `options`, two or more, each
     `{"name": "<option>", "confidence": <percent>, "next": "<what happens
     if the human picks it>"}`, where `confidence` is the worker's
     confidence in whole percent that it is the right answer and `next` is
     required on every option, so the scheduler refuses a report with an
     option that lacks it and counts a try; and
     `recommended`, the name of the one option it recommends. The report
     may add `shown`, what the app shows the user today, and `why`, a list
     of short steps that explain why, in order. The scheduler writes the
     question's page from them, and the worker reads
     `<skill folder>/../explain/SKILL.md` for the page's parts and runs
     those words through unslop. A worker asks only when the bead, the
     epic, the glossary and the ADRs do not settle the choice, and its
     recommendation is below 90% or costly to reverse. Otherwise it makes
     the choice, records it in its notes as an assumption, and goes on. A
     question that only confirms the design parks a task for nothing.

     A permission question is the question about a denied call that has no
     other way round. Its report adds `call`, the denied call as the
     denial printed it, `pattern`, the command prefix that would allow
     it: one simple command whose words appear in `call`, and `cause`, why
     the lap mod denied it, by the words of the denial: `outside-worktree`
     when the call deletes outside the worktree, `unreadable-delete` when the
     delete's paths cannot be told, `placed-outside-worktree` when it makes a
     folder or moves a file outside the worktree, `inside-acceptance-folder`
     when a path is inside an acceptance folder, `holds-acceptance-folder`
     when a path holds one, `acceptance-folders-unread` when jidoka could not
     read which acceptance folders the lap may not write in, and `off-lists`
     when the call is off jidoka's lists. Its report needs no `question`,
     because the scheduler writes "May lap workers run <pattern>?" itself.
     Its `options` are exactly `epic` (the epic's factory rules), `repo`
     (the repo's list), `built-in` (the built-in list, for every repo on
     the machine) and `none` (no list changes), each with its confidence
     and no `next`, which the scheduler writes. For a cause that no list
     can lift, below, the options may be `none` alone. Its `shown` is dropped,
     because the scheduler writes the situation line and the diagram from
     the denial and the cause, and its `why` is a list of short steps that
     give the worker's reasons for its pick, which go on the recommended
     card. The scheduler keeps only `none` for every cause but `off-lists`
     and `unreadable-delete`, because the lap mod judges those paths before
     it reads a list, so no list can allow the call; it keeps your `why`
     on that card only when you recommend `none`. The human's answer
     names one list by opening a comment with its name, and the scheduler
     puts the pattern on it before the next lap, so the next lap's mod
     allows the call. Any other answer is
     `none`: the pattern goes on no list, and the worker reads the
     comment and carries on without the call. When the answer arrives for
     a call the worker asked about, the worker runs it.

     A worker that finds work outside its task never files a bead. It
     lists each finding in `discovered.json` in the scratch folder, a JSON
     list of objects with `title`, `description` and `placement`.
     `placement` is `epic` when acceptance would reject the epic without
     the work, and `outside` otherwise; work that is only nice to have is
     no finding. A finding placed `outside` also holds `demo`, the visible
     behavior that shows the work is done, `seams`, where that behavior is
     observed, and `place`, the file and line; the description holds no file
     path. The scheduler files the bead with the Demo and Seams, and the
     `place` in a `found at:` comment. A finding without `demo` or `seams`
     is still filed, labeled `needs-triage`. A worker that cannot finish its task without the work lists
     it with `placement` `blocks`, and ends with
     `{"outcome": "blocked"}` instead of `done`. When a task the epic already
     holds is that work, the finding adds `task`, that task's id, and the
     task waits on it with no new bead; an id the epic does not hold, or
     `task` on any other placement, is a try. A done build with a finding
     whose placement is `blocks` is a try.

   Write the event line for the started build, with the route's model or
   `the host's model`.

   When the tier's route has the harness `t3` and the driver `antigravity`,
   this holds for every stage of a lap: a build, a merge, a research brief, an
   app check and a Spec check. No Agent tool starts the worker, and no lap mod
   decides its calls. Build the stage's prompt as its paragraph says, without
   its first line `jidoka lap worktree: <worktree>`, which only the lap mod
   reads, and which no Antigravity stage carries: the thread already runs in
   the worktree. Then make the start that `factory.py` prints:
   1. Save the prompt with the Write tool to `<scratch>/<stage>-prompt.md`, the
      action's `scratch`, with `build`, `merge`, `research`, `app-check` or
      `spec-check` for the stage. That file is the one file the manager
      writes for a stage.
   2. Run `factory.py start --worktree <worktree> --prompt
      <scratch>/<stage>-prompt.md --tier <tier> --jidoka-home ...`, with the
      action's `worktree` and the tier whose route you took. It writes the
      lap's guard record, which holds the worker to the lists of its stage,
      launches the stage as a T3 thread titled `lap · ` and the task's title,
      in the lap's worktree, on the route's model and thought level, and prints
      `thread`, `deadline`, `wait` and `report`. A thread has no agent type,
      so for an app check and a Spec check the script puts the worker's
      instructions at the head of the first message, ahead of your prompt.
      Exit 1 is a refusal: show it, write the closing line and stop.
   3. Wait on what the script names. Run the printed `wait` call as a command
      of its own, then the `next` that each answer prints, until the answer's
      `state` is `ended` or `cut off`. Each call waits a bounded while, a
      fixed number of T3 steps, and returns when the stage ends. Your host
      moves a call that long to the background, so you wake when it finishes. With several workers
      wait on each in turn. The `deadline` is the
      stage's wall clock, the epic's `wall_clocks` rule or else the fixed
      limit. A `cut off` means the run was still going past it, and the script
      stopped it, or ended past it with no reply. A run that ended past the
      deadline with a reply says `ended`.
   4. Run the `report` call that the last answer names. It reads the
      thread's last reply, archives the thread and prints `thread`, `cut_off`
      and `reply`. When `cut_off` is true, report the task as `"cut off"`.
      Otherwise treat `reply` as the worker's reply in step 5, and give
      `--agent` the `thread` in place of an agent id.
   Never delete a thread: it would offer to delete the lap's worktree.

   An action whose `action` is `merge` starts a merge worker instead, on the
   route of the deep tier. Its prompt is built as above, with the same first
   line (left out on an Antigravity route), the task, the paths, the apps and
   the limits, except for these:
   - the action's `reason` and the epic branch, the top-level `branch`, in
     place of an answer: a task's answer reaches the build the lap goes
     back to once the merge worker reported `done`;
   - its job: newer work on the epic branch conflicts with the lap or broke
     its tests. In the worktree, it runs `git rebase <epic branch>`,
     resolves every conflict so that both laps' intent holds, runs
     `git add` on each resolved path and
     `git -c core.editor=true rebase --continue` until the rebase is
     finished, and fixes what the merge broke. It looks at the conflicts
     with `git status`, `git diff` and `git log`. These are the git
     commands the lap mod allows a merge worker, exactly as written here:
     no other option, and no `--exec`, `-i` or `--output`. It leaves the
     worktree on the lap branch, never in the middle of a rebase, and it
     commits nothing more: the scheduler folds its fixes into the lap's
     commit, or, for a lap that opened at the merge, sends the lap back to
     the build. When a rebase is already in progress, it runs
     `git rebase --abort` first;
   - no notes: the scheduler posts none of a merge worker's;
   - the same ending: `done` with the app and the filter that run the
     tests the merge touches, or `failed` with its `why`.

   On an Antigravity route, make the start that `factory.py` prints, as
   above, with the deep tier. The script writes the merge worker's guard
   record with its grants: the rebase onto the epic branch, `git add` and the
   looks.

   Write the event line for the started merge worker.

   An action whose `action` is `research` starts a research worker on the
   route of the light tier. On an Antigravity route, make the start that
   `factory.py` prints, as above, with the light tier. Its prompt is built as
   above, with the same first line (left out on an Antigravity route), the
   task, the paths of the glossary and the house rules, and the limits, except
   for these:
   - its job: write the research brief. It reads the repo and changes
     nothing in the worktree. It writes the brief, under 2,500 words, to
     `research-brief.md` in the scratch folder, with these sections: `Files
     to change`, `Seam`, `Pattern to copy`, `Tests to model on`, `Gotchas`,
     `Open questions`. The scheduler posts it on the task;
   - its ending: `{"outcome": "done"}` with no app and no filter, or
     `failed` with its `why`.

   Write the event line for the started research worker.

   An action whose `action` is `spec-check` starts a Spec check worker on the
   route of the standard tier, in the worktree. Its prompt is built as above,
   with the same first line (left out on an Antigravity route), the task, the
   paths of the repo's house rules, and the limits, except for these:
   - its job: read `<skill folder>/../spec-check/SKILL.md` and follow it
     with the arguments `<task> <epic branch>`, the top-level `branch`. The
     targeted tests have rebased the lap onto the epic branch, so the
     three-dot diff from it holds the task's work alone. It changes no file
     but its outcome block;
   - its ending: it writes the outcome block, the JSON object the skill
     ends its reply with, to `spec-check.json` in the scratch folder, and
     ends its reply with that same block. A `pass` needs no file.

   On an Antigravity route, make the start that `factory.py` prints, as
   above, with the standard tier. The script puts the Spec check skill at the
   head of the thread's first message, so the prompt keeps its job as it is.

   Write the event line for the started Spec check worker.

   An action whose `action` is `app-check` starts an app check worker on the
   route of the standard tier. On an Antigravity route, make the start that
   `factory.py` prints, as above: the script puts the app check agent's
   instructions at the head of the thread's first message and writes a guard
   record that holds the worker to the check list, so the prompt below is all
   you write. Otherwise start it with the Agent tool, in the background, with
   `subagent_type` `jidoka:app-check`. Its prompt's first line is
   `jidoka lap worktree: <worktree>`, the action's `worktree`, so that the lap
   mod decides its tool calls: it allows each app's `build`, `run` and `way_in`
   and the launcher on the holdouts script and on the app process script, and
   denies the rest. Its prompt
   holds the action's `epic` (the top-level `epic`), `task`, `worktree`, `slot` and
   `report`, each app's `name`, `build`, `run` and `way_in` from
   `repo_settings.py show`, the repo settings' `slot_use`, the absolute path
   of the holdouts script, `<plugin folder>/scripts/holdouts.py`, to run through
   the launcher as `holdouts.py read <epic> --task <task>`, and the absolute
   path of the app process script, `<plugin folder>/scripts/app_process.py`,
   which starts and stops an app through the launcher. It holds no
   holdout, you read none and never print one. The lap's slot is the worker's
   own: it picks the port or folder `slot_use` names from it, so that no other
   app check shares it. A folder it hands the app is a subfolder of the
   scratch folder that holds nothing else, because an app may delete a folder
   it is handed. Write the event line for the started app check worker.

   Every action of the pass, the `test-cleanup`, `tidy`, `review`, `fix` and
   `merge` ones, holds a `slot`, the one slot the epic's pass holds on the
   machine, and the same for each of them. Each of those workers' prompts
   holds it with the repo settings' `slot_use`, the pass slot, named as such.
   A pass worker is no lap's, but the lap mod allows it the same prefix: a
   command may set a variable `slot_use` names with a plain assignment in
   front of it, such as `PORT=5102 <command>`, so that a harness it runs does
   not take the ports of another lap. A variable that names a folder names a
   subfolder of the worker's scratch folder that holds nothing else, never the
   scratch folder itself, because a command may delete a folder it is handed.
   The side by side workers of one stage share the one slot, so a harness
   belongs to one of them at a time.

   An action whose `action` is `test-cleanup` has no task: every task has
   merged, and the epic branch holds tests the epic added or changed. Start one
   lap worker on the deep tier's route, with the first line
   `jidoka lap worktree: <worktree>`, the action's `worktree`. Its prompt holds
   the paths of the glossary and the house rules, each app's `name`, `test` and
   `test_target`, the pass slot and `slot_use`, and these limits: it works
   only in the worktree, commits nothing, runs no `bd` command that changes
   anything, starts no workers, and touches only the files in the action's
   `tests`. Its job: delete the tests that add neither confidence nor
   communication, such as duplicates of another test's behavior. Run only the
   test files its edits reach, and never an app's `test` command alone. A bare
   command's tool result is its exit status: a non-zero exit comes back as an
   error with the code, so a step needs no `echo $?`. It lists each deletion in the action's `report`, a
   JSON list of `{"test", "file", "covered_by"}`, where `covered_by` names the
   kept test or acceptance spec that covers the same behavior and is not itself
   deleted. When it deletes nothing it writes `[]`. Its ending is
   `{"outcome": "done"}` or `{"outcome": "failed", "why": "<one line>"}`. Write
   the event line `<epic-id> test-cleanup started: <tests> files on <head>`
   with the count of the action's `tests`.

   On an Antigravity host the deep tier's route has the harness `t3` and the
   driver `antigravity`, and no subagent starts the worker. Build the prompt
   as above, without its first line, and make the start that `factory.py`
   prints, as the lap stages do: save the prompt to
   `<scratch>/cleanup-prompt.md`, the action's `scratch`, then run
   `factory.py start --worktree <worktree> --prompt <scratch>/cleanup-prompt.md
   --tier deep --jidoka-home ...`, with the action's `worktree`. It writes the
   pass worktree's guard record, which holds the worker to the lap list of a
   pass worktree (the epic the folder names and the looks), and launches the
   thread titled `lap · ` with the epic's title and `test-cleanup`, in the
   pass worktree. Wait on it and run its `report`, as the Antigravity steps
   above say, which archives the thread. Treat the printed `reply` as the
   worker's reply, report the stage with `scheduler.py report-cleanup`, and
   give `--worker` the printed `thread` as its agent id, with `deep` for the
   tier. A start that the script refuses, and a thread that ends failed, are
   a failed route: run `route.py fallback` for it as the routes paragraph
   says. An Antigravity thread is the host's own route, so it answers
   `"rerun": false` and the stage reports failed.

   Actions whose `action` is `tidy` come together, one for each tidy batch,
   and have no task: every task has merged and the test cleanup is done. Each
   batch is a few of the epic's files, its own `files`, numbered by its
   `batch`. Each also holds `base`, the commit where the epic branch left
   main, so that a worker can see the epic's change to its `files`. Run
   `bench.py route local` once. When its harness is `t3` and its `driver` is
   `opencode`, run every batch as the T3 tidy paragraph below says. When its
   harness is `t3` and its `driver` is `antigravity`, which is the route of an
   Antigravity host, run every batch as a stage thread, as the paragraph
   after the tidy's workers says. Otherwise
   start one lap worker for each batch, side by side, all on that route; a
   route whose harness this session has no tool to start falls back to native
   with no extra step. Each prompt's first line is
   `jidoka lap worktree: <worktree>`, the action's `worktree`, which the
   batches share. Each prompt holds the paths of the glossary and the house
   rules, the pass slot and `slot_use`, and these limits: it works only in the
   worktree, commits nothing, runs no `bd` command that changes anything,
   starts no workers, and asks no question. It reads each file with the Read tool, never with `cat`, `head`
   or `wc` through Bash, and never with a compound command such as
   `cd <dir> && cat <file>`, which the lap mod denies. A bare command's tool
   result is its exit status: a non-zero exit comes back as an error with the
   code, so a step needs no `echo $?`. It leaves line wrapping
   alone: it never re-wraps a line or a paragraph, never splits or joins a
   sentence to fit a width, and changes a line only to delete a comment or to
   reword prose that the skills call for. Its job: read
   `<skill folder>/../no-comments/SKILL.md` and follow its Unattended
   section, then read `<skill folder>/../unslop/SKILL.md` and follow its
   Unattended section, over its action's `files`, and no other file, reading
   every one of them. It runs `git diff <base> <head> -- <file>` with the
   action's `base` and `head` to see what the epic changed. A file over
   40,000 bytes is too big for one Read, so for such a file it reads only
   the lines around the epic's hunks, with the Read tool's `offset` and
   `limit`. It keeps every comment that says why the code has its shape, such
   as why a block catches nothing, why an order matters or why a join leaves
   rows out on purpose, when the code beside it shows that reason; the review
   flags a deleted one as lost intent. It files no bead: it lists the work it finds outside
   those files in `discovered.json` in its action's `scratch` folder, a JSON
   list of objects with `title`, `description` and `placement`, where
   `placement` is `epic` when acceptance would reject the epic without the
   work and `outside` otherwise. An `outside` finding also holds `demo`,
   `seams` and `place`, as the build's findings do. The tidy has no task to block, so the
   scheduler refuses `blocks`. Its ending is `{"outcome": "done"}` or
   `{"outcome": "failed", "why": "<one line>"}`. Write the event line
   `<epic-id> tidy started: batch <batch>, <files> files on <head>` for each,
   with the count of the action's `files`.

   When the local tier's route is a T3 Antigravity thread, no subagent
   starts a batch. For each batch, side by side, build the prompt as above,
   without its first line, save it to
   `<scratch>/tidy-prompt.md`, the batch action's own `scratch`, and make the
   start that `factory.py` prints: `factory.py start --worktree <worktree>
   --scratch <scratch> --prompt <scratch>/tidy-prompt.md --tier local
   --jidoka-home ...`. The batches share the worktree and its guard record
   and each keeps its state in its own scratch folder, so the calls the script
   prints name that folder. Each thread is titled `lap · ` with the epic's
   title and `tidy`, and runs in the pass worktree on the local tier's
   route. Wait on each as the Antigravity steps above say and run its
   `report`, which archives the thread; the guard record goes with the last
   batch's report. Treat each printed `reply` as its worker's reply, and
   name each batch in the tidy's report as `--worker <thread> local`, with the
   printed `thread`, and the ending after it only as the tidy's report
   paragraph says. A start that the script refuses, and a thread
   that ends failed, are a failed route: run `route.py fallback` for the batch
   as the routes paragraph says, with the same mark; an Antigravity thread is
   the host's own route, so it answers `"rerun": false` and the batch reports
   failed.

   When the local tier's route is t3 OpenCode, each batch is a T3 child task
   in T3's auto-accept-edits mode, which lets its edits through with
   OpenCode's edit tool and holds any shell command for approval. No one gives
   that approval, and T3 ends a wait on the child when the child asks for one,
   so a batch that tries a shell command fails and falls back at once, and this session
   has to have the `delegate_task` tool for it; without it, the batches fall
   back as the routes paragraph above says. Otherwise, for each batch, side
   by side:

   1. Save the batch action, the JSON object the scheduler printed, with the
      Write tool to `<scratch>/action.json`. Run `t3_tidy.py start --action
      <scratch>/action.json --doc <path> ... --jidoka-home ...`, with one
      `--doc` for the glossary and for each file of the house rules. It
      records the route and the start, and prints `delegate_task`, whose task
      holds the batch's diff and its files by absolute path, `reply`,
      `wall_seconds` and `deadline`. Exit 1 is the route failing: run `route.py
      fallback`.
   2. Call `delegate_task` with the printed `delegate_task` object as its
      arguments, changed in no part. It is a wait: the call returns when the
      child ends, when the printed `timeoutMs` passes, or as soon as the child
      asks for an approval or puts a question. Keep the `taskId` and the
      `childThreadId` of the result, which `task_status` carries too. When it
      returns before the printed `deadline`, which is in epoch seconds, with
      the child not ended, the child asked: call `task_cancel` with the
      `taskId`, save no reply, and run step 4 with `--asked-for-approval`.
      Otherwise read `task_status` until the `workState` is
      `result_available` or the time passes the `deadline`. Past the
      deadline, read `task_status` once more. When the `workState` is
      `result_available`, the child ended with a reply, so go on to step 3
      and use it. When the child is still working, or ended with no reply,
      call `task_cancel` with the `taskId` when it still works, and go on to
      step 4 with no reply.
   3. Save the child's last reply, verbatim, with the Write tool to the
      printed `reply` path, however late the child ended. That file and the
      action file are the only files the manager writes. When the child
      failed, asked for an approval, was cancelled or left no reply, save
      nothing there.
   4. Run `t3_tidy.py finish --scratch <scratch> --thread <childThreadId>
      --jidoka-home ...`, with `--asked-for-approval` when step 2 cancelled the
      child for asking. Leave out `--thread` only when T3 gave no
      `childThreadId`; the row then has no tokens. The script
      records the batch's ledger row with harness t3, the route's model and
      effort, the wall time and the outcome, with the tokens of the child's
      thread, read from T3's state db; a run past the
      deadline with no complete reply is `cut off`, any other failure, a child
      that asked for an approval included, `failed`. It exits 0 when
      the child ended `{"outcome": "done"}`, even past the deadline. Any other exit is the route
      failing, a run past the deadline with no complete reply and a main
      checkout that changed while the child ran included. The script has put the batch's files
      back as they were: run `route.py fallback` for it as the routes paragraph
      says, and start the batch again once on the printed route. Under Claude
      Code that is an agent. On an Antigravity host the printed route is a T3
      Antigravity thread, so build the batch's prompt as for a batch of the
      Antigravity route above, without its first line, save it to
      `<scratch>/tidy-prompt.md`, and run `factory.py start --worktree
      <worktree> --scratch <scratch> --prompt <scratch>/tidy-prompt.md --tier
      local --native --jidoka-home ...`. Wait on it and run its `report` as the
      Antigravity steps above say, treat the printed `reply` as the batch's
      reply, and name the batch in the tidy's report as `--worker <thread>
      local native` with the printed `thread`.

   An epic on the local-model trial (its rule `local_trial`) tidies twice in
   its first pass, one tidy after the other, never together. The first tidy's
   batch actions hold `route` `local`: run them as above, on the local tier's
   route. The local tidy is evidence only; the scheduler keeps it on a ref of
   its own and changes nothing on the epic branch. Its report prints the
   second tidy, whose batch actions hold `route` `native` and `native_route`:
   start one lap worker for each batch on `native_route`, the local tier's
   native route, even when the local tier's route is t3 OpenCode, and call
   the T3 tidy script for none of them. On an Antigravity host, `native_route`
   is a T3 Antigravity thread, so start each of those batches with
   `factory.py start ... --tier local --native`, as the batches of the
   Antigravity route above are started. Name each of those workers in the
   report as `--worker <agent id> local native`, so that the ledger prices it
   as the native model. Write the event lines of each tidy as above. The
   second tidy's report prints the review.

   The tidy's report names no `--worker` for a batch that ran as a T3 child,
   because the script wrote its row. The edits a child leaves are in the
   shared worktree, and the tidy's report commits them as it does the edits
   of any worker. Write the batch's event line with `t3` for the model, and
   a second line when the batch reruns, with the printed route's model.

   Actions whose `action` is `review` come together, one for each lane that
   runs, and have no task: the tidy is done. The `comments`, `standards` and
   `spec` lanes run on every review, and the `design` lane only on the epic's
   first review. Start one lap worker for each, side by side. The `comments` and
   `standards` lanes run on the standard tier's route, the `design` lane on the
   deep tier's route, and the `spec` lane on the second tier's route, from
   `bench.py route second`. Each worker has the first line
   `jidoka lap worktree: <worktree>`, the action's
   `worktree`, which the lanes share. Each prompt holds the paths of the
   glossary and the house rules, the epic as `bd show` printed it with its
   tasks' titles, the pass slot and `slot_use`, and these limits: it works only
   in the worktree, changes no file but its `report`, commits nothing, runs no
   `bd` command that changes anything, starts no workers, and asks no
   question. A bare command's tool result is its exit status: a non-zero exit
   comes back as an error with the code, so a step needs no `echo $?`. Its job:
   read
   `<skill folder>/../code-review/SKILL.md` and run its unattended mode for
   the action's `lane` alone, over `git diff <base> <head> -- <files>` with the
   action's `base`, `head` and `files`. It writes its findings to the action's
   `report`, a JSON list of `{"file", "line", "title", "note", "size",
   "confidence"}`, with `"deleted"`, the exact text, on a finding about a
   comment the diff deleted, and `[]` when it finds nothing. In the `comments`,
   `standards` and `spec` lanes a finding sized `large` also holds `"demo"` and
   `"seams"`, the lane's own Demo and Seams lines with no file path, which the
   filed task uses; a `design` finding holds neither. The `design` lane's prompt
   also holds the action's `files`, which it reads whole, and its `hints`,
   which it weighs and never copies into its report. Its ending is
   `{"outcome": "done"}` or `{"outcome": "failed", "why": "<one line>"}`.
   Write the event line `<epic-id> review started: <lane> lane, <files> files
   on <base>..<head>` for each.

   After a restart the script prints only the lanes that still need a worker,
   because the others left their report in the worktree. An action whose
   `action` is `report-review`, with no `lane`, means every lane has its
   report: start no worker, write no event line, and report the review at
   once as below.

   When the second tier's route has the harness `codex`, the `spec` lane is
   no agent. Run `codex_lane.py <epic-id> --worktree <worktree> --report
   <report> --base <base> --head <head> --file <file> ... --doc <path> ...
   --jidoka-home ...` in the background (`run_in_background: true`), with the
   action's own `epic`, `worktree`, `report`, `base` and `head`, one `--file`
   for each of its `files`, and one `--doc` for the glossary and for each
   file of the house rules. The script starts `codex exec` in a read-only
   sandbox in that worktree, stops it at the stage's wall clock (the epic's
   `wall_clocks` limit for `review`, which the script reads itself, else the
   fixed one), writes the
   lane's report from codex's last message, and records the lane's ledger row
   with harness codex and codex's tokens. It exits 0 when the report is
   written. Any other exit, a usage limit included, is the route failing:
   run `route.py fallback` for it as above, and start the `spec` lane as an
   agent on the printed route, with the prompt the other lanes get. On an
   Antigravity host the printed route is a T3 Antigravity thread, and the
   rerun is a thread, as the Antigravity paragraphs below say. Write the
   lane's event line with `codex` for the model, and a second line when the
   lane reruns, with the printed route's model.

   On an Antigravity host the `comments` and `standards` lanes' route, the
   standard tier's, and the `design` lane's, the deep tier's, have the harness
   `t3` and the driver `antigravity`, and no subagent starts a lane. Build
   each lane's prompt as above, without its first line, and make the start
   that `factory.py` prints, as the test cleanup does. The lanes share the
   worktree and its scratch folder, which holds their reports, so each lane
   keeps its state in a folder of its own inside it, `<scratch>/lane-<lane>`:
   save the prompt to `<scratch>/lane-<lane>/prompt.md`
   and run `factory.py start --worktree <worktree> --scratch
   <scratch>/lane-<lane> --prompt <scratch>/lane-<lane>/prompt.md --tier
   <standard or deep> --jidoka-home ...`, with the action's `worktree` and
   `scratch`; the script refuses a lane that names no scratch folder of its own. Each
   thread is titled `lap · ` with the epic's title and `review`, and runs in
   the review worktree under one guard record, which holds the worker to the
   lap list of a pass worktree and goes with the last lane's report. Wait on
   each lane and run its `report` with the same `--scratch`, as the
   Antigravity steps above say, which archives the thread. The lane writes its
   report file as on Claude Code, so `scheduler.py report-review` reads it as
   it does there, and the printed `reply` is the lane's reply. Name each lane
   in the review's report as `--worker <thread> <tier>` with the printed
   `thread`. A start that the script refuses, and a thread that ends failed,
   are a failed route: run `route.py fallback` for it as the routes paragraph
   says, which answers `"rerun": false`, since an Antigravity thread is the
   host's own route. The `spec` lane is no thread, on any host: it runs on the
   second tier's route, which `bench.py route second` prints and whose
   harness decides the script. The codex lane script runs a `codex` route
   and the T3 lane script a `t3` route, as the two paragraphs below say,
   beside the lanes that are threads.

   A `spec` lane whose route failed reruns, on an Antigravity host, as a
   thread on the printed route, the deep tier's. Build the lane's prompt as
   the other lanes get it, save it to `<scratch>/lane-spec/prompt.md` and run
   `factory.py start --worktree <worktree> --scratch <scratch>/lane-spec
   --prompt <scratch>/lane-spec/prompt.md --tier second --native
   --jidoka-home ...`, then wait on it and run its `report` as for the other
   lanes. The thread writes the report file the failed lane would have
   written. Name the lane in the review's report as `--worker <thread>
   second native`, so that its row is priced as the thread's model and not
   as codex. A start that the script refuses, and a thread that ends failed,
   leave the lane failed, as `"rerun": false` does.

   When the second tier's route is a T3 Antigravity thread, its `driver` being
   `antigravity`, as setup records it when codex is not on the machine, it is
   the host's own route and the `spec` lane is no child task. Build the lane's
   prompt as the other lanes get it, save it to `<scratch>/lane-spec/prompt.md`
   and run `factory.py start --worktree <worktree> --scratch
   <scratch>/lane-spec --prompt <scratch>/lane-spec/prompt.md --tier second
   --jidoka-home ...`, with no `--native`, since the route already is native.
   Wait on it and run its `report` as for the other lanes, and name the lane in
   the review's report as `--worker <thread> second` with the printed
   `thread`. Call neither `delegate_task` nor `t3_lane.py` for it. A start that
   the script refuses, and a thread that ends failed, leave the lane failed,
   because `route.py fallback` answers `"rerun": false` for a route that is
   native already.

   When the second tier's route has the harness `t3` and any other driver, the
   `spec` lane is a T3 child task, and this session has to have the
   `delegate_task` tool for it; without it, the lane falls back as the routes
   paragraph above says. Otherwise:

   1. Run `t3_lane.py start <epic-id> --worktree <worktree> --report <report>
      --base <base> --head <head> --file <file> ... --doc <path> ...
      --jidoka-home ...` with the same fields as the codex lane. It records
      the route and the start and prints `delegate_task`, `reply`,
      `wall_seconds` (the epic's `wall_clocks` limit for `review`, else the
      fixed one) and `deadline`. Exit 1 is the route failing: run `route.py
      fallback`.
   2. Call `delegate_task` with the printed `delegate_task` object as its
      arguments, changed in no part. The child reads the review worktree by
      the absolute paths in its prompt and writes nothing; the worktree is
      never its working folder. Keep the `taskId` and the `childThreadId` of
      the result, which `task_status` carries too, and read `task_status`
      until the `workState` is `result_available` or the time passes the
      printed `deadline`, which is in epoch seconds. Past the deadline, read
      `task_status` once more. When the `workState` is `result_available`, the
      child ended with a reply, so go on to step 3 and use it. When the child
      is still working, or ended with no reply, call `task_cancel` with the
      `taskId` when it still works, and go on to step 4 with no reply.
   3. Save the child's last reply, verbatim, with the Write tool to the
      printed `reply` path, however late the child ended. That file is the one
      file the manager writes. When the child failed, was cancelled or left
      no reply, save nothing there.
   4. Run `t3_lane.py finish --report <report> --thread <childThreadId>
      --jidoka-home ...`; leave out `--thread` only when T3 gave no
      `childThreadId`, and the row then has no tokens. The script
      reads the epic, the route and the reply path from what `start`
      recorded, writes the lane's report from the reply and records the
      lane's ledger row with harness t3, the route's model and effort, the
      wall time and the outcome, with the tokens of the child's thread, read
      from T3's state db. It exits 0 when the report
      is written, and a reply that holds a usable list of findings is
      written even when the child ended past the deadline. Any other exit is
      the route failing, a run past the deadline with no complete reply and a
      main checkout that changed while the child ran included: run `route.py
      fallback` for it as above, and start the `spec`
      lane as an agent on the printed route, or as a thread on an Antigravity
      host, as the paragraph above says.

   Write the lane's event line with `t3` for the model, and a second line
   when the lane reruns, with the printed route's model.

   An action whose `action` is `fix` has no task: the review left findings to
   fix. Start one lap worker on the standard tier's route, with the first
   line `jidoka lap worktree: <worktree>`, the action's `worktree`. Its prompt
   holds the paths of the glossary and the house rules, each app's `name`,
   `test` and `test_target`, the pass slot and `slot_use`, every finding of the
   action's `findings` with its `lane`, `file`, `line`, `title`, `note`,
   `size` and, when it has one, `deleted`, and these limits: it works only in the worktree, edits only the
   action's `files`, commits nothing, runs no `bd` command that changes
   anything, starts no workers, and asks no question. The prompt also says
   that the scheduler undoes a change to any file outside `files`, and files
   it outside the epic as discovered work with the finding it served. A bare command's tool result is its exit status: a
   non-zero exit comes back as an error with the code, so a step needs no
   `echo $?`. Its job: fix each finding, and leave alone one that turns
   out wrong. A finding with `deleted` is about a comment the tidy removed:
   it puts that text back at `line`, in the file's comment style and indented
   to the code it explains, when the text says why the code has its shape,
   and it leaves the comment out when the text only narrates the code or the
   code it explained is gone. A doubt about such a finding is no reason to
   leave the comment out. Run only the test files its edits reach, and never an app's
   `test` command alone. Its ending is `{"outcome": "done"}` or
   `{"outcome": "failed", "why": "<one line>"}`. Write the event line
   `<epic-id> fix started: <findings> findings on <head>`.

   On an Antigravity host the standard tier's route is a T3 Antigravity thread
   and no subagent starts the worker. Build the prompt as above, without its
   first line, save it to `<scratch>/fix-prompt.md`, the
   action's `scratch`, and run `factory.py start --worktree <worktree>
   --prompt <scratch>/fix-prompt.md --tier standard --jidoka-home ...`. It
   writes the fix worktree's guard record before the thread starts, so the
   worker writes under the profile guard, and launches the thread titled `lap
   · ` with the epic's title and `fix`. Wait on it and run its `report`, which
   archives the thread, treat the printed `reply` as the worker's reply, and
   report the fix with `scheduler.py report-fix`, giving `--worker` the
   printed `thread` with `standard`. A start that the script refuses, and a
   thread that ends failed, are a failed route, as for the lanes.

   An action whose `action` is `merge` and that has no `task` is the
   validation's merge worker: validation merged main into the epic branch and
   the merge conflicts, as it does once another epic landed on the same
   lines. Start one worker on the deep tier's route, with the first line
   `jidoka lap worktree: <worktree>`, the action's `worktree`, the validation
   worktree. Its prompt holds the action's `reason`, `files`, `branch` and
   `base`, the paths of the glossary and the house rules, the pass slot and
   `slot_use`, and these limits: it works only in the worktree, runs no `bd`
   command that changes anything, starts no workers, and asks no question. A
   bare command's tool result is its exit status: a non-zero exit comes back
   as an error with the code, so a step needs no `echo $?`. Its job: run
   `git merge main`, resolve every conflict so that the epic's intent and main's both hold,
   run `git add` on each resolved path, and run
   `git -c core.editor=true merge --continue` to commit the merge. It looks
   at the conflicts with `git status`, `git diff` and `git log`. These are
   the git commands the lap mod allows it, exactly as written here: no other
   option, and no `--output`. It runs no tests, because validation runs the
   full suite on the merge. It leaves no merge in progress. When a merge is
   already in progress, it continues that merge, or runs `git merge --abort`
   first. Its ending is `{"outcome": "done"}` or
   `{"outcome": "failed", "why": "<one line>"}`. Write the event line
   `<epic-id> merge started: <files> conflicting files on <head>`, with the
   count of the action's `files`.

   On an Antigravity host the deep tier's route is a T3 Antigravity thread
   and no subagent starts the worker. Build the prompt as above, without
   its first line, save it to
   `<scratch>/merge-prompt.md`, the action's `scratch`, and run
   `factory.py start --worktree <worktree> --prompt <scratch>/merge-prompt.md
   --tier deep --jidoka-home ...`. It writes the validation worktree's guard
   record, which holds the worker to the grants of merging main, and launches
   the thread titled `lap · ` with the epic's title and `validation-merge`.
   Wait on it and run its `report`, as the Antigravity steps above say, treat
   the printed `reply` as the worker's reply, and report the merge with
   `scheduler.py report-merge`, giving `--worker` the printed `thread` with
   `deep`. A start that the script refuses is a failed worker, reported
   `--ended failed`.

   An action whose `action` is `holdouts` has no task: the epic's full suite
   is green and its holdouts have not run. Start one worker with the Agent
   tool, in the background, with `subagent_type` `jidoka:validation`, on the
   standard tier's route. Its prompt's first line is
   `jidoka lap worktree: <worktree>`, the action's `worktree`, so that the lap
   mod decides its tool calls: it allows each app's `build`, `run` and `way_in`
   and the launcher on the holdouts script and on the app process script, and
   denies the rest. Its prompt
   holds the action's `epic`, `worktree`
   and `report`, each app's `name`, `build`, `run` and `way_in` from
   `repo_settings.py show`, the absolute path of the holdouts script,
   `<plugin folder>/scripts/holdouts.py`, to run through the launcher, and the
   absolute path of the app process script,
   `<plugin folder>/scripts/app_process.py`, which starts and stops an app
   through the launcher. It
   holds no task, and you read no holdout and never print one. Write the
   event line `<epic-id> holdouts started: <holdouts> holdouts on <head>`.

   On an Antigravity host the standard tier's route is a T3 Antigravity
   thread and no subagent starts the worker. Build the prompt as above,
   without its first line, save it to
   `<scratch>/holdouts-prompt.md`, the action's `scratch`, and run
   `factory.py start --worktree <worktree> --prompt
   <scratch>/holdouts-prompt.md --tier standard --jidoka-home ...`. It puts
   the validation agent's instructions at the head of the thread's first
   message, writes a guard record that holds the worker to the check list, and
   launches the thread titled `lap · ` with the epic's title and `holdouts`.
   Wait on it and run its `report`, as the Antigravity steps above say, treat
   the printed `reply` as the worker's reply, and report the run with
   `scheduler.py report-holdouts`, giving `--worker` the printed `thread` with
   `standard`. A start that the script refuses is a failed worker, reported
   `--ended failed`.
5. **Report.** Wait for the workers' notifications, and do nothing in
   between. Run every `scheduler.py report` and `report-*` call below in the
   background with the validation wait from step 2, as step 3 does. Report
   each worker as it ends, one report at a time, with
   `scheduler.py report <epic-id> <task> <outcome> --jidoka-home ...`. Every
   task report also ends with `--agent <agent id> --tier <tier>`: the agent
   id the Agent tool printed when it started the worker, and the tier whose
   route you started it on. The ledger prices the run from the tokens the
   lap mod summed under that id:
   - a build or merge worker's reply ends with a done block that names an
     app and a filter: `done --app <app> --filter "<filter>"`;
   - a research worker's reply ends with a done block with no app and no
     filter: `done`;
   - an app check worker's reply ends with a done block with no app and no
     filter: `done`. The scheduler reads its report and decides, so a red
     holdout is no outcome you name;
   - a Spec check worker's reply ends with its outcome block, whose
     `outcome` is `pass`, `send back` or `cannot judge`: report that
     outcome, `pass`, `"send back"` or `"cannot judge"`. Never `done`;
   - its reply ends with a question block: `question`;
   - its reply ends with a blocked block: `blocked`;
   - a build worker's reply ends with a no change block: `"no change"`. The
     scheduler reads the reason from the worker's `no-change.json`;
   - its reply ends with a failed block: `failed --why "<why>"`, with the
     block's `why` in double quotes, so that the try and the park name the
     worker's reason. Take any `$`, backtick, `"` or `\` out of the why
     first, so that the call stays one command of its own;
   - its reply holds no block you can read: `failed`, with no `--why`;
   - it stopped before it replied on a usage limit, an outage, a billing
     error or an auth failure: `"cut off" --cause <cause>`, with the cause
     `usage-limit`, `outage`, `billing` or `auth`. That pauses the epic:
     the scheduler ends the lap interrupted, counts no cutoff, and opens
     nothing until its back-off is over, 5, 15 and 30 minutes and then an
     hour, and it notifies the human of a billing error, an auth failure
     and an outage past an hour;
   - it stopped before it replied on any other error or an interruption:
     `"cut off"`.

   Each report below of a worker of the pass also ends with
   `--worker <agent id> <tier>`: the id that starting the worker printed, which
   is its agent id under the lap mod and its `thread` on an Antigravity host,
   and the tier whose route you started it on. A third value, `done`, `failed` or
   `cut-off`, is the worker's ending. Leave it out when the report settles
   the stage, and give it when the report is `--ended failed` or `--ended
   cut-off`, as the tidy and the review say below. The report of the tidy
   ends with one `--worker <agent id> local` for each batch, and the report
   of the review with one `--worker` for each lane. The ledger prices
   each run from the tokens the lap mod summed under its agent id, and
   writes it with no task. A `spec` lane that ran in codex or as a T3 child
   task has no agent id, and its script wrote its row, so the review's report
   names no `--worker` for it; a tidy batch that ran as a T3 child task is
   the same, and the tidy's report names no `--worker` for it. A worker that reran on the native route after `route.py fallback` is
   named with the tier it failed on and the word `native` after it, as
   `--worker <agent id> second native`, so that its row is priced as the
   native route's model, not as codex. A task report names it with
   `--route native` beside `--tier`.

   A test cleanup worker's reply that ends with `{"outcome": "done"}` is
   reported with `scheduler.py report-cleanup <epic-id> --jidoka-home ...`, which
   prints the same JSON as `next`, with the validation that follows. Write
   `<epic-id> test-cleanup ended: done`. Exit 1 means the report was refused;
   show stderr and stop, and the next `scheduler.py next` starts the worker again.
   A worker that fails or is cut off is reported with
   `scheduler.py report-cleanup <epic-id> --ended failed --worker <agent id> <tier>`
   (`--ended cut-off` when it was cut off), which prices the run and settles
   nothing. Write `<epic-id> test-cleanup ended: failed` and stop.

   Wait for every tidy batch worker you started. When each ended with
   `{"outcome": "done"}`, report them once, together, with
   `scheduler.py report-tidy <epic-id> --jidoka-home ...`, which prints the
   same JSON as `next`, with the review that follows. Write
   `<epic-id> tidy ended: done`. Exit 1 means the report was refused; show
   stderr and stop, and the next `scheduler.py next` starts the batches again.
   When any batch worker fails or is cut off, report every batch worker you
   started with `scheduler.py report-tidy <epic-id> --ended failed`
   (`--ended cut-off` when a batch worker was cut off) and one
   `--worker <agent id> local <ending>` for each, where `<ending>` is
   `done`, `failed` or `cut-off`, as that worker ended. The call prices each
   run with its own ending and settles nothing. Write
   `<epic-id> tidy ended: failed` and stop.

   Wait for every review lane worker you started. When each ended with
   `{"outcome": "done"}`, report them once, together, with
   `scheduler.py report-review <epic-id> --jidoka-home ...`, which prints the
   same JSON as `next`: a `fix` action, or the validation that follows. The
   review files its large findings as open tasks outside the epic, which no
   lap of the epic takes. Write `<epic-id> review ended: done`.
   Exit 1 means the report was refused; show stderr and stop, and the next
   `scheduler.py next` starts the lanes again. When any lane fails or is cut off,
   report every lane you started with
   `scheduler.py report-review <epic-id> --ended failed` (`--ended cut-off` when
   a lane was cut off) and one `--worker <agent id> <tier> <ending>` for each,
   where `<ending>` is `done`, `failed` or `cut-off`, as that lane ended. The
   call prices each run with its own ending and settles nothing. Write
   `<epic-id> review ended: failed` and stop.

   A fix worker's reply that ends with `{"outcome": "done"}` is reported with
   `scheduler.py report-fix <epic-id> --jidoka-home ...`, which prints the same
   JSON as `next`, with the validation that follows. Write
   `<epic-id> fix ended: done`. Exit 1 means the report was refused; show
   stderr and stop, and the next `scheduler.py next` starts the worker again.
   A worker that fails or is cut off is reported with
   `scheduler.py report-fix <epic-id> --ended failed --worker <agent id> <tier>`
   (`--ended cut-off` when it was cut off), which prices the run and settles
   nothing. Write `<epic-id> fix ended: failed` and stop.

   An epic that holds open tasks after its third pass parks with a question
   instead of a fourth pass, and the call that parks it opens no lap and
   sends the epic-parked notification. Go to step 6 as for any parked epic.

   A validation worker's reply that ends with `{"outcome": "done"}` is
   reported with `scheduler.py report-holdouts <epic-id> --jidoka-home ...`,
   which prints the same JSON as `next`: every holdout green puts the epic at
   the acceptance gate, and a red one files tasks whose laps are in
   `actions`. Write `<epic-id> holdouts ended: <validation.result>`. Exit 1
   means the report was refused; show stderr and stop, and the next
   `scheduler.py next` starts the worker again. A validation worker that fails
   or is cut off is reported with `scheduler.py report-holdouts <epic-id>
   --ended failed --why "<why>"` (the why cleaned as above; none when it
   gave none) or `--ended cut-off`, which counts the run and prices it, so it
   also ends with `--worker <agent id> <tier>`: the third parks
   the epic with the why and notifies. Write `<epic-id> holdouts ended:
   failed` and go on with the JSON it prints.

   A validation merge worker's reply that ends with `{"outcome": "done"}` is
   reported with `scheduler.py report-merge <epic-id> --jidoka-home ...`, which
   prints the same JSON as `next`: a merge that is finished lets validation
   run on it in the same call, and its `validation` says how it ended. Write
   `<epic-id> merge ended: done`. A worker that fails is reported with
   `scheduler.py report-merge <epic-id> --ended failed --why "<why>"` (the why
   cleaned as above; none when it gave none), and one that was cut off with
   `--ended cut-off`; both also end with `--worker <agent id> <tier>`. A
   failed worker, and a done whose worktree holds no finished merge, is a
   try, and the second try parks the epic with a question and the human
   label and sends the epic-parked notification. A cutoff is no try. Write
   `<epic-id> merge ended: failed` and go on with the JSON it prints. Exit 1
   means the report was refused; show stderr and stop.

   A lap's merge worker's reply is reported the same way. Write the worker's
   event line first. A report on done commits the build's work and runs the
   targeted tests and the merge gate, so it can take minutes. Exit 1 means it refused; show stderr and stop. Exit 0
   prints the same JSON as `next`. When the reported task is in neither
   `actions` nor `laps`, run `bd show <task>`: a closed task merged, and
   an open one with the `human` label parked, and its last comment that
   starts with `Parked:` or `Question:` says why. An open one with no
   `human` label ended blocked, and its last comment, which starts with
   `Blocked:`, names the task it waits on. Write that event line, as
   `<task> blocked: <why>` for a blocked task. Then start a
   build worker for each action, as in step 4; an action for the task you
   reported means its lap went back to the build or to the merge worker. When `brake` is not
   null, three laps in a row parked at one stage with no merge between and
   the scheduler opens no new lap. Show its stderr line. The manager then
   files one task in the epic with `bd create --parent <epic-id>`, titled
   for the stage that keeps failing, and gives it an area with
   `bd update <task> --set-metadata lap.area=<area>`; it is the one
   `bd` write the manager makes. The next scheduler call lifts the brake.
   When `paused` is not null, the epic is paused: write the paused event
   line with the cause and `wait_seconds` in minutes. Nothing starts until
   the pause is over.
   When `actions` is empty and no worker of yours is running, go to step 6.
6. **Wait or end.** When `watch` is true, something is still open and
   nothing can run now: the epic is paused, parked, or holds only parked
   or blocked tasks, or its ready tasks wait on a slot or an area that
   another running epic holds. Write `<epic-id>: waiting`. On an Antigravity
   host, start no watcher: write the closing line and end your turn. The
   beater wakes you with the carry-on prompt when a task is unparked, a task
   is added, the pause is over or another epic frees room; a watcher too
   would send you a second prompt for the same event. On any other host,
   start the watcher in the background (`run_in_background: true`) with
   `watch.py <epic-id> --jidoka-home ...`, write the closing line, which
   reads the watcher's record, and wait. The watcher exits when a task is
   unparked, a task is added, a task merges, the pause is over, or another
   epic frees a slot or an area for a ready task (`room-freed`), and prints
   which. Write nothing more while it waits. Under T3, let the host be
   released: the T3 waker wakes the thread when a task is unparked, a task
   is added, the pause is over or another epic frees room. On any event run
   `scheduler.py carry-on <epic-id> --jidoka-home ...`, which opens what fits,
   with no restart, and go on from step 4. A prompt that starts with
   `jidoka: the last turn ended on an API error` wakes you the same way: run
   what it says. When `watch` is false, write `<epic-id>: nothing left to
   run` and stop.

## When the human tells the host to stop

When the human tells you to stop at once, stop every worker of yours that
still runs, then run `scheduler.py stop <epic-id> --jidoka-home ...` and no
other scheduler call: it ends each running lap interrupted, which counts no
cutoff, no try and no cap, and sends the one notification that the
factory stopped with work left. Write `<epic-id>: stopped`, then the closing
line, which gives `/jidoka:factory`, and stop. The
next session opens with a line naming the stopped epic and the command that
resumes it, `/jidoka:factory <epic-id>`, and that run of `scheduler.py next`
gives each interrupted task a new lap on the work it left.
