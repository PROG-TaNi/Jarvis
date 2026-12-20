import QtQuick

// A panel with a title. What you put inside goes under the title.
Item {
    id: panel
    property string title: ""
    property string glyph: ""
    property color accent: Theme.cyan
    property real padding: 14
    property alias frame: frame
    property alias headerRight: rightSlot.data
    default property alias content: body.data

    HudFrame { id: frame; anchors.fill: parent; accent: panel.accent }

    Row {
        visible: panel.title !== ""
        x: panel.padding; y: 11
        spacing: 8
        Rectangle { width: 3; height: 13; color: panel.accent; anchors.verticalCenter: parent.verticalCenter }
        Glyph {
            text: panel.glyph; visible: panel.glyph !== ""; color: panel.accent; size: 13
            anchors.verticalCenter: parent.verticalCenter
        }
        Text {
            text: panel.title
            font.family: Theme.hud; font.capitalization: Font.AllUppercase; font.pointSize: 9.375
            font.letterSpacing: 2.2; font.weight: Font.DemiBold
            color: Theme.cyanHi
            anchors.verticalCenter: parent.verticalCenter
        }
    }
    Row {
        id: rightSlot
        anchors.right: parent.right; anchors.rightMargin: panel.padding - 2
        y: 5
        height: 26
        spacing: 6
    }
    Rectangle {
        visible: panel.title !== ""
        x: panel.padding; y: 35
        width: panel.width - 2 * panel.padding; height: 1
        gradient: Gradient {
            orientation: Gradient.Horizontal
            GradientStop { position: 0; color: Theme.fade(panel.accent, 0.6) }
            GradientStop { position: 0.6; color: Theme.fade(panel.accent, 0.12) }
            GradientStop { position: 1; color: "transparent" }
        }
    }
    Item {
        id: body
        anchors.fill: parent
        anchors.topMargin: panel.title !== "" ? 45 : panel.padding
        anchors.leftMargin: panel.padding
        anchors.rightMargin: panel.padding
        anchors.bottomMargin: panel.padding - 2
    }
}
