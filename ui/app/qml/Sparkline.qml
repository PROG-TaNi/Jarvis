import QtQuick

// Thin bars, oldest on the left: e.g. Jarvis's processor use over the last minute.
Item {
    id: sp
    property var values: []
    property color tone: Theme.gold
    property real floor: 4
    readonly property real peak: Math.max(floor, Math.max.apply(null, values.length ? values : [0]))

    Row {
        anchors.fill: parent
        spacing: 1
        Repeater {
            model: sp.values.length
            Rectangle {
                required property int index
                width: Math.max(1, (sp.width - (sp.values.length - 1)) / Math.max(1, sp.values.length))
                height: Math.max(1, sp.values[index] / sp.peak * sp.height)
                anchors.bottom: parent.bottom
                color: sp.tone
                opacity: 0.3 + 0.7 * index / Math.max(1, sp.values.length)
            }
        }
    }
}
