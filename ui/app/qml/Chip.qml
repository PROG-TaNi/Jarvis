import QtQuick

// A small coloured label, e.g. DONE or WRITTEN.
Rectangle {
    id: chip
    property alias text: label.text
    property color tone: Theme.cyan

    implicitWidth: label.implicitWidth + 14
    implicitHeight: 18
    radius: 2
    color: Theme.fade(tone, 0.14)
    border.color: Theme.fade(tone, 0.6)
    border.width: 1

    Text {
        id: label
        anchors.centerIn: parent
        font.family: Theme.hud; font.capitalization: Font.AllUppercase; font.pixelSize: 10
        font.letterSpacing: 1.2; font.weight: Font.DemiBold
        color: Qt.lighter(chip.tone, 1.1)
    }
}
