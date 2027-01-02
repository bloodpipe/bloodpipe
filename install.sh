#!/bin/sh
# Installs a Bloodpipe release binary from GitHub Releases.
#
#   curl -fsSL https://raw.githubusercontent.com/haemodynamics/bloodpipe/main/install.sh | sh
#   curl -fsSL https://raw.githubusercontent.com/haemodynamics/bloodpipe/main/install.sh | sh -s -- --version 0.2.1 --prefix ~/bin
#
# It picks the tarball for this machine, verifies it against the release's
# SHA256SUMS, verifies its build provenance attestation when the GitHub CLI
# (gh) is installed and signed in, requiring that the release workflow signed
# it on tag v<version>, and copies the one binary into the prefix.
# It never uses sudo. Run `sh install.sh --help` for the options.
#
# BLOODPIPE_INSTALL_BASE_URL replaces the GitHub Releases address. It exists
# only so the tests can serve a release from a local directory; it accepts
# https://, or http:// on 127.0.0.1 or localhost.

set -eu

REPO=haemodynamics/bloodpipe
RELEASES="https://github.com/$REPO/releases"
SIGNER_WORKFLOW="$REPO/.github/workflows/release.yml"

usage() {
	cat <<'EOF'
Usage: install.sh [--version X.Y.Z] [--prefix DIR] [--require-attestation | --no-verify-attestation]

Installs the bloodpipe binary from a GitHub Release, after verifying it.

Options:
  --version X.Y.Z            Install this release (default: the latest).
  --prefix DIR               Install into DIR (default: ~/.local/bin).
  --require-attestation      Fail unless gh verifies the build attestation.
  --no-verify-attestation    Skip the attestation check; the checksum is still verified.
  -h, --help                 Show this help.

Supported: macOS 15 or later on Apple silicon; Linux on x86-64 with glibc 2.34
or later and an AVX2 (x86-64-v3) CPU. Elsewhere, build from source:
https://github.com/haemodynamics/bloodpipe#install
EOF
}

say() { printf 'bloodpipe-install: %s\n' "$*"; }
die() {
	printf 'bloodpipe-install: error: %s\n' "$*" >&2
	exit 1
}
usage_error() {
	printf 'bloodpipe-install: %s\n' "$*" >&2
	usage >&2
	exit 2
}

version=""
prefix="${HOME:?HOME is not set}/.local/bin"
attestation=auto

while [ "$#" -gt 0 ]; do
	case "$1" in
	--version)
		[ "$#" -ge 2 ] || usage_error "--version needs a value"
		version=$2
		shift 2
		;;
	--version=*)
		version=${1#--version=}
		shift
		;;
	--prefix)
		[ "$#" -ge 2 ] || usage_error "--prefix needs a value"
		prefix=$2
		shift 2
		;;
	--prefix=*)
		prefix=${1#--prefix=}
		shift
		;;
	--require-attestation)
		attestation=require
		shift
		;;
	--no-verify-attestation)
		attestation=skip
		shift
		;;
	-h | --help)
		usage
		exit 0
		;;
	*) usage_error "unknown option: $1" ;;
	esac
done

version=${version#v}
if [ -n "$version" ]; then
	case "$version" in
	[0-9]*.[0-9]*.[0-9]*) ;;
	*) usage_error "--version wants X.Y.Z, not '$version'" ;;
	esac
	case "$version" in
	*[!0-9A-Za-z.-]*) usage_error "--version wants X.Y.Z, not '$version'" ;;
	esac
fi
[ -n "$prefix" ] || usage_error "--prefix is empty"

# Where the release files come from, and which protocols curl or wget may use.
base=$RELEASES
proto='=https'
if [ -n "${BLOODPIPE_INSTALL_BASE_URL:-}" ]; then
	base=${BLOODPIPE_INSTALL_BASE_URL%/}
	case "$base" in
	https://*) ;;
	http://127.0.0.1:* | http://127.0.0.1/* | http://localhost:* | http://localhost/*) proto='=http,https' ;;
	*) die "BLOODPIPE_INSTALL_BASE_URL must be https://, or http:// on 127.0.0.1 or localhost" ;;
	esac
	say "warning: using the test base URL $base instead of GitHub Releases"
fi

# Pick the target triple, or refuse with the reason.
os=$(uname -s)
arch=$(uname -m)
case "$os" in
Darwin)
	# A shell under Rosetta reports x86_64 on Apple silicon.
	if [ "$arch" = x86_64 ] && [ "$(sysctl -n sysctl.proc_translated 2>/dev/null || echo 0)" = 1 ]; then
		arch=arm64
	fi
	[ "$arch" = arm64 ] || die "Bloodpipe's macOS build is for Apple silicon (arm64), and this Mac is $arch. To build from source, see https://github.com/$REPO#install"
	macos=$(sw_vers -productVersion)
	[ "${macos%%.*}" -ge 15 ] 2>/dev/null || die "Bloodpipe needs macOS 15 or later, and this Mac runs macOS $macos."
	target=aarch64-apple-darwin
	;;
Linux)
	case "$arch" in
	x86_64 | amd64) ;;
	*) die "Bloodpipe's Linux build is for x86-64, and this machine is $arch. To build from source, see https://github.com/$REPO#install" ;;
	esac
	glibc=$(getconf GNU_LIBC_VERSION 2>/dev/null) || glibc=""
	case "$glibc" in
	"glibc "[0-9]*.[0-9]*) glibc=${glibc#glibc } ;;
	*) die "Bloodpipe needs glibc 2.34 or later, and this system's C library is not glibc (musl, as on Alpine, is not supported)." ;;
	esac
	gmajor=${glibc%%.*}
	gminor=${glibc#*.}
	gminor=${gminor%%.*}
	if [ "$gmajor" -lt 2 ] || { [ "$gmajor" -eq 2 ] && [ "$gminor" -lt 34 ]; }; then
		die "Bloodpipe needs glibc 2.34 or later, and this system has glibc $glibc."
	fi
	if [ -r /proc/cpuinfo ]; then
		for flag in avx2 bmi1 bmi2 f16c fma movbe; do
			grep -qw "$flag" /proc/cpuinfo || die "Bloodpipe's Linux build needs an x86-64-v3 CPU (AVX2), and this CPU lacks $flag."
		done
	fi
	target=x86_64-unknown-linux-gnu
	;;
*) die "there is no Bloodpipe build for $os; release builds exist for macOS on Apple silicon and Linux on x86-64. To build from source, see https://github.com/$REPO#install" ;;
esac

# Download tools.
if command -v curl >/dev/null 2>&1; then
	fetch() { curl --fail --silent --show-error --location --proto "$proto" --proto-redir "$proto" --tlsv1.2 --retry 3 --output "$2" "$1"; }
elif command -v wget >/dev/null 2>&1; then
	if [ "$proto" = '=https' ]; then
		fetch() { wget --quiet --https-only --secure-protocol=TLSv1_2 --tries=3 --output-document="$2" "$1"; }
	else
		fetch() { wget --quiet --tries=3 --output-document="$2" "$1"; }
	fi
else
	die "this script needs curl or wget to download the release."
fi

if command -v sha256sum >/dev/null 2>&1; then
	sha256() { sha256sum "$1" | awk '{print $1}'; }
elif command -v shasum >/dev/null 2>&1; then
	sha256() { shasum -a 256 "$1" | awk '{print $1}'; }
else
	die "this script needs sha256sum or shasum to verify the download."
fi

tmp=$(mktemp -d 2>/dev/null || mktemp -d -t bloodpipe-install)
if [ -z "$tmp" ] || [ ! -d "$tmp" ]; then die "could not create a temporary directory."; fi
trap 'rm -rf "$tmp"' EXIT
trap 'exit 130' INT
trap 'exit 143' TERM

# SHA256SUMS names each tarball; for the latest release it also gives the
# version, so the script needs no API call.
if [ -n "$version" ]; then
	fetch "$base/download/v$version/SHA256SUMS" "$tmp/SHA256SUMS" || die "could not download SHA256SUMS for v$version from $base; check the version exists and you are online."
else
	fetch "$base/latest/download/SHA256SUMS" "$tmp/SHA256SUMS" || die "could not download the latest release's SHA256SUMS from $base; check you are online."
	name=$(awk -v t="$target" '{ n = $2; sub(/^\*/, "", n) } n ~ ("^bloodpipe-[0-9][0-9A-Za-z.-]*-" t "\\.tar\\.gz$") { print n; exit }' "$tmp/SHA256SUMS")
	[ -n "$name" ] || die "the latest release has no tarball for $target."
	version=${name#bloodpipe-}
	version=${version%-"$target".tar.gz}
fi

file="bloodpipe-$version-$target.tar.gz"
want=$(awk -v f="$file" '{ n = $2; sub(/^\*/, "", n) } n == f { print $1; exit }' "$tmp/SHA256SUMS")
case "$want" in
[0-9a-f]*) [ "${#want}" -eq 64 ] || die "SHA256SUMS has a malformed entry for $file." ;;
*) die "release v$version has no tarball for $target." ;;
esac

say "downloading Bloodpipe $version for $target"
fetch "$base/download/v$version/$file" "$tmp/$file" || die "could not download $file from $base."

got=$(sha256 "$tmp/$file")
[ "$got" = "$want" ] || die "checksum mismatch for $file: expected $want, got $got. Nothing was installed."
say "verified the SHA-256 checksum"

case "$attestation" in
skip) say "skipped the attestation check (--no-verify-attestation)" ;;
*)
	if command -v gh >/dev/null 2>&1 && gh auth status >/dev/null 2>&1; then
		# The release workflow must have signed it while running on tag
		# v<version>. A dry run's attestation comes from a branch, so it never
		# passes for a release (ADR 0001).
		gh attestation verify "$tmp/$file" --repo "$REPO" --signer-workflow "$SIGNER_WORKFLOW" \
			--source-ref "refs/tags/v$version" >/dev/null 2>"$tmp/gh.err" || {
			cat "$tmp/gh.err" >&2
			die "gh could not verify the build attestation of $file. Nothing was installed."
		}
		say "verified the build provenance attestation with gh (signed on tag v$version)"
	elif [ "$attestation" = require ]; then
		die "--require-attestation needs the GitHub CLI (gh), installed and signed in with 'gh auth login'."
	else
		say "skipped the attestation check: gh is not installed or not signed in (the checksum was verified)"
	fi
	;;
esac

mkdir -p "$tmp/x"
tar -xzf "$tmp/$file" -C "$tmp/x" || die "could not unpack $file."
bin="$tmp/x/bloodpipe-$version-$target/bloodpipe"
[ -f "$bin" ] || die "$file does not hold bloodpipe-$version-$target/bloodpipe."

mkdir -p "$prefix" 2>/dev/null || die "could not create $prefix; choose another --prefix."
prefix=$(cd "$prefix" && pwd) || die "could not enter $prefix."
[ -w "$prefix" ] || die "cannot write to $prefix; choose a directory you own with --prefix."

# Copy beside the destination, then rename, so a running copy is never torn.
staged="$prefix/.bloodpipe.install.$$"
cp "$bin" "$staged" || die "could not write to $prefix."
chmod 755 "$staged"
mv -f "$staged" "$prefix/bloodpipe" || {
	rm -f "$staged"
	die "could not install $prefix/bloodpipe."
}
installed=$("$prefix/bloodpipe" --version) || die "$prefix/bloodpipe was installed but does not run."

say "installed $installed to $prefix/bloodpipe"
case ":$PATH:" in
*":$prefix:"*) ;;
*)
	echo
	echo "$prefix is not on your PATH. To add it, put this line in your shell's"
	echo "start-up file (~/.zshrc for zsh, ~/.bashrc for bash), then open a new shell:"
	echo
	echo "  export PATH=\"$prefix:\$PATH\""
	;;
esac
echo
echo "To uninstall, run:"
echo
echo "  rm \"$prefix/bloodpipe\""
