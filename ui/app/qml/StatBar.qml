import QtQuick

// A name, a value, and a bar made of small cells.
Item {
    id: s
    property string label: ""
    property real value: 0
    property string valueText: Math.round(Math.max(0, Math.min(1, value)) * 100) + "%"
    property color tone: value >= 0.9 ? Theme.bad : value >= 0.75 ? Theme.warn : Theme.cyan
    property int segments: 26
    readonly property int lit: Math.round(Math.max(0, Math.min(1, value)) * segments)

    implicitHeight: 32

    Text {
        anchors.left: parent.left; anchors.top: parent.top
        text: s.label
        font.family: Theme.hud; font.capitalization: Font.AllUppercase; font.pixelSize: 11
        font.letterSpacing: 1.6
        color: Theme.textDim
    }
    Text {
        anchors.right: parent.right; anchors.top: parent.top
        text: s.valueText
        font.family: Theme.display; font.pointSize: 9.375
        color: Theme.text
    }
    Row {
        id: cells
        anchors.left: parent.left; anchors.right: parent.right; anchors.bottom: parent.bottom
        height: 7
        spacing: 2
        readonly property real cell: (width - spacing * (s.segments - 1)) / s.segments
        Repeater {
            model: s.segments
            Rectangle {
                required property int index
                width: cells.cell; height: cells.height
                color: index < s.lit ? s.tone : Theme.fade(Theme.cyan, 0.1)
                opacity: index < s.lit ? 0.55 + 0.45 * (index / s.segments) : 1
            }
        }
    }
}
