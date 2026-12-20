import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import org.kde.layershell 1.0 as Layer

Window {
    id: root
    title: "a3i Wingsuit"
    flags: Qt.FramelessWindowHint
    color: "transparent"
    property var view: host.view
    property alias markerWindow: marker
    readonly property bool consent: view.phase === "consent" || opening
    readonly property bool proposal: view.phase === "proposal"
    readonly property bool opening: view.phase === "opening"
    property bool bottom: false
    readonly property int leftEdge: Math.floor((host.output.geometry.width - width) / 2)
    readonly property int topEdge: bottom ? host.output.geometry.height - height : 0
    width: Math.min(consent ? 514 : 740, host.output.geometry.width)
    height: host.duplicate ? 62 : consent ? intro.implicitHeight + 32 : 144

    Layer.Window.scope: "a3i-wingsuit"
    Layer.Window.screen: host.output
    Layer.Window.layer: Layer.Window.LayerOverlay
    Layer.Window.anchors: Layer.Window.AnchorTop | Layer.Window.AnchorLeft
    Layer.Window.margins.left: leftEdge
    Layer.Window.margins.top: topEdge
    Layer.Window.exclusionZone: -1
    Layer.Window.keyboardInteractivity: consent ? Layer.Window.KeyboardInteractivityOnDemand : Layer.Window.KeyboardInteractivityNone
    Layer.Window.activateOnShow: false

    SystemPalette { id: theme }
    readonly property bool dark: host.offline ? view.dark : theme.window.hslLightness < 0.5
    readonly property color paper: dark ? "#202427" : "#eff0f1"
    readonly property color ink: dark ? "#fafafa" : "#232629"
    readonly property color muted: dark ? "#b1bbc4" : "#586572"
    readonly property color accent: dark ? "#68caff" : "#00649b"
    readonly property color danger: dark ? "#ff979f" : "#ac2034"
    readonly property color edge: dark ? "#63696d" : "#afb5ba"

    component Line: Text {
        color: root.ink
        font.pixelSize: 13
        textFormat: Text.PlainText
        verticalAlignment: Text.AlignVCenter
        Accessible.role: Accessible.StaticText
        Accessible.name: text
    }

    component Command: Button {
        id: command
        property string bindingText: ""
        property bool primary: false
        property bool urgent: false
        readonly property bool ring: visualFocus
        implicitHeight: 32
        implicitWidth: contentItem.implicitWidth + 24
        leftPadding: 12
        rightPadding: 12
        topPadding: 0
        bottomPadding: 0
        Accessible.name: text
        Accessible.description: bindingText
        contentItem: Item {
            implicitWidth: caption.implicitWidth
            Column {
                id: caption
                anchors.centerIn: parent
                spacing: 1
                Line {
                    anchors.horizontalCenter: parent.horizontalCenter
                    text: command.text
                    font.bold: command.primary || command.urgent
                    color: !command.enabled ? root.muted : command.urgent ? root.danger : root.ink
                }
                Line {
                    anchors.horizontalCenter: parent.horizontalCenter
                    visible: text !== ""
                    text: command.bindingText
                    font.pixelSize: 11
                    color: root.muted
                }
            }
        }
        background: Rectangle {
            radius: 5
            color: command.down ? (root.dark ? "#364f60" : "#b9def2")
                : !command.enabled ? root.paper
                : command.hovered || command.primary ? (root.dark ? "#2a3a43" : "#dfedf5")
                : (root.dark ? "#292d30" : "#fafafa")
            border.color: command.ring || (command.enabled && command.primary) ? root.accent : root.edge
            border.width: command.ring ? 2 : 1
        }
    }

    Rectangle {
        anchors.fill: parent
        radius: 6
        color: root.paper
        border.color: root.edge
        // Damage the strip on every clean-frame request, even if the only
        // other change was unmapping the independent marker surface.
        Rectangle {
            x: 6
            y: 1
            width: 1
            height: 1
            color: root.view.serial ? Qt.rgba(0.5, 0.5, 0.5, (root.view.serial % 127 + 1) / 128) : root.paper
        }
    }
    Line {
        visible: host.duplicate
        anchors.centerIn: parent
        text: "Wingsuit is already open"
        font.bold: true
    }
    ColumnLayout {
        id: intro
        visible: root.consent && !host.duplicate
        x: 16
        y: 16
        width: parent.width - 32
        spacing: 12
        RowLayout {
            Layout.fillWidth: true
            Line { text: "Wingsuit"; font.bold: true; font.pixelSize: 17 }
            Line {
                Layout.fillWidth: true
                horizontalAlignment: Text.AlignRight
                text: "Disk cache limit: " + (root.view.cache || "unavailable")
                color: root.muted
                font.pixelSize: 12
            }
        }
        Line {
            Layout.fillWidth: true
            wrapMode: Text.WordWrap
            text: "Wingsuit shares this display with your local model. Spoken requests and replies can appear on the local dashboard. Conversation state may be saved when disk caching is on. This uses the model’s current slot."
        }
        Line {
            Layout.fillWidth: true
            wrapMode: Text.Wrap
            color: root.opening ? root.accent : root.danger
            text: root.view.message || (!host.single && root.view.enabled ? "Control requires one connected display." : "")
            Layout.minimumHeight: 18
        }
        RowLayout {
            spacing: 8
            Command {
                text: "Share display"
                enabled: root.view.enabled
                primary: true
                objectName: "shareButton"
                onClicked: host.send("guide")
            }
            Command {
                text: "Share and control"
                enabled: root.view.enabled && host.single
                onClicked: host.send("control")
            }
            Item { Layout.fillWidth: true }
            Command { objectName: "closeButton"; text: root.opening ? "Cancel" : "Close"; onClicked: host.send("close") }
        }
    }

    component Hold: Command {
        required property string mode
        property bool holding: false
        text: mode === "ask" ? "Hold to ask" : "Hold to act"
        bindingText: root.view.shortcuts[mode] || ""
        primary: root.view.mode === mode
        enabled: !root.opening && (mode === "ask" || root.view.control)
        implicitHeight: 44
        onPressed: {
            holding = true
            host.send("down", mode)
        }
        onReleased: {
            if (holding) host.send("up")
            holding = false
        }
        onCanceled: discard()
        onVisibleChanged: if (!visible) discard()
        onEnabledChanged: if (!enabled) discard()
        function discard() {
            if (holding) host.send("cancel")
            holding = false
        }
    }

    ColumnLayout {
        visible: !root.consent
        anchors.fill: parent
        anchors.margins: 12
        spacing: 8
        Flickable {
            id: details
            Layout.fillWidth: true
            Layout.fillHeight: true
            contentWidth: width
            contentHeight: lines.implicitHeight
            boundsBehavior: Flickable.StopAtBounds
            clip: true
            ScrollBar.vertical: ScrollBar { policy: details.contentHeight > details.height ? ScrollBar.AlwaysOn : ScrollBar.AlwaysOff }
            Connections {
                target: host
                function onViewChanged() { details.contentY = 0 }
            }
            Column {
                id: lines
                width: details.width - 14
                spacing: 3
                Line {
                    width: parent.width
                    visible: text !== ""
                    text: root.view.heard ? "You: " + root.view.heard : ""
                    color: root.muted
                    wrapMode: Text.Wrap
                }
                Line {
                    width: parent.width
                    visible: text !== ""
                    text: root.view.step
                    font.bold: true
                    wrapMode: Text.Wrap
                }
                Line {
                    width: parent.width
                    text: root.view.message
                    font.bold: !root.view.step
                    font.pixelSize: !root.view.step ? 15 : 13
                    color: root.view.phase === "listening" ? root.accent : root.ink
                    wrapMode: Text.Wrap
                }
            }
        }
        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            Hold { mode: "ask"; visible: !root.proposal }
            Hold { mode: "act"; visible: !root.proposal }
            Command {
                visible: root.proposal
                text: "Confirm once"
                primary: true
                implicitHeight: 44
                enabled: root.view.proposal !== "" && !!root.view.box
                    && (details.contentHeight <= details.height || details.atYEnd)
                // Never carry a press onto a different proposal or approve
                // via an accessibility action synthesized by screen content.
                MouseArea {
                    anchors.fill: parent
                    property string approval: ""
                    onPressed: approval = root.view.proposal
                    onClicked: if (approval && approval === root.view.proposal && parent.enabled) host.send("confirm", approval)
                    onCanceled: approval = ""
                }
            }
            Command {
                visible: root.proposal
                text: "Cancel"
                implicitHeight: 44
                objectName: "cancelButton"
                onClicked: host.send("cancel")
            }
            Command {
                text: "Stop"
                implicitHeight: 44
                bindingText: root.view.shortcuts.stop || ""
                urgent: true
                onPressed: host.send("stop")
            }
            Item { Layout.fillWidth: true }
            Command {
                text: root.bottom ? "Move to top" : "Move to bottom"
                onClicked: root.bottom = !root.bottom
            }
            Command { text: "End sharing"; onClicked: host.send("close") }
        }
    }

    Window {
        id: marker
        onClosing: host.send("close")
        transientParent: null
        title: "Wingsuit target"
        color: "transparent"
        flags: Qt.FramelessWindowHint | Qt.WindowTransparentForInput | Qt.WindowDoesNotAcceptFocus
        Layer.Window.scope: "a3i-wingsuit-target"
        Layer.Window.screen: host.output
        Layer.Window.layer: Layer.Window.LayerOverlay
        Layer.Window.anchors: Layer.Window.AnchorTop | Layer.Window.AnchorLeft
        Layer.Window.margins.left: Math.max(0, Math.floor(target[0]) - 4)
        Layer.Window.margins.top: Math.max(0, Math.floor(target[1]) - 4)
        Layer.Window.exclusionZone: -1
        Layer.Window.keyboardInteractivity: Layer.Window.KeyboardInteractivityNone
        Layer.Window.activateOnShow: false
        // Keep the surface at its last bounds while clearing. Unmapping a
        // painted window can leave the compositor fading its last buffer.
        property var target: [0, 0, 0, 0]
        Connections {
            target: host
            function onViewChanged() {
                if (host.view.box)
                    marker.target = host.view.box
                else if (host.view.phase === "consent")
                    marker.target = [0, 0, 0, 0]
            }
        }
        visible: target[2] > 0 && root.visible
        width: Math.min(host.output.geometry.width, Math.ceil(target[2]) + 4) - Layer.Window.margins.left
        height: Math.min(host.output.geometry.height, Math.ceil(target[3]) + 4) - Layer.Window.margins.top
        Rectangle {
            anchors.fill: parent
            visible: !!root.view.box
            color: "transparent"
            radius: 5
            border.width: 4
            border.color: "#101820"
            Rectangle {
                anchors.fill: parent
                anchors.margins: 1
                color: "transparent"
                radius: 4
                border.width: 2
                border.color: "#ffed58"
            }
        }
    }
}
