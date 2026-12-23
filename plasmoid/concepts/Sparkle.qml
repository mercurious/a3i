// Run with Qt 6 qml. Pass a directory after -- to capture one cycle for speed2.html.
import QtQuick
import org.kde.kirigami as Kirigami
import "../package/contents/ui"

Rectangle {
    id: sheet
    width: 620
    height: 236
    color: "#1b1e24"
    property int tick: 0
    readonly property string stage: tick < 14 ? "reading" : tick < 62 ? "writing" : "ready"
    readonly property real rate: tick < 14 ? 0.73 : tick < 62 ? 0.74 + 0.25 * Math.sin((tick - 14) / 5) : 0
    readonly property int separator: Qt.application.arguments.indexOf("--")
    readonly property string capture: separator < 0 ? "" : Qt.application.arguments[separator + 1] || ""

    Repeater {
        model: 2
        Rectangle {
            id: strip
            required property int index
            readonly property bool dark: index === 0
            y: index * 118
            width: sheet.width
            height: 118
            color: dark ? "#23262e" : "#eff0f1"
            Kirigami.Theme.inherit: false
            Kirigami.Theme.backgroundColor: color
            Kirigami.Theme.textColor: dark ? "#eff0f1" : "#232629"
            Kirigami.Theme.highlightColor: dark ? "#3daee9" : "#197cad"
            Kirigami.Theme.positiveTextColor: dark ? "#39ce83" : "#148353"
            component Sample: Glyph {
                anchors.verticalCenter: parent.verticalCenter
                phase: sheet.stage
                speed: sheet.rate
                ctxUsed: 24
                ctxCached: 20
                ctxCap: 100
            }
            Sample { x: 24; size: 22 }
            Sample { x: 74; size: 22; scale: 4; transformOrigin: Item.Left }
            Sample { x: 201; size: 44; scale: 2; transformOrigin: Item.Left }
            Sample { x: 328; width: 268; height: 88; field: 14 }
        }
    }
    Timer {
        interval: 100
        running: true
        repeat: true
        onTriggered: {
            const n = sheet.tick;
            if (sheet.capture) {
                sheet.grabToImage(function(image) {
                    if (!image.saveToFile(sheet.capture + "/frame" + n + ".png")) Qt.exit(1);
                    if (n === 93) Qt.quit();
                });
            }
            sheet.tick = (n + 1) % 94;
        }
    }
}
