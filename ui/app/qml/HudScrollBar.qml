import QtQuick
import QtQuick.Controls.Basic

ScrollBar {
    id: sb
    policy: ScrollBar.AsNeeded
    visible: size < 1
    contentItem: Rectangle {
        implicitWidth: 3
        radius: 1.5
        color: Theme.fade(Theme.cyan, sb.pressed ? 0.85 : sb.hovered ? 0.6 : 0.35)
    }
    background: null
}
