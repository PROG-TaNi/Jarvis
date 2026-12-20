import QtQuick
import QtQuick.Effects

Column {
    id: c
    property var now: new Date()
    readonly property int hours: now.getHours()
    spacing: 0

    Timer {
        interval: 1000; repeat: true; running: c.visible; triggeredOnStart: true
        onTriggered: c.now = new Date()
    }
    Item {
        anchors.horizontalCenter: parent.horizontalCenter
        width: time.implicitWidth + ampm.implicitWidth + 6
        height: time.implicitHeight
        Text {
            id: time
            text: ((c.hours + 11) % 12 + 1) + ":" + String(c.now.getMinutes()).padStart(2, "0")
            font.family: Theme.display; font.pixelSize: 42; font.weight: Font.Light
            color: Theme.text
            layer.enabled: true
            layer.effect: MultiEffect {
                shadowEnabled: true; shadowColor: Theme.cyan; shadowBlur: 0.7
                shadowHorizontalOffset: 0; shadowVerticalOffset: 0; blurMax: 24
            }
        }
        Text {
            id: ampm
            anchors.left: time.right; anchors.leftMargin: 6
            anchors.baseline: time.baseline
            text: c.hours < 12 ? "AM" : "PM"
            font.family: Theme.display; font.pixelSize: 15; font.letterSpacing: 1
            color: Theme.cyan
        }
    }
    Text {
        anchors.horizontalCenter: parent.horizontalCenter
        text: Qt.formatDate(c.now, "dddd, d MMMM yyyy")
        font.family: Theme.hud; font.capitalization: Font.AllUppercase; font.pixelSize: 12; font.letterSpacing: 2.6
        color: Theme.textDim
    }
}
