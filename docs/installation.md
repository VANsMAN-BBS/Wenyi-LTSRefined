# Installation

Wenyi Desktop is distributed as a Windows x64 NSIS installer. No Python, Node.js, Docker,
PostgreSQL, Redis or background service is required on the user's machine.

1. Download the latest `Wenyi Desktop_<version>_x64-setup.exe` from
   [GitHub Releases](https://github.com/VANsMAN-BBS/Wenyi-LTSRefined/releases).
2. Run the installer. Choose the program directory if you do not want the default per-user
   `%LOCALAPPDATA%\Programs\Wenyi Desktop`.
3. Optional: start the installed app with `--data-dir "D:\Wenyi Data"` to keep projects, logs and
   settings outside the default location. The data directory is independent of the program
   directory.
4. Start Wenyi Desktop and create a project by selecting an `.epub` file.

The installer includes the Python engine sidecar, its native EPUB extension, tiktoken vocabulary
and license notices. Wenyi Desktop requires the Microsoft Edge WebView2 Runtime; the installer
provides the bootstrapper when it is missing.

Wenyi Desktop does not include an automatic updater. Install a newer installer manually to upgrade.
