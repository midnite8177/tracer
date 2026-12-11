# jidoka

The tool that replaces tracer. The human plans work with it and hands
that work to its factory. The factory runs the work unattended and brings
the result back for the human to accept.

## Language

### Modes of work

**Planning**:
The mode in which the human and an agent turn an idea into epics and
tasks, settling the words and decisions they rest on. It runs from a
wayfinder map down to one stray bug filed into an epic, and ships no
product code.
_Avoid_: Design, grooming, refinement, intake

**Factory**:
The part of jidoka that works an epic unattended, from its handoff until
the epic reaches the acceptance gate.
_Avoid_: Pipeline, engine, loop

**Acceptance**:
The mode in which the human judges an epic the factory has brought to the
acceptance gate, and merges it, sends it back with new tasks, or drops it.
_Avoid_: Sign-off, approval, QA, review

**Bench**:
The mode in which the human and an agent build one bead together, a task
or a stray bug, with the human answering and approving on the spot. Bench
work is never a lap, and it can run while the factory works an epic. A
bead labeled `bench` waits for bench work, and the factory opens no lap for
it. An epic whose only open tasks are labeled `bench` parks with a question
that names them.
_Avoid_: Pairing, implement, manual mode, attended mode

### Units of work

**Milestone**:
A bead that holds only epics, a container for planning, which the factory
never takes. Milestones wait only on milestones, as epics wait only on
epics and tasks only on tasks. A wayfinder map is the one milestone that
holds other beads, the questions it resolves before its outcome becomes
epics and tasks.
_Avoid_: Initiative, program, theme, saga

**Epic**:
A bead that holds only tasks, and the unit the factory takes. It is
self-contained: neither it nor any of its tasks waits on an open bead
outside it.
_Avoid_: Release, batch, feature, project

**Task**:
A bead inside an epic that is not itself an epic, whatever its beads type.
A task that waits on the human, or that lacks its Demo line, is still a
task; the factory does not take it yet.
_Avoid_: Ticket, issue, work bead, item, job

**Handoff**:
The step in which the human gives an epic to the factory. The epic's form
is checked, its factory rules are agreed, and the factory takes it.
_Avoid_: Launch, kickoff, dispatch, submit

**Factory rules**:
An epic's own settings and guidance, agreed at its handoff, which bind the
factory only while it works that epic. A setting is a named value the
scheduler reads, such as the lap limit, which starts from the lower of the
machine's and the repo settings' lap limit and can only go lower. Guidance
is prose that every worker follows and that the Spec check holds each diff
to.
_Avoid_: Epic config, run settings, policy, ruleset

**Preset**:
A named set of factory rules that handoff offers as a starting point, each
holding its settings and its guidance: the bug-epic preset for an epic that
fixes bugs, and the improvement-epic preset for an improvement epic.
Handoff's check prints both parts of each. Only the rules script writes the rules a
preset holds, and each change posts a one-line comment on the epic.
_Avoid_: Template, profile, mode

**Lap**:
One task's trip through the factory, from the start of its build to its
merge into the epic branch, retries included. It ends merged, which closes
the task; closed with nothing merged, when its build found that the task
needs no change; parked, waiting on the human; blocked, waiting on another
task in the epic; or interrupted, when the factory stopped or paused under
it. A task that did not close gets a new lap that starts from the work left
behind.
_Avoid_: Run, attempt, iteration, loop

**Parked**:
Waiting on the human before the factory goes on. A task or an epic parks
when the factory hits a cap or asks a question, and when the human parks
it to stop new stages starting on it.
_Avoid_: Stuck, on hold, needs-owner, escalated

**Paused**:
Waiting on the clock, for a usage window's reset or the API's return,
while the host still runs. A usage limit, an outage, a billing error, an
auth failure or a five-hour window past its reserve pauses the epic. Nothing new starts on what is paused, and
the factory retries after a back-off of 5, 15 and 30 minutes, then every
hour, and carries on by itself.
_Avoid_: Held, throttled, sleeping

**Stopped**:
No manager running for an epic the factory has taken, because the host is
gone or the human stopped it. Only the human starts it again, and the laps
it was running end interrupted. The human stops an epic from its host, or
from jidoka-ui when the host is gone; either way the epic's waker ends too.
_Avoid_: Crashed, dead, down, halted

**Dropped**:
Said of an epic the human gave up on. It closes without reaching main,
its running laps end, and its epic branch stays until the human deletes
it.
_Avoid_: Abandoned, cancelled, withdrawn, killed

**Epic branch**:
The branch that collects an epic's work while the factory holds it. Each
lap merges into it, and landing puts its work on main.
_Avoid_: Feature branch, integration branch

**Pass**:
One trip of an epic through the factory: laps for its tasks, side by side
where their dependencies allow, then the epic's own stages over all of its
work. A pass ends clean, and the epic goes to the human for acceptance,
or it ends with new tasks in the epic, and the next pass begins. Only a red
validation or the human's send back at the acceptance gate puts new tasks in
the epic, so only they start another pass. An epic runs three passes at
most: one that would start a fourth parks with a question, and each pass
past the third asks again.
_Avoid_: Round, cycle, sweep, loop; "pass" for a stage

**Stage**:
One step of a lap or of a pass, such as the build or the review.
_Avoid_: Step, phase, node, pass

**Cut off**:
Said of a stage whose worker ended because of an error or an interruption,
not because of its own work. The stage reruns from its start, and the
cutoff is not a try. A usage limit, an outage, a billing error or an auth
failure pauses the epic instead, and counts no cutoff.
_Avoid_: Failed, aborted, killed, crashed

**Track**:
How much of a lap a task goes through: the simple track or the full
track. The simple track is the build, the targeted tests and the merge
gate. The full track adds a research brief before the build, and between
the targeted tests and the merge gate an app check, when a holdout names
the task, then a Spec check. The pass's stages are
the same for every task. Handoff proposes a track for each task by a rule
a script checks, and the human confirms or flips it. A task is simple when
no holdout names it, its Seams line names one seam, and it adds no public
type or public API change, and is not the epic's spec task; any other task is
full. A simple task moves to
the full track only on evidence from its own lap, the targeted tests failing
twice, and the move is recorded in a comment with that evidence. A full task
never moves back.
_Avoid_: Route, path, class, weight, complexity

**App check**:
The lap stage in which an agent tests the running app from outside, against
the holdouts that name the task, before it reads the diff. It runs the app
on the lap's slot and reads no other holdout. A builder whose lap fails
here learns the holdout's id, the verdict and what a user saw, never the
holdout's steps.
_Avoid_: QA, black-box test, validation

**Spec check**:
The stage, in a lap or at the bench, that asks whether a bead's diff does
what the bead says, and nothing more. It ends as pass, send back or
cannot judge. Its send back returns the diff to the builder with
findings; the human's send back at the acceptance gate is a different
act.
_Avoid_: Review, spec review

**Merge worker**:
The worker a lap gets when newer work on the epic branch conflicts with
its own or breaks its tests, and which reconciles the two in the lap's
workspace. A lap that opens on work left behind, and cannot rebase onto
the epic branch, opens at the merge worker too, and goes back to the build
once the merge worker reconciled it, because its build never finished.
Validation gets one as well, when the merge of main into the epic branch
conflicts because another epic landed on the same lines: it merges main in
the validation worktree, and validation runs again on the merged head.
_Avoid_: Merge agent, conflict resolver

**Merge gate**:
The last stage of a lap, a script with no model in it that merges the
task into the epic branch only when the lap's record supports it.
_Avoid_: Land, merge agent, approval

**Merge lock**:
The lock a landing, the merge gate and every other move of an epic branch
take before they move a branch. Each repo has one, which all its worktrees
share, so work in one repo waits in line and two repos never wait for each
other. The lock names the bead or epic that holds it and since when. A lock
whose process is gone is cleared by the next taker in the same repo. Sessions
on jidoka 0.1.79 and older take one lock for every repo, and a taker waits
for that one too while its process lives.
_Avoid_: Queue, mutex, landing lock

**Protected path**:
A path that no lap but the spec task's may change: any path inside an
app's acceptance folder, as the repo settings name it. The lap mod refuses
every other lap worker's Write, Edit, delete, new folder and move in one, and
a delete or move of a folder that holds one, and the merge gate refuses any
other lap whose diff touches one.
_Avoid_: Locked path, guarded file, read-only path

**Test cleanup**:
The first stage of a pass, which deletes the tests the epic added or
changed that add neither confidence nor communication. Each deletion names
the kept test or acceptance spec that covers the same behavior. It commits
on its own, and its deletions are recorded for the gate's Tests removed
table. The pass starts only after every task has merged.
_Avoid_: Test pruning, test pass

**Tidy**:
The stage of a pass after test cleanup, which runs no-comments and unslop
over the files the epic added or changed outside the acceptance folders, in
tidy batches side by side on the local tier, with no human prompt. It leaves
out a file that only moved and a file whose change is a few lines, and a
factory rule, `tidy_batch_limit`, caps the batches. It leaves out the files past the cap
too, and the gate page names them. It edits
only the files it takes and may add a new file, never in an acceptance folder, and
once every batch's worker is done a script commits their changes as one
commit of their own. The local tier can route to t3 OpenCode: each batch then
runs as a child task started in T3's auto-accept-edits mode, so its edits go
through and a shell command asks for an approval, which no one gives. The
batch's action carries the epic's base and its file list, the child's task
holds the diff against the base, and the child edits the files through
OpenCode's edit tool. T3 ends the manager's wait on a child as soon as the
child asks for an approval, so the manager cancels it and the batch fails at
once. A batch whose child fails, asks for an approval, or runs out its time
reruns on the native route; a child that ran out its time is told
from one that failed in the ledger and on the gate page.
_Avoid_: Polish, comment pass, prose cleanup

**Tidy batch**:
A slice of the tidy's files, a few of them and of a bounded size, that one
tidy worker reads whole and edits. A batch of one file can go over the
size bound; its worker reads only the parts around the epic's change, which
it finds with `git diff` from the epic's base. The batches of one tidy share its
worktree and its head, and no file is in two of them.
_Avoid_: Lane (that is the review's), chunk, shard

**Local-model trial**:
A factory rule, `local_trial`, that makes an epic's first pass run the tidy
twice from the same head, one tidy after the other: first on the local
tier's route, then native. The native tidy lands on the epic branch as every
tidy does. The local tidy is evidence only: its commit is kept on a ref of
its own, the epic branch does not change, and landing or dropping the epic
deletes the ref. The acceptance gate page shows the two tidies side by
side, each with its route, model, wall time, files changed and diff, so the
human can judge the local route on one real pass. The gate has no button to
switch routes; the human changes the local route with `/jidoka:setup`.
_Avoid_: Bake-off, A/B test, shadow run

**Trial tidy**:
One of the local-model trial's two tidies, the local tidy or the native
tidy. The epic records each with the route that ran it, as the settings
named it when the tidy was first handed out, its wall time, its commit and
its files, and for the local tidy each batch with whether the local model
did it.
_Avoid_: Arm, side, variant

**Review**:
The stage of a pass after the tidy, in which the Comments, Standards and
Spec lanes each read the epic's diff, and on the epic's first review the
Design lane reads the modules the epic touched, in a worker of their own,
side by side.
Each review finding names a file and line, a size (small, medium or large)
and a confidence (high, medium or low, a grade unlike a question's percent).
A finding about a comment the diff deleted also carries the deleted text, so
the fix worker can put it back; it goes to the fix worker whatever its size
and confidence.
A large finding of the Comments, Standards or Spec lane also carries the
lane's own Demo and Seams lines for the task it becomes; one that lacks them is
still filed, labeled needs-triage. A large Design finding goes to design
findings, which keep neither line.
Other findings of low confidence are never fixed and are listed at the
acceptance gate; small and medium ones go to the fix worker; large ones become open
tasks outside the epic, linked discovered-from to it, for a bench or a later
epic. A later pass reviews only what changed since the last review.
_Avoid_: Code review, audit, spec review

**Fix worker**:
The one worker of a pass, on the standard tier, that fixes the review's
small and medium findings of high or medium confidence. A script commits
its changes to the epic's files as one commit of their own, and validation
follows. The script undoes the worker's change to any other file and files it
outside the epic as discovered work, naming the finding it served.
_Avoid_: Fixer, repair agent, cleanup worker

**Validation**:
The last stage of a pass: the full test suite with every acceptance spec,
the epic's holdouts and every standing holdout, run on the epic branch.
The specs are the ones the epic records and, for an app whose repo settings
give a command that lists its specs, every spec that command prints. They
run after the suite passes, side by side on the slots that no
other running epic needs for its first lap, never more at once than those
slots and each on a slot of its own, and validation records how many ran and
how long the run took beside the suite's figures. A failing spec files a task in the epic that names it.
_Avoid_: Test gate, app check, QA

**Acceptance gate**:
Where the factory's work on an epic ends and the epic waits for the human
to merge it, send it back with new tasks, or drop it.
_Avoid_: Approval gate, sign-off

**Send back**:
The human's choice at the acceptance gate to return the epic with one note
for each problem, a note pinned to a line of the epic's diff when it is
about that line. A send-back worker turns each note into a task in the
epic, with a proposed Demo line, Seams line, area and track. The epic
leaves the gate and its pass count starts again. The Spec check's send back
is a different act.
_Avoid_: Reject, rework, bounce, reopen

**Landing**:
Putting an accepted epic's work, or bench work, on main as one commit or
one per task. Bench work runs its suites once, at landing, on the branch
rebased on main: those of the apps its diff reaches and of every app that
depends on them, or every app's when the repo settings cannot tell what the
diff reaches. Validation always runs the full suite, and an epic's work is
tested again if main moved since validation. An epic parked at its pass cap
with open tasks lands too, and its open tasks move to a new epic that
planning takes up. A landing whose
rebuild conflicts with main, or whose full suite fails on the rebuild,
lands nothing. The epic leaves the acceptance gate and its pass runs
validation again, which catches up with main and brings the epic back to
the gate.
_Avoid_: Merge (a lap merges into the epic branch), ship, release, integrate

**Discovered work**:
A problem a lap or a pass finds outside the task or diff it is working on.
It is filed as a bead inside the epic when the epic cannot be accepted
without it, and outside the epic otherwise. A lap's finding is linked
discovered-from to the task it was found in. A pass's finding inside the
epic is the epic's child, which says where it came from; outside the epic it
is linked discovered-from to the epic. A worker never files it: its stage
ends with a discovered-work report in its scratch folder, and a script files
it. Work filed outside the epic carries the worker's own Demo and Seams and
names its file in a found-at comment, not in its description; without a Demo or
Seams it is filed labeled needs-triage and never refused. A lap that cannot
finish without its discovered task ends blocked, and the task waits on the new
one.
_Avoid_: Side quest, follow-up, tech debt

### Asking the human

**Question**:
A worker's request for a decision from the human, which parks its task or
its epic. It asks in one sentence, which is the heading of its page and the
first line of its comment, and says what the worker found, the options,
each with the worker's confidence in percent that it is the right answer
and what happens next if the human picks it, and the one it recommends. A
report where an option lacks what happens next is refused and counts a try;
jidoka writes that line itself for a permission question's options.
Unparking without an answer takes the recommendation. A worker never asks
live: its stage ends with a question report in its scratch folder, and a
script posts it on the task. A worker makes the choice as an
assumption instead when the bead, the epic, the glossary or an ADR already
settles it, or when its recommendation reaches 90% and is cheap to reverse.
_Avoid_: Escalation, prompt, ask, blocker

**Assumption**:
A choice a worker makes inside its task without asking, because it is
cheap to reverse and leaves the task's Demo line as it was. Acceptance
shows the human every one.
_Avoid_: Guess, decision, note

**Notification**:
A message telling the human that the factory waits on them: a task or
the epic parked, only parked tasks left, the epic at the acceptance gate,
the factory stopped with work left, the factory paused on a billing error,
an auth failure or an outage past an hour, or the host asking for a
permission while an epic runs. It points at a bead, and the bead carries the
question; missing a notification loses nothing.
_Avoid_: Alert, ping, push, notice

**Page**:
A web page that shows the human the work at a moment that needs them,
such as a question or the acceptance gate, through diagrams and examples.
It sits beside its bead, and the bead keeps the record in plain text.
_Avoid_: Report, artifact, view, explainer, dashboard

**Review guide**:
The page at the acceptance gate, read top to bottom: what the epic does in
short, before and after, how it works, what changed with each file's diff,
the evidence, assumptions, design findings, removed tests, what nothing
checked, cost, merge danger and the proposed commit message, then the
human's decision.
_Avoid_: Gate report, summary, PR description

### Holdouts

**Holdout**:
A scenario, in prose with exact expected values, of what a user does to
the running app and what they then see. The human approves an epic's
holdouts in planning, each one names the tasks it exercises, and no
builder ever reads one.
_Avoid_: Acceptance test, hidden test, secret test, eval

**Promoted holdout**:
A holdout the human promotes at the acceptance gate. Landing files a
planning bead outside the epic, labeled `human`, that holds its scenario, and
the coaching skill run on that bead starts from it. It is not a standing
holdout: no validation runs it, and it retires with the epic's others.
_Avoid_: Kept holdout, saved holdout

**Standing holdout**:
A holdout the human keeps at acceptance, which every later validation
runs. An epic's other holdouts retire when the epic is accepted.
_Avoid_: Regression suite, smoke test, golden test

### Acceptance specs

**Acceptance spec**:
An executable example, in the words of the app's users, of one thing the
app does. It runs against the real app and fails until the app does it.
The human approves each one in planning, builders read and run them but
never change them, and they stay with the app after the epic is accepted.
_Avoid_: Acceptance test, executable spec, Gherkin scenario, feature file,
BDD test

**Protocol driver**:
The code beneath an app's acceptance specs that reaches the running app
through its command line, API or UI and makes the checks the specs ask
for. Writing it fixes the app's interface.
_Avoid_: Harness, adapter, fixture

**Coaching**:
The planning step in which an agent writes an epic's acceptance specs with
the human. It asks rounds of questions, each with examples and a
recommendation, and only after the human answers does it propose test
cases. It runs after to-spec and before to-tickets, or alone on an existing
epic, and the approved test cases go onto the spec task's description.
_Avoid_: Interview, spec workshop, BDD session

**Test case**:
A proposed acceptance spec before the human approves it, named in the
words of the app's users. It carries the code of the spec, a plain reading
and its answer to the deletion question.
_Avoid_: Scenario, story, example

**Plain reading**:
The one or two sentences that say what a test case checks, with its exact
values, for a person who never reads the spec's code.
_Avoid_: Description, summary, docstring

**Deletion question**:
"If this feature were deleted, would the spec still pass?" A test case
whose answer is yes is already true or does not test the feature, and
coaching reworks or drops it.
_Avoid_: Mutation check, sanity check

**Interface table**:
The list, on the spec task's description, of what the test cases need
from the app that the protocol driver does not offer yet, each row with its
shape and the test cases that need it.
_Avoid_: API list, driver gap

**Spec approval page**:
The page beside an epic while coaching waits on the human. It shows each
test case with its code beside its plain reading and its answer to the
deletion question, then the interface table, and ends in the answer panel.
Posting it puts the human label on the epic, and a press on Approve or Ask
back comments the answer on the epic and takes the label off.
_Avoid_: Spec review page, approval screen

**Spec time limit**:
The seconds an app's settings allow for validation's run of its acceptance
specs, from the app's first spec starting to its last one ending, whatever
the other apps' specs took beside it. A run over it shows the slowest specs at acceptance and files a
design finding against the protocol driver, or adds a sighting to the
open one.
_Avoid_: Spec timeout, spec budget

**Suite time limit**:
The seconds an app's settings allow for validation's run of the app's
full-suite command, 1800 when the settings give none. Each full-suite
command carries its limit, so every run of the suite ends a command that runs
past it. Validation reports a timed-out command as a validation that is
neither red nor green. It files no task, and parks the epic on the human with
the setting to raise. The factory manager runs each call that can run
validation in the background for the wait that the settings script prints:
these limits and the apps' spec limits summed, and a margin, so that the
host's command limit does not end the suite first.
_Avoid_: Suite timeout, test budget

**Spec task**:
The task that builds what an epic's new acceptance specs need from the
protocol driver, so that they run and fail. Its lap is the only one that
may change the code beneath the acceptance specs, and the tasks that make
them pass wait on it. The specs script records it in the epic's metadata,
with the specs each task makes pass, the app they belong to, and the specs
planning marked as already true, and handoff shows those specs and proposes the
full track for it. The red run, the green run, the merge gate and validation all
run a task's specs on that recorded app, whatever app the task's targeted tests
belong to. The merge gate runs all of the app's specs on its lap and merges it only
when each new spec fails as a failed check, never as a build or driver error,
and every other spec passes.
_Avoid_: Driver task, harness task

**Red run**:
The run of the acceptance specs a task makes pass, made by its build worker
before it writes code. Each spec that fails carries the failure the worker
expected, and a spec that already passes is recorded as passing, which the
gate comment counts and the gate page lists under "Acceptance specs that passed
before the build". A task holds one red run, and a lap without one is refused
at the merge gate.
_Avoid_: Baseline run, failing run

**Green run**:
The run of those same specs on the lap's head, made by the scheduler once
the targeted tests pass. Every spec must pass, and the merge gate refuses a
lap whose green run was made on another head.
_Avoid_: Passing run, final run

### Keeping the code well built

**Design finding**:
A problem in how the code is built, named by a review or by the human. It
stays a bead outside any epic until planning takes it up or the human
closes it.
_Avoid_: Tech debt, design debt, smell, cleanup item

**Sighting**:
A later pass or planning session meeting a design finding again, recorded
on the finding. A finding's sightings show how often its code is worked on.
_Avoid_: Hit, vote, occurrence

**Design lane**:
The review lane that judges the design of every module the epic touched,
each read whole rather than as a diff, against one catalog: smells.md with
Ousterhout's red flags, codebase-design's terms and Farley's tells. It runs
on the epic's first review only, because it finds a refactor in almost any
code it reads, and a later pass that ran it again would never settle.
_Avoid_: Architecture review, design review

**Lizard hint**:
A function the epic added or grew past the repo's lizard limits, listed by
the lizard script for the Design lane to weigh. A hint is a lead, never a
gate: it is kept at low confidence, so the acceptance gate lists it and
nothing else acts on it.
_Avoid_: Complexity violation, lint error

**Prefactoring task**:
A task that reshapes existing code so that a later task in the same epic
is easy, and changes nothing a user sees.
_Avoid_: Preparatory task, enabling task

**Improvement epic**:
An epic that changes how the code is built and nothing a user sees. Only
the human starts one.
_Avoid_: Refactoring epic, cleanup epic, tech-debt epic

**Improvement share**:
The part of recent epics' spend that went to prefactoring tasks and
improvement epics.
_Avoid_: Refactor ratio, investment

### Running the factory

**Host**:
The harness session the human starts and works in. Planning runs in it,
and after a handoff the factory's manager runs in it too.
_Avoid_: Root session, driver, parent

**Heartbeat**:
A file in the jidoka home, one for each epic a manager runs. The manager's
first call writes it with the id of the host session it runs in, and the lap
mod of that session rewrites it every minute while the host lives. A host
with no lap mod, such as Antigravity, names its T3 thread instead, and its
**Beater** rewrites it every minute. A beat
from any other session open in the repo writes nothing. It holds the second
of the last beat, so a heartbeat that stops getting younger shows a stopped
factory. It also records a stop: the call that closes a manager's run sets its
stopped field, so that the host's beat does not show a manager that is gone,
and a stopped heartbeat counts as stale at any age until the next manager's
first call. It holds the limit of a fresh beat too, so jidoka-ui reads the limit
and keeps no copy. An epic handed off with no manager has none. Under T3 a
released host has no lap mod, so the **Waker** beats the epic while it
waits, with the session the heartbeat names.
_Avoid_: Pulse, ping, keep-alive

**Beater**:
The detached background script that beats a manager's heartbeat for a host
with no lap mod. A manager's call starts it for the manager's T3 thread, at
most one for each thread. It renews only the epics whose fresh heartbeat
names that thread, and it never asks whether the host still lives. It ends
on a stop, when another session claims the epic, or when its thread holds no
fresh epic. A host that is gone while its beater runs shows a running
factory until the human stops the epic, and a manager that starts on the
epic meanwhile is a second manager.
The beater also does the lap mod's other duties for the thread's manager.
It wakes the manager after a turn that failed, with the same back-off, and
pauses the epic when the account is signed out. It does the waker's work:
when the thread sits idle and the watcher would wake, it sends the
carry-on prompt. It sends the permission-prompt notice once for each
approval the thread waits on, and it writes the ledger row of each run of
the manager that ended, from the run's provider turns. It keeps the ids it
handled, so a beater that starts again repeats neither.
_Avoid_: Daemon, pacemaker, keep-alive

**Waker**:
The detached background script that wakes a manager T3 released. It starts
when T3 ends the session of an idle host and a manager of that session
recorded its T3 thread for an epic the factory still holds. It reads the
epic's beads like the watcher does, beats the epic's heartbeat while it
waits, and at the first unpark, new task, end of a pause or room freed by
another running epic sends the thread the prompt that makes the manager run
`scheduler carry-on`. At most one waker runs for an epic, and landing or
dropping the epic deletes its thread record and waker file. A stop ends the
waker, and so does a manager that starts on the epic in another session: a
running waker means no manager runs, so that manager takes the epic at once
instead of waiting out the heartbeat.
_Avoid_: Daemon, resumer

**Watcher**:
The background script the manager starts when nothing can run. It exits
when a task is unparked, a task is added, a task merges, a pause is over,
or room frees for a ready task of the epic, because another running epic
freed a slot or an area or stopped reserving a slot, or because room was
already free when the watch began. The manager then goes on. After a failed
turn, the lap mod wakes a host that sits idle with a timer and a prompt.
While it runs it keeps a **watcher record** in the jidoka home, with the
epic, its process, the session that started it, the time and what it waits
for, and removes it when it exits. A record whose process is gone counts as
no watcher, so an epic with no live process behind its record is watched by
nobody.
_Avoid_: Poller, daemon, listener

**Status script**:
The script that shows, from any terminal and with no host, each epic the
factory holds and each task's lap, stage, tries and time against its wall
clock, with the age of the epic's heartbeat, and the epic and task that hold
each of the machine's slots. It reads and changes nothing.
_Avoid_: Dashboard, monitor

**Factory state**:
The one state of an epic the factory holds, with the one next step the human
can act on. It is running, when a manager works it; waiting, when a live
watcher waits and the factory carries on by itself (on Antigravity, a live
beater counts as the watcher while no lap runs and T3 shows no run in the
manager's thread), or when a merge of the epic waits for the merge lock, and
the next step then names the lock's holder; waiting on you, when the
epic carries the human label, or a task does while a manager's heartbeat is
fresh and a live watcher waits, for a question, the acceptance gate or a
budget park; or stopped, when no manager runs it. It follows from the
epic's heartbeat, its watcher record, the merge lock and the human label. Answering wakes the
factory only when a live watcher's record lists the bead that was answered;
otherwise the human runs `/jidoka:factory` after the answer. The factory state
script prints it.
_Avoid_: Status (that is the status script's table), health, mode

**Manager**:
The agent in the host that works an epic through its passes. It starts the
workers the scheduler calls for and reports back how each one ended.
_Avoid_: Orchestrator, coordinator, root agent

**Scheduler**:
The script that reads an epic's beads and says what the manager does
next. It applies the dependencies, areas and caps; the manager never does.
_Avoid_: Orchestrator, dispatcher, engine, conductor

**Outcome**:
How a worker's stage ended, as the manager reports it to the scheduler,
from a fixed set. A build ends done, failed or cut off. Done names the
app and the filter of the build's targeted tests. A build also ends no
change when its task needs none, with its reason in the scratch folder; the
task closes with that reason and no try is counted. A research brief ends
done with the brief in the scratch folder, an app check ends done with its
report in the scratch folder, and a Spec check ends pass,
send back with its findings, or cannot judge.
_Avoid_: Result, status, verdict

**Try**:
One failed go at a lap's stage, which counts toward the stage's cap. A
failed build, red targeted tests, a filter the targeted tests refuse and
a lap with no commit the epic branch lacks, unless its build ended no
change, are each a try of the build, and the third parks the task. A merge
worker that fails, leaves its
rebase unfinished, leaves the lap without the epic branch's head or leaves
tests red is a try of the merge, and the second parks the task. A validation
merge worker that fails, or reports done with no finished merge, is a try
of the merge too, and the second parks the epic with a question. A cutoff is
not a try, nor is the epic branch moving under the merge gate, nor is
newer work that calls the merge worker.
_Avoid_: Attempt, retry, strike

**Cap**:
A limit on one lap that parks its task and never stops the factory: three
tries of the build, two tries of the merge worker, two send-backs from the
checks together, and three cutoffs of one stage, apart from the human's own
stop. A stage has a wall
clock, 60 minutes for the build and 30 for any other stage, unless the
epic's `wall_clocks` rule names another. A stage past it ends cut off when
its worker reports it cut off; a worker's complete report that comes after
the wall clock is taken as the stage's outcome.
_Avoid_: Budget (that is dollars), limit, quota, timeout

**Brake**:
The stop on new laps that three laps in a row, parked at the same stage
with no merge between, put on an epic. The laps already open run on. It
lifts when the manager files a fix task in the epic. The human's own brake
is the `human` label: on a task it stops new stages on that task, on the
epic it stops new stages on every task, the running stages finish, and
taking the label off lets the factory go on.
_Avoid_: Circuit breaker, halt, freeze

**Worker**:
An agent the manager starts to run one stage, in the host's own harness
or in another harness the host can reach.
_Avoid_: Subagent, child, lane

**Tier**:
A grade of worker that a stage asks for, such as deep or light. A stage
never names a model; each machine's routes say how it runs each tier.
_Avoid_: Class, level, size, model

**Route**:
How one machine runs a tier: a model and effort in the host's own
harness, or in another harness. A t3 route is a child task that T3 runs on
a provider, a model and an effort from its catalog, which setup reads under
T3, and the name of the option that sets the effort on that model, as the
catalog lists it: `reasoningEffort`, `effort`, `variant` or `thought_level`.
A t3 route sends its effort under that name; a route recorded without one
sends it under the name its driver implies, else under `effort`. A t3 route, like a codex route, may not serve a tier whose stages
write: T3 starts a child in the main checkout or in a checkout of its own,
never in a lap's worktree. The one exception is a t3 OpenCode route, which
names `opencode` as its driver and serves the local tier, whose only writing
stage is the tidy: its child runs in T3's auto-accept-edits mode, where a
shell command asks for an approval, and changes the files of the tidy's
worktree through OpenCode's edit tool. T3 cannot pick an OpenCode agent, so
the child runs under OpenCode's default one. A child that asks for such an
approval fails its batch at once and falls back; the lap mod, which
keeps a permission prompt from holding a lap, does not guard a T3 child.
Setup checks nothing of OpenCode on the machine for the route. Each machine
keeps its own routes, one table for each host, and a script reads the table
of the host it runs under. Claude Code's table is the `routes` of the machine
settings. Antigravity's holds a native route for each tier that T3's
Antigravity catalog fills: a T3 Antigravity thread, its model the catalog's
model id and its effort that model's thought level, on Gemini 4 Hydrogen for
the light and local tiers, on Neon for standard and on Neon, or Carbon when
the catalog lists it, for deep. It never holds one of the catalog's Claude
models. The second tier's route is proposed the same way on both hosts: on T3 Codex
or in codex when either exists, else Antigravity's deep route. A route that
cannot run falls back to the host's harness. A route that fails reruns its stage once on the native route, the
host's own harness at the model and effort the tier asks for; a second
failure is the stage's own failure. Under Antigravity that route is a T3
Antigravity thread: the tier's own when it is one, else the light tier's for
the local tier and the deep tier's for the second tier.
_Avoid_: Provider, backend, adapter

**Machine settings**:
What install and setup record about one machine in jidoka's home: its
Python, config dirs, the route table of each host, the default budget of an epic, the reserves,
the lap limit, jidoka's source repo and the jidoka-ui that the installer
published, which the factory starts. They hold nothing about a repo.
_Avoid_: Global config, user settings, preferences

**Setup**:
The step the human takes, with `/jidoka:setup`, to set the machine settings
that jidoka can propose from what it finds on the machine: a route for each
tier, the default budget, the reserves and the lap limit. It shows the
proposal and writes nothing until the human confirms. It is not onboarding,
which brings a repo under jidoka.
_Avoid_: Configure, install, init

**T3 token**:
The read-only token that setup issues, on the human's confirm, for T3's local
server, with the scope `orchestration:read` and the label `jidoka`. It is the
narrowest scope that serves T3's provider status, and it can also read every
thread. Jidoka's home keeps it in a file only the user can read, and no output
or log ever holds it. A script trades it for a ticket and opens T3's websocket
to read the provider status: whether the Antigravity account is signed in.
A refused ticket, a closed socket or an unknown reply is no status.
_Avoid_: Session token, API key, credential

**Account**:
The login a harness runs on at the moment, with its own usage windows or
its own bill: a subscription at home, an API key at work. The human may
change it at any time; jidoka reads it and never chooses it.
_Avoid_: Subscription, plan, login, seat

**Bucket**:
The part of an Antigravity account's quota that one family of models
draws on, such as Gemini or Claude and GPT together, with a five-hour and
a weekly window of its own. A reserve on that account watches the bucket
of the stage's model. On each scheduler call under an Antigravity host a
script reads the buckets from T3 and writes them to `usage/antigravity.json`
in jidoka's home; a failed reading, or one T3 checked more than ten minutes
ago, leaves no file and counts as none.
_Avoid_: Pool, quota group

**Budget**:
The most an epic may spend, in dollars at list price, before it parks.
Handoff proposes one that grows with the epic's tasks. It is the cost of the epic's
own stages once, plus the cost of a lap for each task times the task count.
Each cost is what the repo's epics spent in the ledger, once the ledger holds
five tasks, else a fixed figure, 15 dollars for the stages and 10 for each
task. The cost of the stages is the mean over the epics that reached a pass
stage, and the manager's spend counts with the laps, for each task. The human accepts the proposal or gives another, and it becomes the
epic's `budget` rule.
_Avoid_: Spend cap, limit, quota ("cap" counts tries)

**Reserve**:
The share of an account's usage window that the factory leaves unused.
Past it, the factory starts no new stage on that account. An epic's
`reserves` rule sets it for the account, else the machine settings' default
does, and one share holds for both windows; an account with neither keeps
10% of the five-hour window and 25% of the seven-day window. Past the five-hour reserve
the epic pauses until the reset; past the seven-day reserve it parks with a
question that gives a projection and three choices. The factory reads the
account afresh on every call of the scheduler. The Antigravity account has
its own share, under `antigravity`, and its reserve watches the bucket of
the model that a stage is about to start on. A bucket's session window counts
as the five-hour one and its weekly window as the seven-day one. A model draws
on the bucket of its family, Gemini for Neon, Flash and Hydrogen, Gemini
Argon, or Gemini Carbon. The reserve applies to each stage about to start.
One past its reserve is held back and the epic pauses or parks only when
every stage that may start is. A stage on another bucket, or on a model with
none, runs. With no reading the reserve holds nothing back, and the epic gets
one comment the first time a reading fails for a cause and one when readings
return.
_Avoid_: Headroom, buffer, threshold

**Ledger**:
The SQLite file in jidoka's home that holds one row for each worker run and
each request of a manager, priced in dollars at list price when the row is
written. It holds every repo and outlives the epics it prices. An epic's
running total, kept in its metadata, is the sum of its rows. Under an Antigravity
host a worker's row takes its tokens from the provider turns of the worker's T3 thread, read from each turn's
`turnTokenUsage`, and its model from the `modelSelection` of the turn's run: fresh input is the input
less the cached and cache-creation tokens, cached and cache creation count as such, and reasoning is not added
to the output, because T3 already counts it there.
_Avoid_: Spend log, usage table, cost database

**List price**:
What a provider's pricing page asks, at its standard tier, for a million
tokens of each kind of one model. When a price has a date, the one in force
today is the list price. jidoka reads it from the pages and keeps it in its
home for seven days; its own hand-written table prices what the
pages do not list. Google lists no cache-write price for Gemini, so the list
price of Gemini cache creation is the model's input price.
_Avoid_: Rate card, cost, tariff

**Area**:
The part of the codebase a task is expected to touch. Handoff names one
for each task, and two laps in the same area never run at the same time. Areas
count across the running epics of one repo: no lap opens for a task whose area
an open lap of another running epic of the same repo holds. Epics in different
repos never share an area, whatever the areas are called.
_Avoid_: Zone, lane, component, scope

**Lap limit**:
The most laps of one epic that run at the same time. Three limits cap it,
and the scheduler applies the lowest: the machine settings' lap limit caps
every epic on the machine, 4 when they hold none; the repo settings' lap
limit caps every epic of that repo; and an epic's factory rule caps that
epic alone, and can only set it lower. The machine's limit also caps the
laps of all running epics together.
_Avoid_: Concurrency, parallelism, max workers

**Slot**:
A number from 1 up that a lap holds while it is open. Slots belong to the
machine, not to an epic or a repo: slot numbers are unique on the machine. A
new lap takes the lowest one that no open lap on the machine holds, from one
record in the jidoka home that every running epic's scheduler shares under a
lock. A slot held by an epic whose heartbeat went stale, or by a lap that is no
longer open, is free again, and each running epic keeps at least one, an
epic in validation included: its specs take the slots no other running epic
needs, and it takes no area. An epic
whose pass owes a stage holds one slot for the pass workers, all of them
alike, and no area, and keeps the same slot for as long as the pass owes a
stage. The repo
settings' slot use says what a lap does with it, such as pick a port, so two
laps side by side never clash, even laps of two repos, and so two app checks
never share one.
_Avoid_: Port, seat, index

**Scratch folder**:
The `.scratch` folder at the root of a lap's worktree, where the lap's
workers keep files that are not part of the work. The repo's git exclude
file hides it from every git status.
_Avoid_: Temp folder, tmp, workspace

**Profile guard**:
The PreToolUse hook in the profile copy that holds a lap worker's tool
calls to the lap's rules, as the lap mod does for a Claude Code worker. It
loads in every T3 Antigravity session, so it acts only when the call's
folder or workspace is a lap worktree with a guard record, and prints
nothing elsewhere. Inside a lap it allows a listed `run_command` and denies
any other, and it denies a command it cannot split. A delete, a new folder
and a move must land inside the worktree and outside the acceptance
folders, as for the lap mod. A `write_file`, `edit_file` or `notebook_edit`
must name an absolute path that really lands there, links followed. It
allows `read_file`, and denies `invoke_subagent`, `define_subagent`,
`ask_question` and any tool it does not know, by name. Each denial has the
lap mod's reason. A crash exits nonzero, which fails the call closed.
_Avoid_: Antigravity lap mod, permission hook

**Guard record**:
The file in the jidoka home, keyed by a lap worktree's path, that tells the
profile guard the worktree is a lap. It names the kind of worker, the lap's
stage, the lists `lap_lists.py` prints for that worker and the acceptance
folders `lap_protected.py` prints, or null when they could not be read, so
the guard never runs either script on a call. Its lists hold the calls to a
script the epic added, which hold only while a file is the epic branch's
copy, so the guard asks git about that file at a call that names it, and
holds a call to it only when the script it spells, read against the call's
folder, is that file.
_Avoid_: Lap record, guard config

**Stage thread**:
The top-level T3 thread that runs one stage of a lap on an Antigravity host,
which has no Agent tool to start a worker. `factory.py start` writes the
guard record, then launches the thread in the lap's existing worktree on the
route's model and thought level, titled `lap · ` and the task's title with no
bead id, and prints the thread, the deadline and the calls that wait and
report. Every stage with a worker starts this way: research, build, app
check, Spec check and merge. A pass's test cleanup, each of its tidy
batches, each review lane on the host's provider, the design lane and the fix
worker start the same way in the pass's worktree, titled `lap · `, the
epic's title and the stage, with a guard record of the kind `lap` that holds
the list a pass worktree gets: the epic the folder names and the looks. The
tidy runs on the local tier's route, and a batch or a review lane keeps its
state in its own scratch folder, because they share the worktree and its guard
record. The second tier's Spec lane is no thread. It runs through the codex
lane script or the T3 lane script, as the second tier's route says.
A thread has no agent type, so the app check's thread and the Spec check's
open with the worker's instructions from the plugin's files, ahead of the
prompt. The manager calls those as printed. Each `wait` is up to `t3_stage.STEPS_IN_ONE_WAIT` T3 steps,
ending at once when the run ends. A stage's deadline is its wall clock, from the epic's `wall_clocks`
rule when it names the stage. A stage whose run goes on past the deadline is stopped with an interrupt and
ends cut off, and so does a run that ended past it with no reply; a run that ended past it with a reply
is reported with that reply, not cut off. `report` reads the thread's last reply and
archives the thread, and removes the guard record once the read has answered,
whether or not the archive does; a pass's record goes with the last of its
threads reported. A `stop`, and a resume that ends a lap interrupted or finds
it merged, remove the lap's guard record too. A stage thread is never
deleted, because T3 offers to delete its worktree with it. Calls to T3 go
through `acp-mcp-call`, as the manager's own thread.
_Avoid_: Worker thread, child thread, sub-agent

**Profile copy**:
The plugin as install.py converts it for a T3 Antigravity profile, in the
profile's `config/plugins/jidoka/`. It holds the plugin's files, a root
plugin.json and hooks.json, and skills and agents named `jidoka-<name>`. It
has no launcher and no scripts. Its hooks and its skills name them by
absolute path in the version's snapshot, and its hook commands bind the
jidoka home the install recorded and name the Antigravity host. It has no
lap mod and no SessionEnd hook. A second install of the same version leaves
it as it is, edits included, and an install of another version replaces it.
_Avoid_: Antigravity install, converted plugin

**Lap mod**:
The hooks module in jidoka's plugin that decides every lap worker's tool
call ahead of the host's rules, mode and prompt, so no lap waits on a
permission prompt. It allows a call on the built-in list, the repo's
list or the lap's epic's factory rules, refuses a write outside the lap's
worktree, whether by its path or through a symlink, and denies the rest
with a reason. It decides a worker's first call too, before the worker's
agent id is known. The built-in list holds every call the tool marks
read-only, a write inside the worktree, a delete there with `rm` or
`git rm`, a folder made there with `mkdir -p`, a file moved there with `mv -f`
or `git mv -f`, the commands a human added to it for every repo on the machine,
the searches and looks, `grep` by name or by its absolute path, `git grep`
without the option that opens its matches in another program, `head`, `tail`,
`wc`, `ls` and `cat`, and entries scoped to one stage: a merge worker alone may
rebase the lap onto the epic branch, abort or continue that rebase, add
paths and look at the conflicts with git, and the merge worker of a
validation alone may merge main, abort or continue that merge, add paths and
look at the conflicts. A stage-scoped entry says what
may follow its words, so `git rebase` never takes `--exec` and `git grep` never
takes `-O`, alone or in a bundle. The repo's list
is the repo settings' worker commands and each app's test command. A lap
worker may also run a script that the epic branch added since main, by its
path in the worktree, directly when the file is executable and through the
interpreter its extension names, and only while the worktree's copy is still
the epic branch's copy at the moment of the call, compared byte for byte with
no filter applied, and only in a call that moves or deletes no path, so a
script the worker has edited, or that the epic branch has since changed, is
judged by the lists alone; a script the lap itself added, or one outside the
worktree, is judged by the lists alone. These calls are held by the lap mod and
by the profile guard alike, each of which asks git at each call; the guard
record holds them. A lap
worker may run a listed command behind plain assignments of variables that the
repo settings' `slot_use` names, by the rule the app process script applies to
`--env`, so never one that changes how a program is found or loaded. A delete
behind such a variable gets only what a list entry allows it. A lap worker may
make folders and move files inside its worktree, outside every acceptance
folder its lap may not write in, when each path is named one by one and really
lands inside the worktree, by the delete's rule: no glob, variable or `~`, no
variable set in front, and no change of folder before it.
_Avoid_: Permission hook, guard, sandbox, allowlist

**Permission question**:
A question about a call the lap mod denied, when the worker has no other
way round it. It names the denied call, a pattern, the command prefix that
would allow it, and the cause of the denial the lap mod gave, and its
options are the three lists, the epic's factory rules, the repo's list and
the built-in list, and `none`. The answer names one list by opening a
comment with its name, the pattern goes onto it, and the next lap's mod
allows the call. Any other answer is `none`: the pattern goes on no list,
and the next lap's build carries the comment. Jidoka writes each option's
card in ordinary words: the change the list makes, what the worker does
next with the denied call, and the list's name as the answer word the
human types. The lap mod judges the paths of a delete, a new folder or a
move before it reads any list, so for every cause but `off-lists` and
`unreadable-delete` no list can allow the call: the question then offers
`none` alone and says so, and whatever the human's comment opens with, the
answer is `none`. It also writes the situation line, what the worker tried and
the rule that stopped it, and the four-step diagram of the task, the call,
the denial and the park; the page and the comment carry no raw denial
text. The worker's reasons for its pick go on the recommended card.
_Avoid_: Permission prompt, approval request

### Repos

**Onboarding**:
The one-time step that brings a repo under jidoka on one machine. Its
beads start in stealth mode, and jidoka records what it needs to know
about the repo and its apps.
_Avoid_: Adopt, install, enroll

**Repo settings**:
What onboarding records about one repo on one machine, in jidoka's home and
keyed by the repo's main worktree: its build, the commands lap workers may
run, how a lap tests and uses its slot, the lap limit, each app's build,
run and test commands, the files it owns, the apps it depends on and its
hand-run tests, the files whose change needs no suite, the paths of the
repo's glossary and ADRs with whether the repo commits them or keeps them
private, and its rule conflicts. Private glossaries and ADRs stay at their
paths, hidden through the repo's git exclude file, for a shared repo whose
team has not agreed to them. A bench worktree links to the main checkout's
copies, so every worktree shares one copy.
_Avoid_: Repo config, profile, manifest

**Rule conflict**:
A rule the repo documents, in its `CLAUDE.md`, `AGENTS.md`, `CONTRIBUTING.md`
or the like, that overrules one of jidoka's session rules, such as a doc
comment on every public member against jidoka's rule that comments describe
the code. Onboarding lists each one it finds, and the repo settings keep
each one the human confirms, quoting the repo's rule, the file it is written
in and the jidoka rule it overrules. Every session in the repo opens by
saying the repo's rule wins.
_Avoid_: Override, exception, waiver

**App**:
A program or a library that a repo ships, which app checks, holdouts and
acceptance specs reach from outside. People reach a program through its
command line, API or UI; programmers reach a library through its public
API. A repo holds one or more.
_Avoid_: Project, product, target, binary

**Hand-run tests**:
A group of an app's tests that the factory never runs and only the human
does, such as window tests that take keyboard focus or scripts that drive
hardware. The repo settings list each group under `hand_run`, with the text
that leaves it out of the app's test commands, the command that runs it,
and why. Landing ends by listing every group, for the human to run before
trusting the commit.
_Avoid_: Manual tests, skipped tests, excluded tests, slow tests

**Untracer**:
The script, run by the human in a terminal, that takes tracer's files out of
one repo and first copies each original it touches to a backup under jidoka's
home. It keeps the repo's beads, glossaries and ADRs, and the lines of the
rules files that are the repo's own, with any rule of tracer's that the repo
edited kept whole.
_Avoid_: Uninstall, cleanup, migration
