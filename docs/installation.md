# Installation

Wenyi Personal is distributed as a Windows x64 NSIS installer. No Python, Node.js, Docker,
PostgreSQL, Redis or background service is required on the user's machine.

Wenyi Personal uses an independent product identity (`Wenyi Personal`, `org.wenyi.personal`),
installer/uninstaller registration, shortcuts and data root (`%LOCALAPPDATA%\WenyiPersonal\Desktop`).
It can be installed alongside an existing upstream Wenyi / Wenyi Desktop installation; neither
product overwrites or removes the other product's program files, registry entries, shortcuts or
user data.

1. Download the latest `Wenyi Personal_<version>_x64-setup.exe` from
   [GitHub Releases](https://github.com/VANsMAN-BBS/Wenyi-LTSRefined/releases).
2. Run the installer. Choose the program directory if you do not want the default per-user
   `%LOCALAPPDATA%\Programs\Wenyi Personal`.
3. Optional: start the installed app with `--data-dir "D:\Wenyi Data"` to keep projects, logs and
   settings outside the default location. The data directory is independent of the program
   directory.
4. Start Wenyi Personal and create a project by selecting an `.epub` file.

The installer includes the Python engine sidecar, its native EPUB extension, tiktoken vocabulary
and license notices. Wenyi Personal requires the Microsoft Edge WebView2 Runtime; the installer
provides the bootstrapper when it is missing.

Wenyi Personal does not include an automatic updater. Install a newer installer manually to upgrade.
