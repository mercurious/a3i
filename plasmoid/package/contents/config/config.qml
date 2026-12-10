import QtQuick

import org.kde.plasma.configuration

ConfigModel {
    ConfigCategory {
        name: i18n("General")
        icon: "configure"
        // The source is resolved against contents/ui, not the package root.
        source: "config/ConfigGeneral.qml"
    }
}
