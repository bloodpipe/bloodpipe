# Template for the Homebrew formula in haemodynamics/homebrew-tap. The release
# workflow (.github/workflows/release.yml) replaces each @NAME@ placeholder
# with the release's version and the SHA-256 of each release tarball, tests
# the result with `brew audit`, `brew install` and `brew test` on macOS and
# Linux, and then commits it to the tap. Do not install this file directly.
#
# Release binaries exist for macOS 15 or later on Apple silicon, and for Linux
# on x86-64 with glibc 2.34 or later and an AVX2 (x86-64-v3) CPU.
class Bloodpipe < Formula
  desc "Reports where a Spark run spent its time, offline, from its event log"
  homepage "https://github.com/haemodynamics/bloodpipe"
  version "@VERSION@"
  license "MIT"

  on_macos do
    depends_on arch: :arm64
    depends_on macos: :sequoia

    on_arm do
      url "https://github.com/haemodynamics/bloodpipe/releases/download/v#{version}/bloodpipe-#{version}-aarch64-apple-darwin.tar.gz"
      sha256 "@SHA256_AARCH64_APPLE_DARWIN@"
    end
  end

  on_linux do
    depends_on arch: :x86_64

    on_intel do
      url "https://github.com/haemodynamics/bloodpipe/releases/download/v#{version}/bloodpipe-#{version}-x86_64-unknown-linux-gnu.tar.gz"
      sha256 "@SHA256_X86_64_UNKNOWN_LINUX_GNU@"
    end
  end

  def install
    bin.install "bloodpipe"
  end

  test do
    assert_equal "bloodpipe #{version}", shell_output("#{bin}/bloodpipe --version").strip
  end
end
