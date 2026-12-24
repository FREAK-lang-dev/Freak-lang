# Releasing

The files of a stable release are built and checked before its tag exists.
Pushing the tag then only publishes them, so a slow or failing build never
lands in the release window. This is the normal way for every release.

## Steps

1. **Release PR.** Version, changelog, `docs/releases/vX.Y.Z.md` and
   `changelog.d/next.toml`, merged to `main` at the freeze, at least a few
   hours before the planned tag.

   ```bash
   python -u tools/changelog.py build X.Y.Z --codename "..."
   # write docs/releases/vX.Y.Z.md; keep the one `freak-v4 build` example line,
   # the locked bootstrap test runs it
   python -u tools/release_version.py set X.Y.Z
   ```

2. **Prebuild.** The merge changes `VERSION`, which starts
   `.github/workflows/release-prebuild.yml` on that commit. It builds, packages
   and gates all four platforms and the editor packages with the release's own
   version, then rehearses the publishing steps: checksums, package manager
   files and the complete list of assets. It publishes nothing.

   If it fails, fix the cause on `main` and run *Release prebuild* from the
   Actions tab, which builds the newest commit. A failure that has nothing to
   do with the code, such as a lost download, only needs *Re-run failed jobs*.

3. **Check the files.** They are attached to the prebuild run. The run summary
   names the commit and lists the checksums.

4. **Tag that exact commit.** Not the newest `main`: another commit has no
   prebuilt files.

   ```bash
   git fetch origin
   git tag -a vX.Y.Z <commit from the prebuild summary> -m "FREAK X.Y.Z"
   git push origin vX.Y.Z
   ```

   `release.yml` looks for a successful prebuild of the tagged commit and
   publishes its files. Do not create the release in the GitHub UI first; the
   workflow refuses to replace one.

## When there is no prebuild

`release.yml` builds everything itself if no prebuild of the commit finished,
if its files have expired (GitHub keeps them for 90 days by default), or if the
lookup fails. That is slower, but the release is the same. Its run summary says
which way it went.

The files are reused only for the very same commit. That commit fixes the
sources, the version and the workflow files, so the prebuild made what the tag
run would have made.

A repair workflow that calls `release.yml` for an existing tag must grant it
`actions: read` next to `contents: write`.

Experimental builds between releases are described in
[dev-releases.md](dev-releases.md).
