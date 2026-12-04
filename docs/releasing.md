# Releasing

1. Bump the versions:
   - Server: `server/app/version.py` and `server/CHANGELOG.md`
   - Android (if changed): `versionCode`/`versionName` in `android/app/build.gradle`, `VERSION` in
     `android/app/src/main/java/org/movinite/app/BuildConfigInfo.java`, and `CHANGELOG.md`
2. Run the tests (see [CONTRIBUTING.md](../CONTRIBUTING.md)).
3. Commit, then tag and push. **A release is named after the server version**, because the server is what
   people install first; the Android player and the Roku channel keep their own numbers and are listed
   inside the release. The tag is `server-v` plus the version in `server/app/version.py`:

   ```bash
   git tag -a server-v2.9.1 -m "MOXMUS Server 2.9.1"
   git push origin main server-v2.9.1
   ```

   The workflow stops if the tag and `server/app/version.py` disagree.

4. The **Release** workflow (`.github/workflows/release.yml`) builds:
   - `media-server-verX.Y.Z.tar.gz` and `.sha256`, using `scripts/pack-server.sh`
   - `moxmus-android-vX.Y.apk` and `.sha256`, signed with the repository secrets (see
     [android-signing.md](android-signing.md)), or `...-debug.apk` if those aren't set
   - `moxmus-settings-vX.Y.Z.apk` and `.sha256` (MOXMUS Settings, public package `org.moxmus.admin`),
     signed with the same repository secrets, or `...-debug.apk` if those aren't set

   It then creates a **draft** GitHub Release titled `MOXMUS Server X.Y.Z` with these files attached. The
   notes start with the versions it contains (server, Android player, Roku channel). Review the notes, then
   publish it.

## Version numbers

| Part | Where the number lives | Example |
|---|---|---|
| Server (names the release) | `server/app/version.py` | 2.9.1 |
| Android player | `versionName` in `android/app/build.gradle` | 2.9.9 |
| Roku channel | `major_version` / `minor_version` / `build_version` in `roku/manifest` | 1.0.5 |
| Settings | `versionName` in `settings/app/build.gradle` | 1.0.6 |

The three are numbered separately and do not move together. Releases up to `v2.9.9` (2026-11-30) were named
after the Android player instead: `v2.9.9` contains server 2.8.5. Those tags stay as they are; the `server-v`
prefix keeps new tags from colliding with them when the server reaches the same numbers.

To build locally instead, run `bash scripts/pack-server.sh dist/` and `cd android && ./build-apk.sh ../dist`.

The tarball's top folder is `media-server/`, and the file name stays `media-server-verX.Y.Z.tar.gz`. That keeps
`install.sh` / `update.sh` (which look for `media-server-ver*.tar.gz`) working for existing installs.
