import QtQuick
import QtQuick.Controls.Basic

TextField {
    id: f
    color: Theme.text
    placeholderTextColor: Theme.textFaint
    selectionColor: Theme.fade(Theme.cyan, 0.4)
    selectedTextColor: Theme.text
    font.family: Theme.body
    font.pixelSize: 14
    leftPadding: 14
    rightPadding: 14
    implicitHeight: 40
    background: HudFrame {
        cut: 9
        fill: Theme.fade(Theme.ink, 0.72)
        fill2: Theme.fade(Theme.ink, 0.55)
        stroke: f.activeFocus ? Theme.cyan : Theme.line
        accent: f.activeFocus ? Theme.cyanHi : "transparent"
        accentLength: 12
    }
}
