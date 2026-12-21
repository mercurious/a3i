import QtQuick
import QtQuick.Controls as QQC2
import QtQuick.Layouts

import org.kde.kirigami as Kirigami
import org.kde.kcmutils as KCM
import org.kde.plasma.plasma5support as Plasma5Support

KCM.SimpleKCM {
    id: page

    property alias cfg_governorUrl: url.text
    property alias cfg_pollSeconds: poll.value

    // The setting is a3i-update.timer itself, which install.sh reads too, not the widget's
    // configuration: the switch acts at once rather than on Apply.
    property string timerState: ""

    Plasma5Support.DataSource {
        id: timer
        engine: "executable"
        connectedSources: []
        onNewData: function (sourceName, data) {
            disconnectSource(sourceName);
            if (sourceName.indexOf("is-enabled") !== -1) {
                page.timerState = String(data.stdout || "").trim();
            } else {
                timer.connectSource(page.readCommand);
            }
        }
    }

    readonly property string readCommand: "systemctl --user is-enabled a3i-update.timer"

    Component.onCompleted: timer.connectSource(page.readCommand)

    Kirigami.FormLayout {
        QQC2.TextField {
            id: url
            Kirigami.FormData.label: i18n("Governor:")
            placeholderText: "http://127.0.0.1:8088"
        }

        QQC2.SpinBox {
            id: poll
            Kirigami.FormData.label: i18n("Refresh every:")
            from: 1
            to: 30
            textFromValue: function (value) {
                return i18nc("seconds", "%1 s", value);
            }
            valueFromText: function (text) {
                return parseInt(text, 10) || 2;
            }
        }

        QQC2.CheckBox {
            Kirigami.FormData.label: i18n("Updates:")
            text: i18n("Update a3i automatically")
            enabled: page.timerState === "enabled" || page.timerState === "disabled"
            checked: page.timerState === "enabled"
            onToggled: timer.connectSource("systemctl --user " + (checked ? "enable" : "disable") + " --now a3i-update.timer")
        }

        QQC2.Label {
            Layout.maximumWidth: Kirigami.Units.gridUnit * 22
            wrapMode: Text.WordWrap
            font: Kirigami.Theme.smallFont
            color: Kirigami.Theme.disabledTextColor
            text: page.timerState === "enabled" || page.timerState === "disabled"
                ? i18n("After login and once a day, a3i moves to the newest version when there is one and restarts once no model is loaded or nobody is at the desktop. An update that needs your password waits for Apply update. Takes effect at once.")
                : i18n("This installation has no update timer: run ~/a3i/install.sh once.")
        }
    }
}
