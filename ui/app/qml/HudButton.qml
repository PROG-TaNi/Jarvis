import QtQuick
import QtQuick.Controls.Basic

AbstractButton {
    id: b
    property string glyph: ""
    property color tone: Theme.cyan
    property bool solid: false
    property bool compact: false
    property string tip: ""

    implicitHeight: compact ? 26 : 34
    implicitWidth: Math.max(implicitHeight, row.implicitWidth + (text !== "" ? (compact ? 18 : 28) : 0))
    hoverEnabled: true
    focusPolicy: Qt.TabFocus
    opacity: enabled ? 1 : 0.4
    ToolTip.visible: tip !== "" && hovered
    ToolTip.text: tip
    ToolTip.delay: 500

    background: HudFrame {
        cut: b.compact ? 6 : 8
        accentLength: 0
        fill: Theme.fade(b.tone, b.solid ? (b.down ? 0.52 : b.hovered ? 0.4 : 0.28) : (b.down ? 0.26 : b.hovered ? 0.16 : 0.05))
        fill2: Theme.fade(b.tone, b.solid ? (b.down ? 0.42 : b.hovered ? 0.3 : 0.16) : (b.down ? 0.2 : b.hovered ? 0.1 : 0.02))
        stroke: Theme.fade(b.tone, b.hovered || b.visualFocus ? 0.95 : 0.55)
    }
    contentItem: Item {
        implicitWidth: row.implicitWidth
        implicitHeight: row.implicitHeight
        Row {
            id: row
            anchors.centerIn: parent
            spacing: 7
            Glyph {
                text: b.glyph; visible: b.glyph !== ""
                size: b.compact ? 11.5 : 13.5
                color: b.solid ? Theme.text : b.tone
                anchors.verticalCenter: parent.verticalCenter
            }
            Text {
                text: b.text; visible: b.text !== ""
                font.family: Theme.hud; font.capitalization: Font.AllUppercase
                font.pixelSize: b.compact ? 11 : 13; font.letterSpacing: 1.4; font.weight: Font.DemiBold
                color: b.solid ? Theme.text : Qt.lighter(b.tone, 1.15)
                anchors.verticalCenter: parent.verticalCenter
            }
        }
    }
}
