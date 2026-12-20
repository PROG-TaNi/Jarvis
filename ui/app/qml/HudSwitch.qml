import QtQuick
import QtQuick.Controls.Basic

Switch {
    id: sw
    property string hint: ""

    implicitHeight: Math.max(34, words.implicitHeight + 8)
    hoverEnabled: true
    padding: 0
    spacing: 0

    indicator: Rectangle {
        implicitWidth: 42; implicitHeight: 20
        x: sw.width - width
        y: (sw.height - height) / 2
        radius: 2
        color: sw.checked ? Theme.fade(Theme.cyan, 0.28) : Theme.fade(Theme.ink, 0.6)
        border.color: sw.checked ? Theme.cyan : sw.hovered ? Theme.fade(Theme.cyan, 0.7) : Theme.line
        Rectangle {
            x: sw.checked ? parent.width - width - 3 : 3
            y: 3
            width: 14; height: 14; radius: 1
            color: sw.checked ? Theme.cyanHi : Theme.textFaint
            Behavior on x { NumberAnimation { duration: 120 } }
        }
    }
    contentItem: Column {
        id: words
        rightPadding: 56
        spacing: 2
        Text {
            width: sw.width - 56
            text: sw.text
            wrapMode: Text.Wrap
            font.family: Theme.body; font.pointSize: 10.125
            color: Theme.text
        }
        Text {
            width: sw.width - 56
            visible: sw.hint !== ""
            text: sw.hint
            wrapMode: Text.Wrap
            font.family: Theme.body; font.pointSize: 8.625
            color: Theme.textFaint
        }
    }
}
