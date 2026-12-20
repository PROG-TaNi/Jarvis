import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Effects
import QtQuick.Shapes
import QtQuick.Window

// The strip along the top: what Jarvis is doing, its name, and the window buttons. Drag it to move the window.
Item {
    id: bar
    property var app
    readonly property string mood: bridge.connected ? bridge.state : (bridge.waking ? "thinking" : "asleep")
    readonly property color moodColor: Theme.moodColor(mood)
    property real phase: 0

    height: 58

    DragHandler {
        target: null
        onActiveChanged: if (active) bar.app.startSystemMove()
    }
    TapHandler {
        onDoubleTapped: bar.app.maximized ? bar.app.showNormal() : bar.app.showMaximized()
    }
    Connections {
        target: bar.app
        enabled: bar.app.busy
        function onTick(dt) { bar.phase += dt }
    }

    // what Jarvis is doing
    Item {
        id: pill
        anchors.left: parent.left; anchors.leftMargin: 20
        anchors.verticalCenter: parent.verticalCenter
        width: pillRow.implicitWidth + 30; height: 30
        HudFrame {
            anchors.fill: parent
            cut: 8; accentLength: 0
            stroke: Theme.fade(bar.moodColor, 0.7)
            fill: Theme.fade(bar.moodColor, 0.12)
            fill2: Theme.fade(bar.moodColor, 0.04)
        }
        Row {
            id: pillRow
            anchors.centerIn: parent
            spacing: 9
            Rectangle {
                width: 8; height: 8; radius: 4
                anchors.verticalCenter: parent.verticalCenter
                color: bar.moodColor
                opacity: bar.app.busy ? 0.55 + 0.45 * Math.sin(bar.phase * 6) : 1
            }
            Text {
                text: bridge.connected ? bridge.stateText : (bridge.waking ? "Waking Jarvis up…" : "Jarvis is asleep")
                font.family: Theme.hud; font.capitalization: Font.AllUppercase; font.pixelSize: 12
                font.letterSpacing: 1.6; font.weight: Font.DemiBold
                color: Theme.text
                anchors.verticalCenter: parent.verticalCenter
            }
        }
    }

    // the camera is on. Click it to see what for.
    AbstractButton {
        id: eye
        visible: bridge.connected && !!bridge.camera.on
        anchors.left: pill.right; anchors.leftMargin: 10
        anchors.verticalCenter: parent.verticalCenter
        width: Math.max(38, Math.min(eyeRow.implicitWidth + 24, tab.x - 46 - x)); height: 30
        hoverEnabled: true
        onClicked: bar.app.page = 4
        ToolTip.visible: hovered
        ToolTip.text: "The camera is on: " + (bridge.camera.reason || "")
        ToolTip.delay: 400
        background: HudFrame {
            cut: 8; accentLength: 0
            stroke: Theme.fade(Theme.gold, eye.hovered ? 1 : 0.7)
            fill: Theme.fade(Theme.gold, 0.16)
            fill2: Theme.fade(Theme.gold, 0.06)
        }
        contentItem: Item {
            clip: true
            Row {
                id: eyeRow
                anchors.verticalCenter: parent.verticalCenter
                x: 12
                spacing: 7
                Glyph { text: Theme.glyphs.camera; size: 13; color: Theme.gold; anchors.verticalCenter: parent.verticalCenter }
                Text {
                    text: "Camera on"
                    font.family: Theme.hud; font.capitalization: Font.AllUppercase; font.pixelSize: 11; font.letterSpacing: 1.4; font.weight: Font.DemiBold
                    color: Theme.goldHi
                    anchors.verticalCenter: parent.verticalCenter
                }
            }
        }
    }

    // the name, in a tab hanging from the top edge
    Item {
        id: tab
        width: 380; height: 46
        anchors.horizontalCenter: parent.horizontalCenter
        Shape {
            anchors.fill: parent
            preferredRendererType: Shape.CurveRenderer
            ShapePath {
                strokeColor: Theme.fade(Theme.cyan, 0.55)
                strokeWidth: 1
                fillGradient: LinearGradient {
                    x1: 0; y1: 0; x2: 0; y2: tab.height
                    GradientStop { position: 0; color: "#000B2440" }
                    GradientStop { position: 1; color: "#D90B2440" }
                }
                startX: 0; startY: 0.5
                PathLine { x: tab.width; y: 0.5 }
                PathLine { x: tab.width - 34; y: tab.height - 0.5 }
                PathLine { x: 34; y: tab.height - 0.5 }
                PathLine { x: 0; y: 0.5 }
            }
            ShapePath {
                strokeColor: Theme.cyan
                strokeWidth: 2
                fillColor: "transparent"
                startX: 64; startY: tab.height - 1
                PathLine { x: tab.width - 64; y: tab.height - 1 }
            }
        }
        Text {
            anchors.centerIn: parent
            anchors.verticalCenterOffset: -1
            anchors.horizontalCenterOffset: font.letterSpacing / 2
            text: "JARVIS"
            font.family: Theme.display; font.pixelSize: 22; font.weight: Font.DemiBold; font.letterSpacing: 11
            color: Theme.cyanHi
            layer.enabled: true
            layer.effect: MultiEffect {
                shadowEnabled: true
                shadowColor: Theme.cyan
                shadowBlur: 0.8
                shadowHorizontalOffset: 0
                shadowVerticalOffset: 0
                blurMax: 20
            }
        }
        Repeater {   // little marks either side
            model: 2
            Rectangle {
                required property int index
                width: 26; height: 2
                color: Theme.fade(Theme.cyan, 0.7)
                y: tab.height / 2 - 1
                x: index === 0 ? -34 : tab.width + 8
            }
        }
    }

    // battery, processor, and the window buttons
    Row {
        anchors.right: parent.right; anchors.rightMargin: 14
        anchors.verticalCenter: parent.verticalCenter
        spacing: 4

        component Readout: Row {
            property string glyph: ""
            property string value: ""
            property color tone: Theme.cyan
            spacing: 5
            anchors.verticalCenter: parent ? parent.verticalCenter : undefined
            Glyph { text: parent.glyph; size: 13; color: parent.tone; anchors.verticalCenter: parent.verticalCenter }
            Text {
                text: parent.value
                font.family: Theme.display; font.pointSize: 9.375
                color: Theme.textDim
                anchors.verticalCenter: parent.verticalCenter
            }
        }
        component WinButton: AbstractButton {
            id: wb
            property string glyph: ""
            property bool danger: false
            width: 40; height: 30
            hoverEnabled: true
            background: Rectangle {
                color: wb.down ? Theme.fade(wb.danger ? Theme.bad : Theme.cyan, 0.45)
                     : wb.hovered ? Theme.fade(wb.danger ? Theme.bad : Theme.cyan, 0.25) : "transparent"
            }
            contentItem: Glyph { text: wb.glyph; size: 10; color: wb.hovered ? Theme.text : Theme.textDim }
        }

        Readout {
            visible: bridge.health.battery !== undefined && bridge.health.battery !== null
            glyph: bridge.health.plugged ? Theme.glyphs.charging : Theme.glyphs.battery
            value: (bridge.health.battery || 0) + "%"
            tone: (bridge.health.battery || 100) < 20 && !bridge.health.plugged ? Theme.bad : Theme.cyan
        }
        Item { width: 12; height: 1 }
        Readout {
            visible: bridge.connected
            glyph: Theme.glyphs.cpu
            value: (bridge.health.system_cpu || 0) + "%"
        }
        Item { width: 18; height: 1 }
        WinButton { glyph: Theme.glyphs.minimize; onClicked: bar.app.showMinimized() }
        WinButton {
            glyph: bar.app.maximized ? Theme.glyphs.restore : Theme.glyphs.maximize
            onClicked: bar.app.maximized ? bar.app.showNormal() : bar.app.showMaximized()
        }
        WinButton { glyph: Theme.glyphs.close; danger: true; onClicked: bar.app.close() }
    }
}
