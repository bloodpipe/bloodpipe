# Build Bloodpipe from source

This guide builds the `bloodpipe` binary from source on the two supported
platforms, runs its tests offline, and removes it again. It is checked: the
`build-docs` workflow (`.github/workflows/build-docs.yml`) runs every command
block marked for walkthrough on `macos-15` (Apple silicon) and `ubuntu-24.04`
(x86-64) whenever this file changes, through `tools/docs/walk.py`.

## What you need

The supported platforms are:

| Platform | Requirements |
| --- | --- |
| macOS on Apple silicon | macOS 15 or later, and Apple's command-line tools (`xcode-select --install`), which provide `clang`, `curl` and `git`. |
| Linux on x86-64 | An AVX2 CPU, `clang`, `curl`, `git` and the C library headers. On Ubuntu 24.04: `sudo apt-get install clang curl git`. |

The test suites also need Python 3.14 or later and `jq`. Blood uses the C
toolchain only to link; Bloodpipe has no other native dependency.

## Install the pinned Blood toolchain

Bloodpipe is pinned to one Blood version, recorded in [`BLOOD_VERSION`](../BLOOD_VERSION)
(0.0.26). Blood is pre-alpha, so other versions are not tested. The installer
is the official one at the commit tagged `v0.0.26`, checked against its
SHA-256 before it runs; it installs the version you name and checks that
release archive against the release's own `SHA256SUMS.txt`.

To install it, run this from the repository's root:

<!-- walk: macos linux -->
```sh
installer=$(mktemp)
curl -fsSL --proto '=https' --tlsv1.2 \
  https://raw.githubusercontent.com/anomalyco/blood/5e39bf1df33b6f948a10ad29dc8060682bf0233d/tools/install/install.sh \
  -o "$installer"
echo "274a4dcb8b763c0f565110f77aa764f26b1d46dd071cbed569ecf195ede8adb3  $installer" | shasum -a 256 -c -
sh "$installer" --version "$(tr -d '[:space:]' < BLOOD_VERSION)"
rm -f "$installer"
export PATH="$HOME/.blood/bin:$PATH"
blood --version
```

On Linux without `shasum`, use `sha256sum -c -` instead; both check the same
digest. Blood installs into `~/.blood`.

## Get the source

To clone the repository, run:

```sh
git clone https://github.com/haemodynamics/bloodpipe.git
cd bloodpipe
```

## Fetch the locked packages

Bloodpipe's dependencies outside Blood's standard library are `uint` (ADR
0002) and, from slice 002, `lz4` and `snappy` (ADR 0010): all pure Blood from
the toolchain's own repository and tag, so they add no native linkage.
`package.lock` pins each one's commit and BLAKE3 hash, and `blood pkg fetch`
refuses anything else. To fetch them, run:

<!-- walk: macos linux -->
```sh
export PATH="$HOME/.blood/bin:$PATH"
export BLOOD_TOOLCHAIN_AUTO=0
blood pkg fetch
```

`BLOOD_TOOLCHAIN_AUTO=0` stops Blood from fetching any compiler other than the
one installed.

## Build the release binary

To build the binary as the releases are built, run:

<!-- walk: macos linux -->
```sh
export PATH="$HOME/.blood/bin:$PATH"
export BLOOD_TOOLCHAIN_AUTO=0
blood --frozen build --release
./bloodpipe --version
```

`--frozen` refuses to change `package.lock`; `--release` is the optimised
build every published measurement uses. The result is one file, `bloodpipe`,
with no runtime dependency beyond the system C library:

| Platform | Linkage | Notes |
| --- | --- | --- |
| macOS | `/usr/lib/libSystem.B.dylib` only; ad-hoc signed by the linker. | Runs on macOS 15 or later (ADR 0001). |
| Linux | `libc.so.6` and `ld-linux-x86-64.so.2` only; not static. | A release build needs glibc 2.34 or later (ADR 0001, correction of 31 December 2026). |

To see the linkage yourself, run `otool -L bloodpipe` on macOS or `ldd
bloodpipe` on Linux.

### Native dependency notices

Bloodpipe ships no third-party native library and so carries no licence
notice beyond its own:

- **Toolchain and linkage (ADR 0001):** Blood 0.0.26 and the system C library
  only.
- **Numbers and reading (ADR 0002):** the `uint` package, pure Blood from the
  toolchain's own repository, under the toolchain's licence.
- **Zstandard (ADR 0003):** Bloodpipe's own decoder in Blood; no libzstd.
- **LZ4, LZF and Snappy (ADR 0010):** Bloodpipe's own framing decoders; the
  raw LZ4 and Snappy blocks go through the first-party Blood `lz4` and
  `snappy` packages, pure Blood from the toolchain's repository with
  `allow_ffi: false` and no dependencies, so they add no native linkage. LZF
  is Bloodpipe's own decoder.

## Run the tests offline

The end-to-end suites run against the binary you built. One setup step uses
the network: it creates `.venv` and installs the hash-pinned test-harness
packages. To set up and run the tests, run:

<!-- walk: macos linux -->
```sh
tests/setup.sh
export PATH="$HOME/.blood/bin:$PATH"
export BLOOD_TOOLCHAIN_AUTO=0
blood --frozen test
BLOODPIPE_OFFLINE=1 python3 -I tests/run.py
```

After `tests/setup.sh`, nothing in the test run uses the network;
`BLOODPIPE_OFFLINE=1` makes any fetch script refuse if one were called.
`tests/run.py` prints one line per suite and exits non-zero if any fails.

## Install and uninstall

To install, copy `bloodpipe` to any directory on your `PATH`, for example
`~/.local/bin`. To uninstall, delete that file. To remove the toolchain as
well, delete `~/.blood/toolchains/v0.0.26` (or all of `~/.blood` if nothing
else uses Blood).

<!-- walk: macos linux -->
```sh
mkdir -p "$HOME/.local/bin"
cp bloodpipe "$HOME/.local/bin/bloodpipe"
"$HOME/.local/bin/bloodpipe" --version
rm "$HOME/.local/bin/bloodpipe"
```
