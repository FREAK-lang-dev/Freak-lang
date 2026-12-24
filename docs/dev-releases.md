# Dev releases

A dev release is an experimental build of `main`, published as a GitHub
pre-release and named after the version it leads up to: `v0.17.0-dev.3`.
Nobody gets one by accident. `freak upgrade`, the installers and the package
managers only look at stable releases.

## Installing one

```bash
tag=v0.17.0-dev.3
curl -fsSL "https://raw.githubusercontent.com/FREAK-lang-dev/Freak-lang/$tag/install.sh" | FREAK_RELEASE_TAG="$tag" bash
```

```powershell
$env:FREAK_RELEASE_TAG = "v0.17.0-dev.3"
irm "https://raw.githubusercontent.com/FREAK-lang-dev/Freak-lang/$env:FREAK_RELEASE_TAG/install.ps1" | iex
```

`freak version` then prints `0.17.0-dev.3`. For Hangar version constraints a
dev release still counts as the last stable version. To go back, run the
installer without `FREAK_RELEASE_TAG`.

## When one is made

`.github/workflows/dev-release.yml` looks after each nightly and builds only if

- the newest `CI` and `V4 CI` nightlies are both green, on the same commit;
- something that ships has changed since the last release, dev or stable;
- the last dev release is about three days old;
- no workflow file changed on `main` since that nightly (the workflow token
  may not tag such a commit; the next nightly can be used).

Otherwise it skips, and the run summary says why. The tests are not repeated:
the workflow builds, packages and gates the four archives with the same
`release-build.yml` a stable release uses.

The next version is the one in `changelog.d/next.toml`, or the next minor
version if that one is already out. The last five dev releases stay
downloadable; older ones are deleted, but their tags stay.

**Turning it on.** Automatic runs need the repository variable `DEV_RELEASES`
set to `on`. Anything else turns them off.

**By hand.** Run the *Dev release* workflow from the Actions tab. That ignores
the three-day wait and nothing else. *dry_run* builds without publishing; as it
creates no tag, it also accepts workflow files that changed since the nightly.

## Promoting one to a release

A release is the dev build's exact commit plus release prep (version, changelog,
notes). It is rebuilt, because the version is compiled into the binaries.

```bash
git fetch origin --tags
git switch -c release/v0.17.0 v0.17.0-dev.3
python -u tools/changelog.py build 0.17.0 --codename "..."
# write docs/releases/v0.17.0.md
python -u tools/release_version.py set 0.17.0
git commit -a                       # plus the new files
python -u tools/dev_release.py check-promotion v0.17.0-dev.3
```

`check-promotion` fails if anything but release prep changed on top of the dev
build. Then push the branch and run the *Release prebuild* workflow on it, so
the files are ready before the tag ([releasing.md](releasing.md)). Tag that
commit `v0.17.0` and push the tag, which starts `release.yml`. Finally open a pull request from the branch so `main` gets the
version bump and changelog too.
