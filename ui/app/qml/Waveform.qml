import QtQuick

// How loud you or Jarvis were, over the last five seconds.
Item {
    id: w
    property var levels: []
    property color tone: Theme.cyan

    Rectangle {
        anchors.verticalCenter: parent.verticalCenter
        width: parent.width; height: 1
        color: Theme.fade(w.tone, 0.25)
    }
    Row {
        anchors.centerIn: parent
        spacing: 2
        Repeater {
            model: 48
            Rectangle {
                required property int index
                width: Math.max(2, (w.width - 47 * 2) / 48)
                height: Math.max(2, (w.levels[index] || 0) * w.height)
                radius: width / 2
                anchors.verticalCenter: parent.verticalCenter
                color: w.tone
                opacity: 0.25 + 0.75 * (index / 47)
            }
        }
    }
}
