/**
 * A list entry that says what may follow its command's words: `nothing`, only
 * paths, or any words but the options it refuses, long or short. The built-in
 * list's entries for one stage take this shape, because a bare prefix such as
 * `git rebase` would also allow `--exec`, and so does `git grep`, which would
 * also allow `-O`.
 */
export type Grant = (
  | { command: string; then: 'nothing' | 'paths' }
  | { command: string; then: 'words'; refusing: string[] }
) & { holding?: Holding }

/**
 * A file of the lap's worktree, by its path from the worktree, and the epic
 * branch whose copy of it the worktree's must be. An entry that carries one
 * holds only while the worktree's file, hashed with no filter, is the blob the
 * branch holds at that path at that moment, because the list is read when the
 * lap starts and the worker can edit the file, or the branch can change it,
 * after that.
 */
export type Holding = { branch: string; path: string }

/** A command a lap worker may run: text allows the command's words with any words after them. */
export type ListEntry = string | Grant

/**
 * What the lap mod keeps about one worker, under the worker's agent id: its
 * kind, the worktree it works in, and the commands it may run there. A `lap`
 * worker builds, merges or checks the diff of a task and can park it with a
 * question. A `check` worker is a validation or app check worker: it belongs
 * to no task, it reports a verdict for each holdout, and it also runs the
 * launcher on the holdouts script. `slotVariables` holds the names a lap
 * worker may set in front of a listed command; a check worker has none, and
 * neither has a lap worker whose names could not be read. `barred` holds the
 * repo-relative folders the worker may not write in, the acceptance folders
 * for every lap worker but the spec task's; it is null when the folders could
 * not be established, and the worker then writes nothing.
 */
export type LapWorker = {
  kind: 'lap' | 'check'
  worktree: string
  commands: ListEntry[]
  slotVariables: string[]
  barred: string[] | null
}

/**
 * The lap whose worker is starting. It is held from before the spawn runs
 * until the worker's agent id is known, so the first call of an agent that
 * has no record yet is decided by this lap; `lap` is null when no spawn is
 * under way.
 */
export type StartingLap = { lap: LapWorker | null }

declare module 'claude-code' {
  interface PluginState {
    jidoka: { laps: StateFamily<LapWorker>; starting: StateFamily<StartingLap> }
  }
}
