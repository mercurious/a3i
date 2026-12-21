pragma ComponentBehavior: Bound

import QtQuick
import org.kde.plasma.workspace.dbus as DBus

// Display only. Installed model actions and telemetry never use a lab address.
QtObject {

    required property string installedPhase
    readonly property bool active: (installedPhase === "empty" || installedPhase === "ready" || installedPhase === "offline")
        && (loading.registered || reading.registered || writing.registered)
    readonly property string phase: !active ? installedPhase
        : writing.registered ? "writing" : reading.registered ? "reading" : "loading"

    readonly property DBus.DBusServiceWatcher loading: DBus.DBusServiceWatcher {
        busType: DBus.BusType.Session
        watchedService: "io.github.mercurious.a3i.Lab.Loading"
    }
    readonly property DBus.DBusServiceWatcher reading: DBus.DBusServiceWatcher {
        busType: DBus.BusType.Session
        watchedService: "io.github.mercurious.a3i.Lab.Reading"
    }
    readonly property DBus.DBusServiceWatcher writing: DBus.DBusServiceWatcher {
        busType: DBus.BusType.Session
        watchedService: "io.github.mercurious.a3i.Lab.Writing"
    }
}
