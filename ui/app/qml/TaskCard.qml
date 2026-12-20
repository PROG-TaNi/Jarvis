import QtQuick
import QtQuick.Layouts

// One task in full: every step Jarvis took, its files, and what it said.
Item {
    id: card
    required property string uid
    required property string title
    required property string kind
    required property string status
    required property string detail
    required property var progress
    required property var started
    required property var ended
    required property var steps
    required property var files
    required property string answer
    property bool shown: true
    readonly property color tone: Theme.statusColor(status)
    readonly property bool running: status === "running" || status === "waiting"

    width: ListView.view ? ListView.view.width - 10 : 400
    height: shown ? box.implicitHeight + 26 : 0
    visible: shown

    HudFrame {
        anchors.fill: parent
        cut: 10
        accent: card.tone
        accentLength: 16
        stroke: Theme.fade(card.tone, card.running ? 0.6 : 0.3)
    }
    ColumnLayout {
        id: box
        x: 16; y: 13
        width: parent.width - 32
        spacing: 7

        RowLayout {
            Layout.fillWidth: true
            spacing: 10
            Glyph {
                text: card.kind === "document" ? Theme.glyphs.doc : card.kind === "recording" ? Theme.glyphs.mic : Theme.glyphs.spark
                size: 16
                color: card.tone
            }
            Text {
                Layout.fillWidth: true
                text: card.title
                elide: Text.ElideRight
                font.family: Theme.body; font.pixelSize: 15; font.weight: Font.DemiBold
                color: Theme.text
            }
            Chip { text: Theme.statusWord(card.status); tone: card.tone }
        }
        Text {
            text: Theme.ago(card.started)
                + (card.ended && card.started ? "  ·  took " + Theme.duration(card.ended - card.started) : "")
            font.family: Theme.display; font.pointSize: 8.625
            color: Theme.textFaint
        }
        Rectangle {
            Layout.fillWidth: true
            visible: card.running && card.progress !== null && card.progress !== undefined
            height: 4
            color: Theme.fade(Theme.cyan, 0.12)
            Rectangle { width: parent.width * Math.max(0.02, card.progress || 0); height: parent.height; color: card.tone }
        }
        Text {
            Layout.fillWidth: true
            visible: card.detail !== ""
            text: card.detail
            wrapMode: Text.Wrap
            font.family: Theme.body; font.pointSize: 9.375
            color: Theme.textDim
        }
        Repeater {
            model: card.steps
            RowLayout {
                Layout.fillWidth: true
                spacing: 9
                Rectangle { width: 6; height: 6; radius: 3; color: Theme.statusColor(modelData.status) }
                Glyph { text: Theme.glyph(modelData.icon); size: 12.5; color: Theme.textDim }
                Text {
                    text: modelData.label
                    font.family: Theme.body; font.pointSize: 9.375
                    color: Theme.text
                }
                Text {
                    Layout.fillWidth: true
                    text: modelData.text || ""
                    elide: Text.ElideRight
                    font.family: Theme.body; font.pixelSize: 12
                    color: Theme.textFaint
                }
                Text {
                    text: Theme.statusWord(modelData.status)
                    font.family: Theme.hud; font.capitalization: Font.AllUppercase; font.pointSize: 7.125; font.letterSpacing: 1.1
                    color: Theme.statusColor(modelData.status)
                }
            }
        }
        Repeater {
            model: card.files
            RowLayout {
                Layout.fillWidth: true
                spacing: 8
                Glyph { text: Theme.glyphs.doc; size: 13; color: Theme.gold }
                Text {
                    Layout.fillWidth: true
                    text: modelData.split(/[\\/]/).pop()
                    elide: Text.ElideMiddle
                    font.family: Theme.body; font.pointSize: 9.375
                    color: Theme.goldHi
                }
                HudButton { compact: true; text: "Open"; onClicked: bridge.openPath(modelData) }
                HudButton { compact: true; glyph: Theme.glyphs.folder; tip: "Show in its folder"; onClicked: bridge.showInFolder(modelData) }
            }
        }
        Text {
            Layout.fillWidth: true
            visible: card.answer !== ""
            text: "“" + card.answer + "”"
            wrapMode: Text.Wrap
            maximumLineCount: 3
            elide: Text.ElideRight
            font.family: Theme.body; font.pointSize: 9.375; font.italic: true
            color: Theme.cyanHi
        }
        HudButton {
            visible: card.running
            compact: true
            text: "Stop it"
            glyph: Theme.glyphs.stop
            tone: Theme.bad
            onClicked: bridge.cancelTask(card.uid)
        }
    }
}
