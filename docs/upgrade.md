# Upgrading and uninstalling

Wenyi Personal has its own installation identity and default data root
(`%LOCALAPPDATA%\WenyiPersonal\Desktop`). An existing upstream Wenyi / Wenyi Desktop install or
data root is left untouched and is not imported or migrated automatically.

## Upgrading

There is no automatic update service in Wenyi Personal. To upgrade, close the app and run the
newest Windows x64 installer. Installing over the same program folder upgrades the program files.

User data is stored outside the program folder. A manual upgrade or reinstall over the program
folder keeps the selected data directory and its `catalog.sqlite3`, project `state.sqlite3` files,
shared glossary catalog, logs and runtime files. Keep a copy of the data directory before any
manual backup or migration operation if you want a restorable snapshot; Wenyi does not run an
automatic backup schedule.

Old Wenyi databases and project layouts are not automatically migrated or imported. Keep the old
data directory unchanged if you need to inspect it with the version that created it.

## Uninstalling

The uninstaller removes the installed program files and shortcuts. By default it keeps user data
and project files. Optional checkboxes in the uninstaller can delete default-location desktop
settings and default project folders; custom data directories and external project libraries are
always kept. Close all running Wenyi windows before uninstalling.

Uninstalling never deletes shared glossary data outside the selected data directory or files you
placed outside a Wenyi-managed default workspace.
