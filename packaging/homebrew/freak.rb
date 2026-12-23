class Freak < Formula
  desc "FREAK programming language compiler and package manager"
  homepage "https://github.com/FREAK-lang-dev/Freak-lang"
  version "0.16.1"
  license "MIT"

  depends_on "llvm"

  on_macos do
    on_arm do
      url "https://github.com/FREAK-lang-dev/Freak-lang/releases/download/v#{version}/freak-macos-arm64.tar.gz"
      sha256 "HOMEBREW_SHA256_MACOS_ARM64_PLACEHOLDER"
    end
    # Note: no macOS x64 release — only arm64 (Apple Silicon) is supported.
  end

  on_linux do
    on_arm do
      url "https://github.com/FREAK-lang-dev/Freak-lang/releases/download/v#{version}/freak-linux-arm64.tar.gz"
      sha256 "HOMEBREW_SHA256_LINUX_ARM64_PLACEHOLDER"
    end

    on_intel do
      url "https://github.com/FREAK-lang-dev/Freak-lang/releases/download/v#{version}/freak-linux-x64.tar.gz"
      sha256 "HOMEBREW_SHA256_LINUX_X64_PLACEHOLDER"
    end
  end

  def install
    # Homebrew unpacks the archive and changes into its single top-level
    # directory (freak/), so every path below is relative to that root.
    # Install real binaries into lib/freak/bin/ so the shims can exec them.
    (lib/"freak/bin").install "bin/freak"
    (lib/"freak/bin").install "bin/hangar"

    # Ship the runtime and standard library alongside the binaries.
    # The compiler reads FREAK_HOME at build time to locate these.
    (lib/"freak/runtime").install Dir["runtime/*"]
    (lib/"freak/std").install Dir["std/*"]
    (lib/"freak/templates").install Dir["templates/*"]
    (lib/"freak").install "distribution-files.manifest"

    # The bundled V4 compiler (`freak build --v4`, `freak v4`, `freak lsp`):
    # launcher, private engine, runtime sources and packaged runtime objects.
    # The launcher checks every file against the SHA-256 inventory baked into
    # it, so the directory is installed byte for byte.
    (lib/"freak/v4").install Dir["v4/*"] if File.directory?("v4")

    # Write thin shims to bin/ that set FREAK_HOME before exec-ing the real binary.
    freak_home = lib/"freak"
    %w[freak hangar].each do |cmd|
      (bin/cmd).write <<~SH
        #!/bin/sh
        export FREAK_HOME="${FREAK_HOME:-#{freak_home}}"
        export FREAK_CLANG="${FREAK_CLANG:-#{Formula["llvm"].opt_bin}/clang}"
        exec "#{lib}/freak/bin/#{cmd}" "$@"
      SH
      (bin/cmd).chmod 0755
    end
  end

  test do
    system "#{bin}/freak", "version"
    # `hangar version` needs a project; `help` runs anywhere.
    system "#{bin}/hangar", "help"

    # Write and compile a minimal hello-world program.
    (testpath/"hello.fk").write <<~FK
      @protagonist
      task main() {
        say "hello from homebrew test"
      }
    FK
    system "#{bin}/freak", "build", "#{testpath}/hello.fk"

    # The same kind of program through the bundled V4 compiler.
    (testpath/"hello_v4.fk").write <<~FK
      task main() -> int {
        say "hello from the V4 homebrew test"
        give back 0
      }
    FK
    system "#{bin}/freak", "build", "#{testpath}/hello_v4.fk", "--v4"
    assert_equal "hello from the V4 homebrew test\n", shell_output("#{testpath}/hello_v4")
  end
end
