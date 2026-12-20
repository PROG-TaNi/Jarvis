import QtQuick

// One task, in a line: for the short list on the home screen.
Item {
    id: row
    required property string title
    required property string status
    required property string detail
    required property var progress
    required property var started
    required property var steps
    readonly property color tone: Theme.statusColor(status)
    readonly property bool running: status === "running" || status === "waiting"

    width: ListView.view ? ListView.view.width : 300
    height: 44

    Glyph {
        id: mark
        x: 2; y: 4
        text: Theme.statusGlyph(row.status)
        size: 14
        color: row.tone
    }
    Text {
        x: 28; y: 2
        width: parent.width - 28 - when.width - 6
        text: row.title
        elide: Text.ElideRight
        font.family: Theme.body; font.pointSize: 10.125
        color: Theme.text
    }
    Text {
        id: when
        anchors.right: parent.right; y: 4
        text: row.running ? Theme.statusWord(row.status) : Theme.ago(row.started)
        font.family: Theme.hud; font.capitalization: Font.AllUppercase; font.pixelSize: 10; font.letterSpacing: 1.2
        color: row.running ? row.tone : Theme.textFaint
    }
    Text {
        x: 28; y: 22
        width: parent.width - 28
        visible: !(row.running && row.progress !== null && row.progress !== undefined)
        text: row.detail !== "" ? row.detail
            : row.steps && row.steps.length ? row.steps.map(s => s.label).join("  ›  ") : Theme.statusWord(row.status)
        elide: Text.ElideRight
        font.family: Theme.body; font.pointSize: 8.625
        color: Theme.textFaint
    }
    Rectangle {
        x: 28; y: 30
        width: parent.width - 28; height: 4
        visible: row.running && row.progress !== null && row.progress !== undefined
        color: Theme.fade(Theme.cyan, 0.12)
        Rectangle { width: parent.width * Math.max(0.02, row.progress || 0); height: parent.height; color: row.tone }
    }
}
