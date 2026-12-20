import QtQuick

// One thing Jarvis did, from its action log.
Item {
    id: row
    required property string time
    required property string icon
    required property string text
    required property string result
    required property string by
    property string filter: ""
    readonly property bool matches: filter === "" || text.toLowerCase().indexOf(filter) >= 0

    width: ListView.view ? ListView.view.width - 8 : 400
    height: matches ? 34 : 0
    visible: matches

    Text {
        id: when
        width: 52
        anchors.verticalCenter: parent.verticalCenter
        text: row.time
        font.family: Theme.display; font.pixelSize: 12
        color: Theme.textFaint
    }
    Glyph {
        id: mark
        anchors.left: when.right
        anchors.verticalCenter: parent.verticalCenter
        width: 26
        text: Theme.glyph(row.icon)
        size: 14
        color: Theme.cyan
    }
    Text {
        anchors.left: mark.right; anchors.leftMargin: 8
        anchors.right: chip.left; anchors.rightMargin: 10
        anchors.verticalCenter: parent.verticalCenter
        text: row.text
        elide: Text.ElideRight
        font.family: Theme.body; font.pixelSize: 13
        color: Theme.text
    }
    Chip {
        id: chip
        anchors.right: parent.right
        anchors.verticalCenter: parent.verticalCenter
        visible: row.result !== ""
        text: Theme.statusWord(row.result)
        tone: Theme.statusColor(row.result)
    }
    Rectangle {
        anchors.bottom: parent.bottom
        width: parent.width; height: 1
        color: Theme.fade(Theme.cyan, 0.07)
    }
}
