import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

// Documents Jarvis wrote, made or changed for you, and a form to ask for a new one.
Item {
    id: page
    property var app
    function focusTopic() { writer.focusTopic() }

    RowLayout {
        anchors.fill: parent
        spacing: 14

        HudPanel {
            title: "Documents"
            glyph: Theme.glyphs.doc
            accent: Theme.gold
            Layout.fillWidth: true
            Layout.fillHeight: true
            headerRight: HudButton {
                compact: true
                text: "Open the Jarvis folder"
                glyph: Theme.glyphs.folder
                onClicked: bridge.openFolder(bridge.documentsFolder)
            }
            GridView {
                id: grid
                anchors.fill: parent
                anchors.topMargin: 2
                model: bridge.documentModel
                cellWidth: width / Math.max(1, Math.floor(width / 250))
                cellHeight: 150
                clip: true
                boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: HudScrollBar {}
                delegate: DocCard {}
            }
            Text {
                anchors.centerIn: parent
                visible: grid.count === 0
                horizontalAlignment: Text.AlignHCenter
                text: "No documents yet.\nAsk Jarvis to write one, or use the form on the right."
                font.family: Theme.body; font.pixelSize: 13
                color: Theme.textFaint
            }
        }

        WritePanel {
            id: writer
            app: page.app
            Layout.preferredWidth: 320
            Layout.maximumWidth: 320
            Layout.fillHeight: true
        }
    }
}
