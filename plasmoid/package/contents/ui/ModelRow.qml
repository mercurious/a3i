import QtQuick
import QtQuick.Controls as QQC2
import QtQuick.Layouts

import org.kde.kirigami as Kirigami

// One model the router lists, with its load or eject button.
RowLayout {
    id: row

    required property var entry
    // A request is running on the loaded model.
    property bool busy: false
    // The model that is loaded now, if any: loading another one unloads it.
    property string loadedId: ""
    // The model's last benchmark, {read, write} in tokens a second, or null.
    property var bench: null
    // The first click on an action that would stop the running request only arms it.
    property bool armed: false

    signal eject(string id)
    signal load(string id)

    readonly property string modelId: String(row.entry.id || "")
    readonly property var status: row.entry.status || {}
    readonly property string statusValue: String(row.status.value || "")
    readonly property bool resident: row.statusValue === "loaded" || row.statusValue === "sleeping"
    readonly property bool failed: row.status.failed === true
    readonly property bool vision: {
        var arch = row.entry.architecture || {};
        var inputs = arch.input_modalities || [];
        return inputs.indexOf("image") !== -1;
    }
    // "eject", "load" or "": what the button does.
    readonly property string action: {
        if (row.resident || row.statusValue === "loading") {
            return "eject";
        }
        if (row.statusValue === "unloaded") {
            return "load";
        }
        return "";
    }
    // Ejecting the loaded model, or loading another one in its place, stops the request it runs.
    readonly property bool stopsRequest: row.busy && (row.action === "eject" ? row.resident : row.loadedId !== "")
    readonly property string statusWord: {
        switch (row.statusValue) {
        case "loaded":
            return i18n("loaded");
        case "sleeping":
            return i18n("sleeping");
        case "loading":
            return i18n("loading…");
        case "downloading":
            return i18n("downloading…");
        case "unloaded":
            return i18n("not loaded");
        case "incomplete":
            return i18n("incomplete download");
        default:
            return row.statusValue;
        }
    }

    Layout.fillWidth: true
    spacing: 8

    onStopsRequestChanged: if (!row.stopsRequest) row.armed = false

    ColumnLayout {
        Layout.fillWidth: true
        spacing: 1

        QQC2.Label {
            Layout.fillWidth: true
            text: row.modelId
            font.pixelSize: 13
            font.bold: row.resident
            elide: Text.ElideMiddle
        }
        QQC2.Label {
            Layout.fillWidth: true
            text: (row.failed && row.statusValue === "unloaded"
                    ? i18n("failed to load (exit %1)", row.status.exit_code)
                    : row.statusWord)
                + (row.vision ? " · " + i18n("vision") : "")
                + (row.bench ? " · " + i18n("reads %1 · writes %2 tok/s", row.rate(row.bench.read), row.rate(row.bench.write)) : "")
            color: row.failed && row.statusValue === "unloaded" ? Kirigami.Theme.negativeTextColor : Kirigami.Theme.disabledTextColor
            font.pixelSize: 10
            elide: Text.ElideRight
        }
    }

    function rate(value) {
        return Number(value).toLocaleString(Qt.locale(), 'f', value >= 100 ? 0 : 1);
    }

    QQC2.Button {
        visible: row.action !== ""
        Layout.preferredWidth: 28
        Layout.preferredHeight: 28
        display: QQC2.AbstractButton.IconOnly
        icon.name: row.armed ? "dialog-warning" : (row.action === "eject" ? "media-eject" : "media-playback-start")
        text: row.armed ? i18n("Click again: stops the running request")
            : row.action === "eject" ? i18n("Eject")
            : row.loadedId !== "" ? i18n("Load (unloads %1)", row.loadedId)
            : i18n("Load")
        QQC2.ToolTip.text: text
        QQC2.ToolTip.visible: hovered
        QQC2.ToolTip.delay: Kirigami.Units.toolTipDelay
        onClicked: row.activate()
        // A second click soon after the first arrives as a double click, not a click. Only the
        // armed button needs it: elsewhere it would send the same action twice.
        onDoubleClicked: if (row.armed) row.activate()
    }

    function activate() {
        if (row.stopsRequest && !row.armed) {
            row.armed = true;
            disarm.restart();
            return;
        }
        row.armed = false;
        if (row.action === "eject") {
            row.eject(row.modelId);
        } else {
            row.load(row.modelId);
        }
    }

    Timer {
        id: disarm
        interval: 4000
        onTriggered: row.armed = false
    }
}
