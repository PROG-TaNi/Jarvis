import QtQuick
import QtQuick.Layouts

// One document, as a card in the Documents screen.
Item {
    id: doc
    required property string path
    required property string name
    required property string kind
    required property string how
    required property var at
    required property var words
    required property var about
    required property var exists
    readonly property bool written: how === "written"

    width: GridView.view ? GridView.view.cellWidth : 260
    height: GridView.view ? GridView.view.cellHeight : 150

    HudFrame {
        anchors.fill: parent
        anchors.margins: 5
        cut: 10
        accent: doc.written ? Theme.gold : Theme.cyan
        accentLength: 16
        stroke: Theme.fade(doc.written ? Theme.gold : Theme.cyan, hover.containsMouse ? 0.8 : 0.35)
    }
    MouseArea {
        id: hover
        anchors.fill: parent
        hoverEnabled: true
        acceptedButtons: Qt.NoButton
    }
    ColumnLayout {
        anchors.fill: parent
        anchors.margins: 18
        anchors.topMargin: 16
        spacing: 5
        opacity: doc.exists === false ? 0.5 : 1
        RowLayout {
            Layout.fillWidth: true
            spacing: 10
            Glyph { text: Theme.kindGlyph(doc.kind); size: 22; color: doc.written ? Theme.gold : Theme.cyan }
            Text {
                Layout.fillWidth: true
                text: doc.name
                elide: Text.ElideMiddle
                font.family: Theme.body; font.pixelSize: 14; font.weight: Font.DemiBold
                color: Theme.text
            }
        }
        Row {
            spacing: 6
            Chip { text: doc.how; tone: doc.written ? Theme.gold : Theme.cyan }
            Chip { visible: !!doc.words; text: (doc.words || 0) + " words"; tone: Theme.textDim }
            Chip { visible: doc.exists === false; text: "moved or deleted"; tone: Theme.bad }
        }
        Text {
            Layout.fillWidth: true
            text: doc.about || ""
            visible: text !== ""
            elide: Text.ElideRight
            font.family: Theme.body; font.pixelSize: 12
            color: Theme.textDim
        }
        Item { Layout.fillHeight: true }
        RowLayout {
            Layout.fillWidth: true
            spacing: 6
            Text {
                Layout.fillWidth: true
                text: Theme.ago(doc.at)
                font.family: Theme.display; font.pointSize: 8.625
                color: Theme.textFaint
            }
            HudButton { compact: true; text: "Open"; enabled: doc.exists !== false; onClicked: bridge.openPath(doc.path) }
            HudButton { compact: true; glyph: Theme.glyphs.folder; tip: "Show in its folder"; onClicked: bridge.showInFolder(doc.path) }
        }
    }
}
