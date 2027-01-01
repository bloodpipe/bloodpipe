# 0001: Pin the Blood toolchain and the CI targets

- **Status:** accepted at the M0 close-out, 30 December 2026.
- **Date:** 2026-12-30.
- **Brief:** section 9 ("M0 decisions and exit conditions", item 1) and section 18 (T01).

## Context

Brief section 9 requires an exact, tested compiler and package set, builds on
Apple Silicon macOS and Linux x86-64, and a record of the compiler release,
package lock, build command, target versions, native linkage, and
reproducibility steps for each platform. T01 adds a minimal `bloodpipe` binary
(`--version`, `--help`), a file-to-summary spike under `spikes/file-summary/`,
and CI for both targets.

## Decision

1. Pin Blood **0.0.26**, the latest release. The tag `v0.0.26` of
   `anomalyco/blood` is commit `5e39bf1df33b6f948a10ad29dc8060682bf0233d`
   (checked with `git ls-remote`).
   - `BLOOD_VERSION` holds `0.0.26`.
   - Each `package.blood` sets `toolchain: "0.0.26"`, so `blood` refuses to
     run under another compiler.
   - CI sets `BLOOD_TOOLCHAIN_AUTO=0`, so `blood` never downloads a
     different compiler.
2. Pin the package set with `package.lock`. The root package and
   `spikes/file-summary` have no dependencies, and `blood pkg lock` writes
   `Lock { deps: [] }` for both. Every CI command runs with `--frozen`.
3. Limit host access with `caps`: the root package gets `[.Env, .Stdio]`
   (arguments and output only), and the spike gets `[.Env, .Fs, .Stdio]`.
4. CI targets `macos-15` (arm64) and `ubuntu-24.04` (x86-64). Both install
   Blood with the official installer, fetched from the commit tagged `v0.0.26`
   and checked against a pinned SHA-256 before it runs.
5. Build Linux binaries for Blood's default CPU level, x86-64-v3 (AVX2), until
   the CI run on real hardware shows otherwise. `BLOOD_CPU=x86-64-v2` or
   `generic` is the fallback if that level turns out to be unsound (see
   [Evidence](#linux-x86-64)).
6. Until slice 001 implements a command, `analyse`, `diff`, `check`, and
   `tui` exit **1** with `bloodpipe: '<command>' is not yet implemented`.
   Unknown commands and flags, and extra arguments after `--version` or
   `--help`, exit **2**. Running with no arguments prints the help to stderr
   and exits 2. A failed write to stdout, including a broken pipe, exits 1.

   **Note, 30 December 2026:** slice 001a (`specs/001-analyse-plain-log/`)
   implements `analyse` and replaces the placeholder exit 1 for the commands
   this build lacks with exit **2** and the message `bloodpipe: '<command>' is
   not available in this build.`, for `api`, `serve`, `diff`, `check` and
   `tui` (spec CLI-04). Exit 1 now means only an internal or output failure.

## Evidence

### Build commands

To check and build each package, run these commands from its directory:

```sh
export PATH="$HOME/.blood/bin:$PATH"
blood --frozen check
blood --frozen lint
blood --frozen test
blood --frozen build    # writes ./bloodpipe or ./spike_file_summary
```

### Per-platform record

The table records the toolchain, linkage, size, and reproducibility on each target:

| Item | macOS arm64 | Linux x86-64 |
| --- | --- | --- |
| Host | MacBook (Apple silicon), macOS 27.2.1 (26B131). | `ubuntu:24.04` (Ubuntu 24.04.5 LTS) `linux/amd64` container, index digest `sha256:541f4bc68ba6724c7bbf055e3f8e9fd1be134f690a5521a22e7904249ed82f09` (amd64 manifest `sha256:2cdbdced…e246a`), emulated on Apple silicon. |
| Compiler | `blood 0.0.26 (#26b18274, store vintage #33f2e756)`. | `blood 0.0.26 (#9278c48e, store vintage #33f2e756)`. The `#` hash identifies the per-platform build; both come from tag commit `5e39bf1d`. |
| C toolchain | Apple clang 21.0.0. | Ubuntu clang 18.1.3, glibc 2.39. |
| Install | Official installer into `~/.blood`. | The installer's smoke run fails under emulation (see [Linux x86-64](#linux-x86-64)), so the same release archive was installed after checking it against `SHA256SUMS.txt`. |
| Package lock | `Lock { deps: [] }`. | Same. |
| Target OS | Mach-O arm64, `LC_BUILD_VERSION` minos 15.0. | ELF x86-64 PIE. Recorded as needing glibc 2.34 or later (highest symbol `GLIBC_2.34`); see the [correction of 31 December 2026](#correction-31-december-2026-the-linux-glibc-floor): a default build needs 2.36, and release builds keep 2.34. |
| Native linkage | `/usr/lib/libSystem.B.dylib` only (`otool -L`). Ad-hoc, linker-signed. | `libc.so.6` and `ld-linux-x86-64.so.2` only (`ldd`, `readelf -d`). Not static. |
| `bloodpipe` size | 202,838 bytes. | 235,864 bytes (x86-64-v3); 166,232 bytes (`generic`). |
| Spike size | 202,943 bytes. | 248,224 bytes (x86-64-v3); 174,496 bytes (`generic`). |
| Clean rebuild | Identical bytes from two fresh stores (`--db`) when the output file name is the same: `bloodpipe` `fccde95e…92be`, spike `bda12104…dbf2`. | Identical bytes from two fresh stores: `bloodpipe` v3 `2982a59b…7948`, `generic` `a9988327…7ea4`; spike v3 `a2480dae…19c8`, `generic` `e4d353cd…6144`. |
| check, lint | Pass for both packages. | Pass for both packages. |
| `blood test` | 5 of 5 (root) and 11 of 11 (spike). | See [Linux x86-64](#linux-x86-64). |

**The macOS ad-hoc signature embeds the output file name.** Building to
`bloodpipe-1` and `bloodpipe-2` gives different bytes; building to the same
name in different directories gives identical bytes. To reproduce a macOS
binary, build to the same file name.

### Linux x86-64

This Mac's Docker engine (Colima, `vz`, Rosetta off) runs `linux/amd64`
through binfmt QEMU 7.0. QEMU 7.0 has no AVX2, and the `blood` compiler
requires x86-64-v3. The official installer stops at its smoke run with
`blood-install: staged blood binary failed to run --version (exit 127;
incompatible CPU/libc or corrupt archive): …/blood: CPU ISA level is lower
than required`. To get past this, the compiler ran under a newer user-mode
QEMU (`qemu-x86_64 -cpu max`, versions 8.2.2 and 10.0.13), which emulates
AVX2.

Under that emulation, `blood check` and `blood lint` pass. `blood test` fails
only for native code built for the default x86-64-v3 level. The table shows
the `blood test` results for each package and build mode under QEMU 10.0:

| Package | Native, x86-64-v3 | `--engine vm` | `BLOOD_CPU=x86-64-v2` | `BLOOD_CPU=generic` |
| --- | --- | --- | --- | --- |
| root | 2 of 5 pass. | 5 of 5. | 5 of 5. | 5 of 5. |
| `spikes/file-summary` | 2 of 11 pass. | 9 of 9 (2 refused: host effects need native). | 11 of 11. | 11 of 11. |
| `spikes/zstd` (T03) | 1 of 6 pass. | All 6 refused (host effects need native). | 6 of 6. | 6 of 6. |
| `spikes/reader` (T02) | 14 of 46 pass. | 43 of 44 (2 refused). | 46 of 46. | 46 of 46. |

The v3 failures are runtime traps that do not fit the code they occur in:
`double_free` in `std.rt` (root), `arena_out_of_memory` (zstd), and
`bounds_check` and `integer_overflow` (reader). They appear under both QEMU
8.2 and QEMU 10.0. The same tests pass with only the CPU level changed. The
built v3 binaries still give correct output on the smoke inputs: `--version`,
exit 2 for an unknown command, and the spike's counts matching `awk`, `wc`,
and `grep`.

The likeliest cause is QEMU's AVX2 or BMI emulation, not the Blood compiler.
On real `ubuntu-24.04` x86-64 runners, the same compiler passes all 1,616
native tests of another Blood project (Blood Meridian CI run `52587837299`,
2026-12-29). This is not proved for Bloodpipe's own code. **The first
`ubuntu-24.04` CI run of this repository is the deciding evidence.** If it
shows v3-only failures, set `BLOOD_CPU=x86-64-v2` for Linux builds and report
the defect upstream.

### File-to-summary spike

`spikes/file-summary` checks that the file is regular (`fstat` on the open
descriptor) and then reads it with `Fs.read_some` into one 64 KiB `Bytes`
buffer that it clears and reuses. A Knuth-Morris-Pratt matcher finds
`"Event":` across chunk boundaries. The program prints
`{"lines":N,"bytes":N,"event_lines":N}`. A final line without a newline
still counts as a line. Unit tests feed every possible chunk split.

The program's output was checked against `awk 'END{print NR}'`, `wc -c`, and
`grep -c -F '"Event":'`. On macOS (release build, `/usr/bin/time -l`), it
gave these results:

| Input | Result | Time | Max resident set |
| --- | --- | --- | --- |
| 231.5 MB, 4,000,001 mixed lines (CRLF, blank, near misses, no final LF). | Matches the oracle. | 1.44 s. | 1.98 MB. |
| 209.7 MB with one 200 MiB line. | Matches the oracle. | 1.12 s. | 1.98 MB. |

Memory stays the same however long the file or line, which shows reading is
bounded. A missing path, a directory, or `/dev/null` exits 3, and bad usage
exits 2.

### CI

`.github/workflows/ci.yml` makes these choices:

- It sets top-level `permissions: {}` and gives the job only
  `contents: read`.
- Checkout uses `persist-credentials: false`.
- Actions are pinned to full commit SHAs, each checked with `git ls-remote`:
  `actions/checkout` v7.0.1 is `3d3c42e5aac5ba805825da76410c181273ba90b1`,
  and `actions/cache` v6.1.0 is `55cc8345863c7cc4c66a329aec7e433d2d1c52a9`.
  Both are lightweight tags, so the tag SHA is the commit.
- The installer is fetched from the v0.0.26 commit URL and checked against
  SHA-256 `274a4dcb…adb3` before it runs. The current installer at
  `blood-lang.org/install.sh` has a different hash (`29e42b57…6251`), so the
  workflow does not use it.
- It runs `check`, `lint`, `test`, and `build` for each directory in
  `PACKAGES` (the root package and `spikes/file-summary`).
- actionlint 1.7.12 reports no findings. shellcheck was not installed, so
  actionlint did not check the shell scripts.

### Linux on real hardware

CI run 52698410207 on GitHub's `ubuntu-24.04` (x86-64) passed every test at
the default x86-64-v3 level: root 5 of 5, `spikes/file-summary` 11 of 11,
`spikes/reader` 46 of 46 and `spikes/zstd` 6 of 6. The local failures were
caused by QEMU emulation, not the compiler, so Linux builds keep the default
CPU level.

### Correction, 31 December 2026: the Linux glibc floor

The 2.34 floor in the table above was measured from symbol versions only (the
highest `GLIBC_x.y` on a dynamic symbol). That check misses the ABI markers in
the version-needs table (`.gnu.version_r`), which the dynamic loader also
enforces. On Linux, Blood 0.0.26 links with `-z pack-relative-relocs` by
default, so a default build carries `DT_RELR` relocations and needs
`GLIBC_ABI_DT_RELR`, which glibc added in 2.36. The real floor of a default
Linux build is therefore **glibc 2.36**, not 2.34.

The release workflow's dry run (run 52940682285) found this: the tarball built
on `ubuntu-24.04` failed in a stock `ubuntu:22.04` container (glibc 2.35) with
``version `GLIBC_ABI_DT_RELR' not found``. `readelf -V` on the same tarball
lists `GLIBC_ABI_DT_RELR` beside `GLIBC_2.2.5` to `GLIBC_2.34`, and
`readelf -d` shows `RELR` entries.

Release builds now set `BLOOD_NO_RELR=1` on Linux, which makes Blood link
plain relocations, so the published floor stays at **glibc 2.34**. In run
52944826708 the Linux release build with `BLOOD_NO_RELR=1` needed only
`GLIBC_2.2.5` to `GLIBC_2.34`, had no `RELR` entries and passed all 17
end-to-end suites. `BLOOD_NO_RELR` is not in Blood's documentation, so
`.github/workflows/release.yml` does not rely on it silently. The build job
reads every glibc version in the version-needs table and fails on any above
2.34, on any `GLIBC_ABI_*` marker, and on any `RELR` entry. Then the
`ubuntu:22.04` job runs the same tarball that is attested and published.

A Linux binary built from source with plain `blood build` on a glibc 2.36 or
later host, such as `ubuntu-24.04`, still needs glibc 2.36 wherever it runs.
Building from source on an older host has not been tested.

### Note, 31 December 2026: macOS release builds on macos-26

GitHub's `macos-15` Apple silicon pool repeatedly failed to assign a runner to
the release workflow's build, and `macos-14` is no longer offered. Release
builds of the macOS binary therefore run on `macos-26` (macOS 26, Xcode 26.6).
Blood 0.0.26 passes `-mmacosx-version-min=15.0` (target
`arm64-apple-macosx15.0`) itself, so the deployment target stays **macOS
15.0**; only the SDK changes, from the macOS 15 SDK of Xcode 16.4 to SDK 26.x.
A local build on macOS 27 already shows the same pair: `LC_BUILD_VERSION`
minos 15.0, SDK 26.5.

A newer SDK can introduce a dependency on something added after macOS 15,
which only fails when the binary loads on macOS 15. The release build logs the
minos and SDK from `otool -l` and fails unless minos is 15.0, and a clean
`macos-15` runner runs the published tarball through the full end-to-end
suites as a hard gate before anything is attested or published. That job is
the only proof of the macOS 15.0 minimum; a second clean verify runs on
`macos-26`.

### Note, 31 December 2026: dry-run attestations are not release attestations

The release workflow's dry runs attest their files so that the attestation
path stays tested, and for a public repository those attestations are
permanent and public in the Sigstore transparency log. Until this note, dry
runs named their files exactly like a release, `bloodpipe-0.1.0-<target>.tar.gz`,
and `install.sh` checked only the repository and the signing workflow. Anyone
running `gh attestation verify` on a dry-run tarball therefore saw it attested
by this repository's release workflow, although it was never released. Runs
52940682285 to 52961009434 left such attestations for `0.1.0` files built from
`refs/heads/main`.

Both ends are now fixed:

- `install.sh` passes `--source-ref refs/tags/v<version>` and
  `--signer-workflow` to `gh attestation verify`, so only an attestation made
  while the release workflow ran on that version's tag passes. The README's
  manual check uses the same options.
- Dry runs name their files `bloodpipe-<version>-dryrun.<run id>-<target>.tar.gz`
  and keep attesting them. Only a publishing run on a tag produces
  release-named files, and the publish job refuses anything else.

The attest job tests the check on every run: it serves its own files on
loopback and runs `install.sh --require-attestation`, which must refuse a dry
run's branch attestation and accept a release's tag attestation. The `0.1.0`
dry-run attestations already published cannot be withdrawn; with the tag check
they no longer pass `install.sh` or the documented manual check, but a bare
`gh attestation verify --repo haemodynamics/bloodpipe` still accepts them.

**Owner decision, 31 December 2026: 0.1.0 is never released.** So that no
released file shares a name with those attestations, the first release is
**0.1.1**. The release workflow's preflight refuses a `v0.1.0` tag outright,
and refuses to publish while `package.blood` and `main.blood` still say
`0.1.0`. `CHANGELOG.md` records the skip.

The source version itself moves to 0.1.1 as a step of release preparation,
after slices 001b and 002 merge, not now. `0.1.0` appears as the tool version
in 107 files on `main`: `main.blood`, `package.blood`, the reference reducer
(`oracle/reduce.py`, `oracle/check.py`), every oracle expectation, the contract
examples, the schema fixtures and two tests. Branch `002-rolling` edits 45 of
those files, mostly on the same lines as its schema 1.2 change, and adds 14
more; `001b-api` edits 3. A bump today would conflict with both branches,
whereas one mechanical replacement after they merge does not. Until then, dry
runs from `main` name their files `bloodpipe-0.1.0-dryrun.<run id>-<target>`,
which never matches a release name, and the preflight check stops any
release that would carry 0.1.0.

### Note, 31 December 2026: Homebrew tap access by deploy key

The release workflow updates `haemodynamics/homebrew-tap` over SSH with a
read-write ed25519 deploy key on that repository only, titled "bloodpipe
release workflow", whose private key is the Actions secret
`HOMEBREW_TAP_DEPLOY_KEY` in `haemodynamics/bloodpipe`. The owner chose it over
a fine-grained token because it reaches one repository and nothing else.

The key goes to `ssh-agent` on standard input in the two jobs that need it
and is never written to a file. `github.com`'s Ed25519 host key is pinned in
the workflow from GitHub's published known_hosts entry, and the job checks it
against the documented fingerprint
`SHA256:+DiY3wvvV6TuJJhbpZisF/zLDA0zPMSvHdkr4UvCOqU`, so nothing is trusted on
first use. If GitHub rotates that key, update `GITHUB_HOST_KEY` and
`GITHUB_HOST_KEY_SHA256` together.

Every run, dry runs included, proves both directions before anything is
published, and publishing waits for it. It reads the tap with
`git ls-remote`. Then it pushes a throwaway branch,
`ci-access-check-<run id>`, holding one empty commit on top of `main`, and
deletes it in the same step; a shell trap deletes it whatever fails in
between, and the job checks that the branch is gone and `main` did not move.
Only a publishing run pushes to `main`. Without the secret, both tap jobs post
a notice and succeed.

The tap's `main` had no branch protection and no rulesets. It now has one
repository ruleset, "main: no force-push or deletion" (rules `deletion` and
`non_fast_forward` on the default branch, no bypass actors). The release's
fast-forward push is unaffected, but a leaked or misused deploy key can no
longer rewrite or delete the tap's history. Pull requests and status checks
are deliberately not required, because either would refuse the deploy key's
direct push. Other branches, including the access-check branch, carry no
rules.

### Note, 1 January 2027: release builds use full link-time optimisation

Release builds run `blood --frozen build --release --lto full` on both targets
(owner decision for release 0.1.1). On PR #6's code, full LTO cut `api`'s
cycles by 13 to 17% and `analyse`'s and `diff`'s by 5 to 6%, with
byte-identical answers and the same memory; for example, `api` on the n100k
Q04 query fell from 9.645 to 8.370 billion cycles, with resident memory about
51 MiB either way (macOS, `tests/.out/pgo/` in the `api-speedup` worktree).
Profile-guided optimisation is not used.

On Linux, Blood needs `ld.lld` for LTO, from the same LLVM as the `clang` that
produces the bitcode. The `ubuntu-24.04` image installs `lld-18` alongside its
default Clang 18.1.3, so the release workflow sets
`BLOOD_LLVM_BIN=/usr/lib/llvm-18/bin` and fails unless that directory's
`ld.lld` reports LLD 18.1.3 and the default `clang` is 18.1.3. lld 18.1.3 is
therefore a recorded build input: an image change fails the build rather than
silently changing the linker. On macOS, Apple's linker performs the LTO with
Xcode's toolchain (Apple clang 21.0.0 on `macos-26`).

Every check above holds under LTO. In release dry run 53116528970 (branch
`release-lto`):

| Check | macOS arm64 | Linux x86-64 |
| --- | --- | --- |
| Reproducible rebuild | A second build from a fresh store (`--db`), to the same file name in another directory, is byte-identical: `95995426…754e`. | Byte-identical: `9acc5234…81df`, with `BLOOD_NO_RELR=1`. |
| Across runs | Run 53114623404, on another runner with the same product code, built the same bytes. | The same. |
| Target OS | `LC_BUILD_VERSION` minos 15.0, SDK 26.5. | glibc versions needed `GLIBC_2.2.5` to `GLIBC_2.34`; no `GLIBC_ABI_DT_RELR`, no `RELR` entries. |
| Native linkage | `/usr/lib/libSystem.B.dylib` only. | `libc.so.6` only. |
| Size | 2,037,478 bytes, against 2,010,214 without LTO (CI run 53073539422 on `16942da`, same product code). | 2,375,216 bytes, against 2,167,496 without LTO; `GLIBC_2.17` is no longer needed. |
| On the packaged tarball | The full suite on clean `macos-15` (three shards) and smoke checks on `macos-26`. | The full suite on clean `ubuntu-24.04` (two shards) and smoke checks in stock `ubuntu:22.04` (glibc 2.35). |

The reproducibility check is now a permanent gate in the release workflow's
build job, not a one-off measurement.

## Consequences

- A compiler upgrade means changing `BLOOD_VERSION`, every
  `toolchain:` field, the installer URL and hash in CI, and running
  `blood pkg update`. That keeps upgrades deliberate.
- macOS binaries need macOS 15 or later. Linux release binaries need glibc
  2.34 or later because they are built with `BLOOD_NO_RELR=1`; a default
  Linux build needs glibc 2.36 (see the correction above). The x86-64-v3
  build also needs an AVX2 CPU, unless decision 5 falls back to v2. Both binaries link only the system C library, so there
  are no third-party native libraries to license yet.
- Local Linux x86-64 testing on Apple silicon cannot test v3 code. Use the
  `--engine vm`, `BLOOD_CPU=x86-64-v2`, or CI results, and do not trust
  emulated v3 test failures.
- `spikes/zstd` has no `package.lock` (`blood pkg fetch` reports "manifest
  missing: package.lock"). Before it joins CI, it needs one.
