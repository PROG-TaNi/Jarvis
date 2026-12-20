import QtQuick
import QtQuick.Controls.Basic

// What you and Jarvis said, newest at the bottom. Kept only while Jarvis runs; never saved.
Item {
    id: chat

    ListView {
        id: list
        anchors.fill: parent
        model: bridge.chatModel
        spacing: 12
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: HudScrollBar {}
        property bool stick: true
        onMovementEnded: stick = atYEnd
        onCountChanged: if (stick) Qt.callLater(positionViewAtEnd)
        onContentHeightChanged: if (stick) Qt.callLater(positionViewAtEnd)
        Component.onCompleted: positionViewAtEnd()

        delegate: Item {
            id: line
            required property string who
            required property string text
            required property string time
            required property string meta
            readonly property color tone: who === "you" ? Theme.gold : who === "jarvis" ? Theme.cyan : Theme.textFaint
            width: ListView.view.width - 8
            height: col.implicitHeight

            Rectangle { width: 2; height: parent.height; color: Theme.fade(line.tone, 0.55) }
            Column {
                id: col
                x: 10
                width: parent.width - 10
                spacing: 3
                Row {
                    spacing: 8
                    Text {
                        text: line.who === "you" ? "YOU" : line.who === "jarvis" ? "JARVIS" : "NOTE"
                        font.family: Theme.hud; font.pointSize: 7.875; font.letterSpacing: 2; font.weight: Font.DemiBold
                        color: line.tone
                    }
                    Text {
                        text: line.time
                        font.family: Theme.display; font.pointSize: 7.875
                        color: Theme.textFaint
                    }
                    Text {
                        visible: line.meta !== ""
                        text: line.meta
                        font.family: Theme.display; font.pointSize: 7.875
                        color: Theme.textFaint
                    }
                }
                Text {
                    width: parent.width
                    text: line.text
                    wrapMode: Text.Wrap
                    textFormat: Text.PlainText
                    font.family: Theme.body
                    font.pixelSize: line.who === "note" ? 12 : 14
                    font.italic: line.who === "note"
                    color: line.who === "note" ? Theme.textDim : Theme.text
                    lineHeight: 1.1
                }
            }
        }
    }
    Text {
        anchors.centerIn: parent
        width: parent.width - 20
        visible: list.count === 0
        horizontalAlignment: Text.AlignHCenter
        wrapMode: Text.Wrap
        text: "What you and Jarvis say shows up here.\nIt isn't saved anywhere."
        font.family: Theme.body; font.pointSize: 9.375
        color: Theme.textFaint
    }
}
