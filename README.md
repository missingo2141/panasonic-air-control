# Panasonic Air Control

A personal Windows controller for Panasonic Comfort Cloud. Power, temperatures,
fan and operating modes, Powerful/Quiet, supported swing and other unit features.
Account details live in a separate window. The main window uses compact tabs
without a scrollbar and grows to fit its controls.

## Download and install

Once the first release has been built and published, open this repository's
**Releases** page and download **Panasonic-Air-Control-Setup.exe**.
It installs for the current Windows user, adds a Start-menu entry and optionally
a desktop shortcut. Python is bundled; end users do not install Python.
The portable **Panasonic-Air-Control.exe** is also available: keep it in a folder
your Windows user can write to, then double-click it.

This source package does not yet contain a Windows executable. A Windows build
is required. The GitHub Actions workflow performs the build automatically.

## In-app updates

Click **Updates → Check for updates → Download, install & restart**.

Release builds embed their own GitHub repository; no GitHub login or token is
needed for public release downloads. The updater accepts newer stable releases,
requires the exact Windows asset plus its SHA-256 file, downloads to a private
staging folder, verifies the digest and replaces the app only after it exits.
It rechecks the digest immediately before replacing the executable, keeps the
previous executable as `.previous`, and attempts rollback if replacement fails.
A successful process launch is checked; this is not a guarantee against every
possible failure after the new app starts. Logs are in
`%LOCALAPPDATA%\PanasonicPCControl\updates\release-*\install.log`.

The checksum checks download integrity; releases are not Authenticode-signed.
Only a published release changes what the updater offers. Source commits alone
do not update installed apps. Private repositories need a different authenticated
distribution setup; this updater deliberately supports public repositories only.

## Credentials and preferences

Use **Account** to sign in with your Panasonic email/password and optional MFA
code. Remembering the password is optional and uses Windows Credential Manager.
Settings remain in `%LOCALAPPDATA%\PanasonicPCControl\settings.json` across updates.
No Panasonic credentials, tokens or personal settings belong in this repository.
Only one copy of version 4+ runs at a time on Windows. Before using the new app,
close older script versions too.

## Create the GitHub repository

The intended name is `panasonic-air-control`, public. Upload all files in this
folder, including `.github/workflows/windows-release.yml`, to its `main` branch.
Do not upload `.venv`, user settings, logs, build output or secrets.

When GitHub is connected, the agent can create the repository and publish these
files for you. The ZIP is a source checkpoint until that connection is available.

## Build and publish

Every push to `main` builds and tests on a Windows GitHub-hosted runner. You can
also open **Actions → Build Windows app → Run workflow**. A successful run has
an artifact named **Panasonic-Air-Control-Windows**, with the application,
installer and application checksum. These review builds do not publish updates.

To publish the first stable version, push tag **v4.0.0** after checking the build.
The workflow verifies the tag matches `version.py`, runs tests, builds the exe
and installer, creates a draft release, uploads all assets, then publishes it.
Drafts are not offered by the updater. If a release job fails, inspect and fix the
failed run and its draft before retrying; assets/releases are never overwritten
silently. Publishing a tag requires repository access that can run Actions.

For later updates:

1. Edit the app, then increase `VERSION` in `version.py` (for example `4.0.1`).
2. Commit/push to `main` and let the Windows checks/build pass.
3. Push the matching tag `v4.0.1` to build and publish the stable release.
4. Installed copies can find it with **Updates → Check for updates**.

Never upload the source ZIP as `Panasonic-Air-Control.exe`. The updater requires
these genuine Windows release assets:

- `Panasonic-Air-Control.exe`
- `Panasonic-Air-Control.exe.sha256`

The installer `Panasonic-Air-Control-Setup.exe` is for first installation.

## Develop / build locally

For script development install Python 3.12 with Tcl/Tk and run `Install.cmd`,
then `Launch.cmd`. The source app can check GitHub releases, but cannot replace
the Python interpreter as an application update. Use the packaged exe for that.

On Windows, to build manually:

```powershell
py -3.12 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements-build.txt
.venv\Scripts\python.exe -m unittest discover -s tests -v
.venv\Scripts\python.exe scripts/build_windows.py --repository YOUR_GITHUB_NAME/panasonic-air-control
```

The build requires Windows. PyInstaller is not a cross-compiler.
The setup installer is compiled from `installer.iss` using Inno Setup 6.
The Actions workflow installs the compiler if it is not already on the runner.

## Validation and limits

Controller and updater logic have been checked with simulated API responses,
including stale Off requests, unsupported controls, missing sensors, version
comparison, wrong-repository downloads, missing checksums and corrupted assets.
A desktop layout test and executable import smoke test are included in the Windows
build. They have not run until that workflow actually succeeds. Live Panasonic
sign-in, AC control and Windows update/restart still need a real-device check.

The app uses an unofficial cloud library. Internet access is required, feature
flags vary between models, and cloud readings can lag. Powerful/Quiet are two
values of the same cloud setting; enabling one replaces the other. The shown model
may identify the Wi-Fi adapter. Features not reported by the unit remain disabled.
