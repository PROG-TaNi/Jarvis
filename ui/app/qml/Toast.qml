import QtQuick

// A short message that goes away by itself.
Item {
    id: toast
    width: Math.min(620, label.implicitWidth + 44)
    height: 38
    opacity: 0
    visible: opacity > 0

    function show(text) {
        label.text = text
        opacity = 1
        hide.restart()
    }

    Behavior on opacity { NumberAnimation { duration: 220 } }
    Timer { id: hide; interval: 3800; onTriggered: toast.opacity = 0 }

    HudFrame {
        anchors.fill: parent
        cut: 9
        stroke: Theme.fade(Theme.gold, 0.75)
        accent: Theme.gold
        accentLength: 12
        fill: "#E60B1A2E"
        fill2: "#E6081424"
    }
    Text {
        id: label
        anchors.centerIn: parent
        width: Math.min(implicitWidth, 580)
        elide: Text.ElideRight
        font.family: Theme.body; font.pointSize: 10.125
        color: Theme.text
    }
}
