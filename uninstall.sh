#!/bin/sh
# FREAK Language Uninstaller - Linux / macOS
# Usage: freak uninstall
# Without a working freak: curl -fsSL https://raw.githubusercontent.com/FREAK-lang-dev/Freak-lang/main/uninstall.sh | sh
# Look first: add --dry-run (with curl: | sh -s -- --dry-run). Skip the question: --yes.
#
# `freak uninstall` runs a copy of this file built into the binary:
# after editing, run `python3 tools/embed_uninstallers.py`.
#
# The rule for every deletion below: remove only names FREAK itself creates,
# never a directory because of where it is. Anything else that shares a folder
# with FREAK stays, and is listed at the end.
set -eu

ASSUME_YES="${FREAK_UNINSTALL_YES:-0}"
DRY_RUN="${FREAK_UNINSTALL_DRY_RUN:-0}"
EXTRA_ROOT=""

info() { printf '\033[1;34m>\033[0m %s\n' "$*"; }
ok()   { printf '\033[1;32m>\033[0m %s\n' "$*"; }
warn() { printf '\033[1;33m>\033[0m %s\n' "$*" >&2; }
err()  { printf '\033[1;31m>\033[0m %s\n' "$*" >&2; exit 1; }

truthy() {
    case "${1:-}" in
        1|true|TRUE|yes|YES|on|ON) return 0 ;;
        *) return 1 ;;
    esac
}

while [ "$#" -gt 0 ]; do
    case "$1" in
        --yes|-y) ASSUME_YES=1 ;;
        --dry-run) DRY_RUN=1 ;;
        --root)
            [ "$#" -ge 2 ] || err "--root needs a directory"
            EXTRA_ROOT="$2"
            shift ;;
        *) err "Unknown uninstaller option: $1" ;;
    esac
    shift
done

[ -n "${HOME:-}" ] || err "HOME is not set, so there is no telling whose FREAK this is"
OS="$(uname -s)"
NL='
'
ROOTS=""       # install folders, one per line
DELETE=""      # paths to remove, one per line
KEPT=""        # paths that look like somebody's work, one per line
RC_FILES=""
BREW=0
FAILED=0

add_line() { # VALUE LIST -> LIST with VALUE, once
    case "$NL$2$NL" in
        *"$NL$1$NL"*) printf '%s' "$2" ;;
        *) if [ -n "$2" ]; then printf '%s\n%s' "$2" "$1"; else printf '%s' "$1"; fi ;;
    esac
}

exists() { [ -e "$1" ] || [ -L "$1" ]; }

# A project inside a folder FREAK owns is still the user's project. The
# starter templates are FREAK's own, so templates/ is not searched.
holds_project() {
    [ -d "$1" ] && [ ! -L "$1" ] || return 1
    [ -n "$(find "$1" \( -name hangar.toml -o -name hangar.lock -o -name .git \) -print 2>/dev/null | head -n 1)" ]
}

plan_delete() {
    exists "$1" || return 0
    if [ "${2:-check}" != own ] && holds_project "$1"; then
        KEPT=$(add_line "$1" "$KEPT")
    else
        DELETE=$(add_line "$1" "$DELETE")
    fi
}

# --- Installs -------------------------------------------------------------

consider_root() {
    [ -n "$1" ] && [ -d "$1" ] || return 0
    root=$(cd "$1" 2>/dev/null && pwd -P) || return 0
    [ "$root" != / ] || return 0
    # Homebrew owns its Cellar; it removes that copy itself, below.
    case "$root" in */Cellar/freak/*) return 0 ;; esac
    if [ -e "$root/.git" ] || [ -d "$root/freakc" ] || [ -d "$root/src/compiler" ]; then
        info "$root is a FREAK source checkout, so it stays."
        return 0
    fi
    [ -f "$root/distribution-files.manifest" ] || [ -f "$root/bin/freak" ] || [ -f "$root/bin/hangar" ] || return 0
    ROOTS=$(add_line "$root" "$ROOTS")
}

consider_root "$EXTRA_ROOT"
consider_root "${FREAK_HOME:-}"
consider_root "$HOME/.freak"

OLD_IFS=$IFS
IFS=$NL
set -f
for root in $ROOTS; do
    lock="$root/.freak-install.lock"
    if [ -f "$lock" ]; then
        owner=$(sed -n '1s/|.*//p' "$lock" 2>/dev/null || true)
        case "$owner" in
            ''|*[!0-9]*) ;;
            *) if kill -0 "$owner" 2>/dev/null; then err "A FREAK install or upgrade is running in $root. Let it finish, then try again."; fi ;;
        esac
    fi
    for name in bin/freak bin/hangar runtime std v4 distribution-files.manifest; do plan_delete "$root/$name"; done
    plan_delete "$root/templates" own
    set +f
    for leftover in "$root"/.freak-* "$root"/bin/.freak-*; do plan_delete "$leftover"; done
    set -f
done

if command -v brew >/dev/null 2>&1; then
    cellar=$(brew --cellar 2>/dev/null || true)
    if [ -n "$cellar" ]; then
        set +f
        for binary in "$cellar"/freak/*/lib/freak/bin/freak; do
            if [ -f "$binary" ]; then BREW=1; fi
        done
        set -f
    fi
fi

# --- Per-user files -------------------------------------------------------

if [ "$OS" = Darwin ]; then
    plan_delete "$HOME/Library/Caches/freak"
else
    case "${XDG_CACHE_HOME:-}" in
        /*) plan_delete "$XDG_CACHE_HOME/freak" ;;
        *)  plan_delete "$HOME/.cache/freak" ;;
    esac
fi

HANGAR_DIR="${HANGAR_CONFIG_DIR:-$HOME/.hangar}"
plan_delete "$HANGAR_DIR/credentials"
plan_delete "$HANGAR_DIR/std"
# Scratch folders an interrupted hangar or std command can leave behind.
set +f
for prefix in auth publish outdated search add std; do
    for scratch in "$HANGAR_DIR/.$prefix-"*; do plan_delete "$scratch"; done
done
set -f
SIGNED_IN=0
if [ -f "$HANGAR_DIR/credentials" ]; then SIGNED_IN=1; fi

# The installer writes exactly two lines: this marker, then the PATH export.
# Print the file without them (and without the blank line it put in front).
strip_path_lines() {
    FREAK_ROOTS="$ROOTS" awk '
        BEGIN { count = split(ENVIRON["FREAK_ROOTS"], roots, "\n") }
        function ours(line,   i) {
            for (i = 1; i <= count; i++)
                if (roots[i] != "" && line == "export PATH=\"" roots[i] "/bin:$PATH\"") return 1
            return 0
        }
        function flush() { if (blank) print ""; blank = 0 }
        marker {
            marker = 0
            if (ours($0)) { blank = 0; next }
            flush(); print "# FREAK language"
        }
        $0 == "# FREAK language" { marker = 1; next }
        $0 == "" { if (blank) print ""; blank = 1; next }
        { flush(); print }
        END { flush(); if (marker) print "# FREAK language" }
    ' "$1"
}

for rc in "$HOME/.zshrc" "$HOME/.bashrc" "$HOME/.bash_profile"; do
    [ -f "$rc" ] && [ -r "$rc" ] && [ -n "$ROOTS" ] || continue
    for root in $ROOTS; do
        if grep -qxF "export PATH=\"$root/bin:\$PATH\"" "$rc" && ! strip_path_lines "$rc" | cmp -s - "$rc"; then
            RC_FILES=$(add_line "$rc" "$RC_FILES")
        fi
    done
done

# --- The plan -------------------------------------------------------------

show_kept() {
    [ -n "$KEPT" ] || return 0
    warn "Kept, because there is a project or a Git repository inside:"
    for path in $KEPT; do warn "  $path"; done
}

if [ -z "$DELETE$RC_FILES" ] && [ "$BREW" -eq 0 ]; then
    show_kept
    ok "Nothing to uninstall: no FREAK found for this user."
    exit 0
fi

info "This removes FREAK from this computer:"
for path in $DELETE; do printf '    %s\n' "$path"; done
for rc in $RC_FILES; do printf '    %s\n' "the FREAK PATH line in $rc"; done
if [ "$BREW" -eq 1 ]; then printf '    %s\n' "the Homebrew package (brew uninstall freak)"; fi
show_kept
info "Your projects and Clang/LLVM stay."

if truthy "$DRY_RUN"; then
    ok "Dry run: nothing was removed."
    exit 0
fi

if ! truthy "$ASSUME_YES"; then
    # Piped from curl, stdin is this script, so ask the terminal itself.
    if ! (: </dev/tty) 2>/dev/null; then err "No terminal to ask on. Run it again with --yes."; fi
    printf 'Uninstall FREAK? [y/N] ' >/dev/tty
    answer=""
    IFS= read -r answer </dev/tty || true
    case "$answer" in
        y|Y|yes|YES|Yes) ;;
        *) ok "Nothing was removed."; exit 0 ;;
    esac
fi

# --- Remove ---------------------------------------------------------------

# End the registry session while there is still a hangar to do it with.
# Deleting the file alone would leave the session valid on the registry.
if [ "$SIGNED_IN" -eq 1 ]; then
    signed_out=0
    hangar=""
    for root in $ROOTS; do
        if [ -x "$root/bin/hangar" ]; then hangar="$root/bin/hangar"; fi
    done
    if [ -z "$hangar" ]; then hangar=$(command -v hangar 2>/dev/null || true); fi
    if [ -n "$hangar" ] && "$hangar" auth logout </dev/null >/dev/null 2>&1; then signed_out=1; fi
    if [ "$signed_out" -eq 0 ]; then
        warn "Could not reach the package registry to sign out. The sign-in is deleted here and expires there by itself."
    fi
fi

if [ "$BREW" -eq 1 ]; then
    if ! brew uninstall --formula freak; then
        FAILED=1
        warn "Homebrew could not remove it. Run: brew uninstall freak"
    fi
fi

for rc in $RC_FILES; do
    # Write through the existing file: it may be a link into a dotfiles
    # repository. The copy next to it survives if that write fails.
    copy="$rc.before-freak-uninstall"
    if exists "$copy"; then
        FAILED=1
        warn "$copy is in the way; remove the FREAK PATH line from $rc by hand"
    elif cp -p "$rc" "$copy" && strip_path_lines "$copy" > "$rc"; then
        rm -f -- "$copy"
    else
        FAILED=1
        warn "Could not edit $rc; the original is in $copy"
    fi
done

for path in $DELETE; do
    if ! rm -rf -- "$path"; then
        FAILED=1
        warn "Could not remove $path"
    fi
done

# Folders go only when they are empty.
for root in $ROOTS; do
    rmdir "$root/bin" 2>/dev/null || true
    rmdir "$root" 2>/dev/null || true
    if [ -d "$root" ]; then
        info "Left in $root:"
        ls -A "$root" | sed 's/^/    /'
    fi
done
rmdir "$HANGAR_DIR" 2>/dev/null || true
IFS=$OLD_IFS

if [ "$FAILED" -ne 0 ]; then err "FREAK is only partly removed; see the lines above."; fi
ok "FREAK is uninstalled. Open a new terminal to refresh PATH."
ok "Changed your mind? https://freaklang.dev"
ok "\"It was always going to end this way.\""
