import QtQuick
import QtQuick.Controls.Basic

// A round button in the dock at the bottom, with its name underneath.
AbstractButton {
    id: d
    property string glyph: ""
    property bool selected: false
    property int badge: 0

    implicitWidth: 86
    implicitHeight: 76
    hoverEnabled: true
    focusPolicy: Qt.TabFocus
    background: null

    contentItem: Item {
        Rectangle {
            id: halo
            width: 54; height: 54; radius: 27
            anchors.horizontalCenter: parent.horizontalCenter
            color: "transparent"
            border.color: Theme.fade(Theme.cyan, d.selected ? 0.6 : d.hovered ? 0.32 : 0.14)
            border.width: 1
            Rectangle {
                anchors.centerIn: parent
                width: 44; height: 44; radius: 22
                gradient: Gradient {
                    GradientStop { position: 0; color: Theme.fade(Theme.cyan, d.selected ? 0.34 : d.hovered ? 0.18 : 0.07) }
                    GradientStop { position: 1; color: Theme.fade("#06182C", 0.92) }
                }
                border.color: d.selected ? Theme.cyanHi : Theme.fade(Theme.cyan, d.hovered || d.visualFocus ? 0.85 : 0.5)
                border.width: d.selected ? 2 : 1
                Glyph { anchors.centerIn: parent; text: d.glyph; size: 18; color: d.selected ? Theme.cyanHi : Theme.cyan }
            }
            Rectangle {
                visible: d.badge > 0
                anchors.right: parent.right; anchors.top: parent.top; anchors.rightMargin: -3
                width: Math.max(18, count.implicitWidth + 8); height: 18; radius: 9
                color: Theme.gold
                Text {
                    id: count
                    anchors.centerIn: parent
                    text: d.badge
                    font.family: Theme.display; font.pixelSize: 11; font.weight: Font.DemiBold
                    color: Theme.ink
                }
            }
        }
        Text {
            anchors.horizontalCenter: parent.horizontalCenter
            anchors.top: halo.bottom; anchors.topMargin: 5
            text: d.text
            font.family: Theme.hud; font.capitalization: Font.AllUppercase; font.pointSize: 7.875
            font.letterSpacing: 1.6; font.weight: Font.DemiBold
            color: d.selected ? Theme.cyanHi : Theme.textDim
        }
    }
}
