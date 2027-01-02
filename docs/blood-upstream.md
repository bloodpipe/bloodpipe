# Blood upstream issues and the workarounds they cause

Bloodpipe works around three limitations in its pinned Blood toolchain (ADR 0001,
0.0.26). This page lists each limitation, the code and decisions that depend on
it, and how to tell whether a new Blood release fixes it. An automated check on
the coordinator's machine reads each new Blood release's notes
(`github.com/anomalyco/blood/releases`) for the keywords below and raises a
reminder when one matches.

A fix upstream does not remove a workaround on its own. To remove one, bump the
pinned toolchain under ADR 0001, confirm the fix with the test below, and
measure the memory budgets again before and after.

## The allocator keeps freed memory

**Limitation.** Freed memory is never returned to the operating system, and
`std.mem.trim_heap()` returned `false` in a release build on macOS (Blood
0.0.26). Blood grows a buffer by allocating the larger one, copying, and
freeing the smaller, since it imports no `realloc`. A buffer grown by doubling
therefore peaks at about 2.2 times its final size, and memory churn raises the
footprint permanently.

**Correction, 2 January 2027.** This section first said that Blood's own
allocator keeps the freed blocks. For large buffers, the system allocator does:
Blood 0.0.26 imports only `malloc`, `free`, `mmap` and `madvise`. On macOS the retained
memory is in libmalloc's "Malloc Large" region (`footprint --sample`), held by
its large-block cache. With that cache disabled (`MallocLargeCache=0`),
Bloodpipe's `diff` peaked within 0.3 MiB of `analyse` at 100,000 attempts
(56.9 against 56.6 MiB), where the default allocator gave 85.9 against
82.3 MiB. The cache also decides which later request a freed block serves, and
it did not serve a second input's sorter buffers from the first's (ADR 0004,
amendment of 2 January 2027). What remains Blood's is that `trim_heap()`
releases nothing. On Linux, glibc keeps freed memory below its own thresholds
in the same way; the Linux measurement is still to be made.

**Workarounds that depend on it:**

| Workaround | Where | Recorded in |
| --- | --- | --- |
| Large structures live in chunks that are never reallocated. | `shs/store/chunked.blood`. | ADR 0009, "What changed to meet the budget". |
| Hash tables are 64 shards that double independently, so a freed shard array is reused by its neighbours. | `shs/store/`. | ADR 0009. |
| The external merge opens at most 8 runs at once, and every block it reads or writes is one size (128 KiB), recycled through a pool in `Scratch`. | The 001a store: `store/spill.blood`, `store/later.blood` and `store/scratch.blood`. | ADR 0004 amendment (PR #7, merged on 1 January 2027 as `2649283`). |
| Sorter buffers are made once at full capacity and recycled through a `BufferPool` in `Scratch`, which `diff` and `check` pass from the baseline to the candidate. | `store/scratch.blood`, `store/spill.blood`, `store/later.blood` and `cli/run.blood`. | ADR 0004, amendment of 2 January 2027. |

**Test for a fix.** In a release build on macOS and Linux, free a large
buffer, call `std.mem.trim_heap()`, and check that it returns `true` and that
the process's physical footprint falls by about the buffer's size.

**Keywords:** `trim_heap`, `allocator`, `madvise`, `return memory`,
`release memory`, `freed`, `footprint`, `RSS`.

**Upstream so far:** Blood 0.0.29 (31 December 2026) notes "flushed caches in
`trim_heap` (#13300)". Tested on 1 January 2027 with 0.0.30 against 0.0.26 on
macOS arm64, release build, 512 MiB freed (a buffer grown by doubling plus
256 blocks of 1 MiB): `trim_heap()` still returns `false`, and the physical
footprint stays at its peak (774 MB) after the free and after the trim. #13300
empties the thread's buffer and slab caches before the trim and stops embedded
libraries changing glibc's `mallopt` settings; the trim itself still releases
nothing on macOS. **Not fixed.** 0.0.30's documentation still does not mention
`BLOOD_NO_RELR`, though the binary still reads it.

## `BLOOD_NO_RELR` is undocumented

**Limitation.** On Linux, Blood links with `-z pack-relative-relocs` by
default, so a default build needs glibc 2.36. The environment variable
`BLOOD_NO_RELR=1` keeps plain relocations, but Blood's documentation does not
mention it, so a release could drop it without notice.

**Workaround that depends on it:** the Linux release build sets
`BLOOD_NO_RELR=1` in `.github/workflows/release.yml`, and the release checks
fail if the binary needs a glibc newer than 2.34 or has any `RELR` entry
(ADR 0001).

**Test for a fix.** Blood documents the variable or a flag with the same
effect, or makes plain relocations the default.

**Keywords:** `RELR`, `pack-relative-relocs`, `glibc`.

## The terminal host skips a default signal that carries SA_SIGINFO

**Limitation.** Blood's terminal host (`std/rt/term_exit/`, reached through
the `terminal` and `tui` packages) installs its restore handler for SIGHUP,
SIGINT, SIGQUIT, SIGTERM and SIGTSTP in `te_scope`
(`std/rt/term_exit/signal.blood`) only when the saved disposition is SIG_DFL
and its flags lack SA_SIGINFO: `(prev_fl & TE_SA_SIGINFO) == 0 && prev_h ==
SIG_DFL`. A signal inherited as SIG_DFL with SA_SIGINFO is taken for another
program's handler and left alone, so it ends the program (or stops it, for
SIGTSTP) without restoring the terminal: raw line discipline, the alternate
screen open, and the cursor, focus, bracketed-paste and in-band resize modes
still set. SA_SIGINFO means nothing without a handler, so the host should
install whenever the handler is SIG_DFL. `execve` resets a caught signal to
SIG_DFL, and macOS keeps its flags, so any parent that once caught a signal
with SA_SIGINFO can pass this state on; Linux clears the flags on exec.

**Evidence.** On the macOS 26 CI runner (`macos-26-arm64` image, macOS
26.7.3), SIGHUP reaches the job's processes as SIG_DFL with flags `0x42`
(SA_SIGINFO and SA_RESTART); a fresh child sees the same. Run 53294156152
(`diag-sighup`, three runs) showed the explorer ending by SIGHUP without a
restore as inherited, and restoring when every disposition was reset before
exec. Run 53299625856 (`diag-sighup-2`, three runs per variant) isolated the
cause: as inherited, 0 of 3 restored; SIGHUP's flags cleared, 3 of 3; every
other setting reset (SIGINT, SIGQUIT, SIGTERM, SIGPIPE and the signal mask)
but SIGHUP as inherited, 0 of 3; SIG_DFL with SA_SIGINFO set by hand, 0 of 3.
On macOS 27.2 the same state reproduces it for all five signals.

**Workarounds that depend on it:**

| Workaround | Where | Recorded in |
| --- | --- | --- |
| Before the host starts, `tui` re-sets each of the five signals that is SIG_DFL with SA_SIGINFO to SIG_DFL with no flags, reading and writing with `std.sys.ProcSys.darwin_sigaction`, the only raw libc calls the policy admits (`TUI_PROCSYS`). Ignored signals and real handlers are left alone. macOS only. | `cli/tui.blood`, `clear_inherited_siginfo`; `tests/policy/test_serve_policy.py`. | ADR 0014, "Widening, 2 January 2027". |
| The PTY test leader starts the explorer with SIGHUP, SIGINT, SIGQUIT, SIGTERM, SIGPIPE and SIGXFSZ freshly defaulted, as a terminal's shell does, unless a session asks otherwise. | `tests/tui/leader.py`. | Commit `9ffe842` (PR #17). |

**Test for a fix.** `siginfo_product` in `tests/tui/test_session.py`: the
leader passes all five signals on as SIG_DFL with SA_SIGINFO, and the check
requires the terminal restored on SIGHUP, SIGINT, SIGQUIT and SIGTERM and
while stopped on SIGTSTP. Remove `clear_inherited_siginfo` and run it on
macOS: if it passes, the host is fixed, and the function, its FFI lines and
this entry go. `sighup_siginfo_inherited` tests the leader's own reset.

**Keywords:** `SA_SIGINFO`, `SIGHUP`, `terminal restore`, `te_scope`,
`signal disposition`, `sigaction`, `term_exit`.

**Upstream so far:** 0.0.29 and 0.0.30 change the restore path (#13548:
restore budget, `EINTR` and `errno` handling); neither changes `te_scope`'s
condition. **Not fixed.** To report upstream: the symptom, the condition
above, the evidence, and a reproduction (start any `terminal` host program
with SIGHUP set to SIG_DFL with SA_SIGINFO and send SIGHUP).

