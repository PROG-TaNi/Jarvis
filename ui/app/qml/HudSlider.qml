import QtQuick
import QtQuick.Controls.Basic

// A slider with words at both ends. "committed" fires when you let go.
Column {
    id: s
    property string title: ""
    property string valueText: ""
    property string leftText: ""
    property string rightText: ""
    property alias from: slider.from
    property alias to: slider.to
    property alias stepSize: slider.stepSize
    property alias value: slider.value
    signal committed(real value)

    spacing: 4

    Item {
        width: s.width; height: 18
        Text {
            text: s.title
            font.family: Theme.body; font.pointSize: 10.125
            color: Theme.text
        }
        Text {
            anchors.right: parent.right
            text: s.valueText
            font.family: Theme.display; font.pointSize: 9.375
            color: Theme.cyanHi
        }
    }
    Slider {
        id: slider
        width: s.width
        height: 26
        snapMode: Slider.SnapAlways
        onPressedChanged: if (!pressed) s.committed(value)
        Keys.onReleased: s.committed(value)
        background: Item {
            x: slider.leftPadding
            y: slider.topPadding + slider.availableHeight / 2 - 3
            width: slider.availableWidth
            height: 6
            Rectangle { anchors.fill: parent; color: Theme.fade(Theme.cyan, 0.12) }
            Rectangle { width: slider.visualPosition * parent.width; height: parent.height; color: Theme.cyan; opacity: 0.85 }
        }
        handle: Rectangle {
            x: slider.leftPadding + slider.visualPosition * (slider.availableWidth - width)
            y: slider.topPadding + slider.availableHeight / 2 - height / 2
            width: 14; height: 14
            rotation: 45
            color: slider.pressed ? Theme.cyanHi : Theme.ink
            border.color: Theme.cyanHi
            border.width: 2
        }
    }
    Item {
        width: s.width; height: 14
        Text { text: s.leftText; font.family: Theme.body; font.pixelSize: 11; color: Theme.textFaint }
        Text { anchors.right: parent.right; text: s.rightText; font.family: Theme.body; font.pixelSize: 11; color: Theme.textFaint }
    }
}
