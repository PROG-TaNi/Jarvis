import QtQuick

// One document, in a line: for the short list on the home screen. Click to open it.
Item {
    id: doc
    required property string path
    required property string name
    required property string kind
    required property string how
    required property var at
    required property var words
    required property var exists

    width: ListView.view ? ListView.view.width : 300
    height: 42
    opacity: exists === false ? 0.45 : 1

    Rectangle {
        anchors.fill: parent
        color: Theme.fade(Theme.cyan, hover.containsMouse ? 0.08 : 0)
    }
    MouseArea {
        id: hover
        anchors.fill: parent
        hoverEnabled: true
        cursorShape: Qt.PointingHandCursor
        onClicked: bridge.openPath(doc.path)
    }
    Glyph {
        x: 4; anchors.verticalCenter: parent.verticalCenter
        text: Theme.kindGlyph(doc.kind)
        size: 18
        color: doc.how === "written" ? Theme.gold : Theme.cyan
    }
    Column {
        x: 32
        anchors.verticalCenter: parent.verticalCenter
        width: parent.width - 32 - folderButton.width - 6
        spacing: 1
        Text {
            width: parent.width
            text: doc.name
            elide: Text.ElideMiddle
            font.family: Theme.body; font.pixelSize: 13
            color: Theme.text
        }
        Text {
            width: parent.width
            text: (doc.words ? doc.words + " words  ·  " : "") + doc.how + "  ·  " + Theme.ago(doc.at)
            elide: Text.ElideRight
            font.family: Theme.body; font.pixelSize: 11
            color: Theme.textFaint
        }
    }
    HudButton {
        id: folderButton
        anchors.right: parent.right
        anchors.verticalCenter: parent.verticalCenter
        compact: true
        glyph: Theme.glyphs.folder
        tip: "Show in its folder"
        onClicked: bridge.showInFolder(doc.path)
    }
}
