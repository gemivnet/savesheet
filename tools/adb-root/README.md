# adb-root

`rootrun.jar` (source: `RootRun.java`) runs one command as root through `PServerBinder`, the
root service some handheld makers ship in their stock firmware. `backup_manager/adb_root.py`
uses it to read files the adb shell may not open. Nothing is installed or modified on the device.
The call is the one OdinTools makes: transact code 0, string array {command, "1"}, no interface
token. The reply holds only the first line of output.

Rebuild: `javac --release 8` against stubs of `android.os.IBinder` and `android.os.Parcel`
(instance methods; IBinder is an interface), then
`java -cp r8.jar com.android.tools.r8.D8 --release --min-api 28 --output rootrun.jar RootRun.class`.
