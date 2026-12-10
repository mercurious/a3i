import QtQuick
import QtQuick.Controls as QQC2

import org.kde.kirigami as Kirigami
import org.kde.kcmutils as KCM

KCM.SimpleKCM {
    id: page

    property alias cfg_governorUrl: url.text
    property alias cfg_pollSeconds: poll.value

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
    }
}
