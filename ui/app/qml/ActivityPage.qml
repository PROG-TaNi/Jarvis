import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

// Everything Jarvis did, from its action log (logs/actions.log), newest first.
Item {
    id: page
    property var app

    HudPanel {
        anchors.fill: parent
        title: "Activity"
        glyph: Theme.glyphs.activity
        headerRight: [
            HudField {
                id: search
                width: 220
                implicitHeight: 28
                font.pointSize: 9.375
                placeholderText: "Find…"
                anchors.verticalCenter: parent.verticalCenter
            },
            HudButton {
                anchors.verticalCenter: parent.verticalCenter
                compact: true
                text: "Open the log folder"
                glyph: Theme.glyphs.folder
                onClicked: bridge.openLogs()
            }
        ]
        ListView {
            id: list
            anchors.fill: parent
            model: bridge.activityModel
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: HudScrollBar {}
            section.property: "day"
            section.delegate: Item {
                required property string section
                width: ListView.view.width
                height: 34
                Text {
                    anchors.bottom: parent.bottom; anchors.bottomMargin: 6
                    text: section
                    font.family: Theme.hud; font.capitalization: Font.AllUppercase; font.pointSize: 8.625
                    font.letterSpacing: 2; font.weight: Font.DemiBold
                    color: Theme.cyanHi
                }
            }
            delegate: ActivityRow { filter: search.text.trim().toLowerCase() }
        }
        Text {
            anchors.centerIn: parent
            visible: list.count === 0
            text: "Nothing yet."
            font.family: Theme.body; font.pixelSize: 13
            color: Theme.textFaint
        }
    }
}
