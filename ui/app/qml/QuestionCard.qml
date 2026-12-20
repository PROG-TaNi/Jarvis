import QtQuick
import QtQuick.Layouts

// Jarvis asks before anything risky. Answer here, or just say yes or no.
HudPanel {
    id: card
    readonly property var q: bridge.question
    property real now: Date.now() / 1000

    title: "Jarvis needs your yes"
    glyph: Theme.glyphs.shield
    accent: Theme.gold
    visible: !!q && bridge.connected
    height: 148
    frame.fill: "#F00F2238"
    frame.fill2: "#F00A1828"
    frame.stroke: Theme.fade(Theme.gold, 0.8)

    Timer {
        interval: 100; repeat: true; running: card.visible
        onTriggered: card.now = Date.now() / 1000
    }
    ColumnLayout {
        anchors.fill: parent
        spacing: 10
        Text {
            Layout.fillWidth: true
            text: card.q ? card.q.text : ""
            wrapMode: Text.Wrap
            maximumLineCount: 2
            elide: Text.ElideRight
            font.family: Theme.body; font.pixelSize: 16
            color: Theme.text
        }
        Rectangle {
            Layout.fillWidth: true
            height: 3
            color: Theme.fade(Theme.gold, 0.15)
            Rectangle {
                height: parent.height
                color: Theme.gold
                width: card.q ? parent.width * Math.max(0, Math.min(1, (card.q.until - card.now) / card.q.seconds)) : 0
            }
        }
        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            HudButton { text: "Yes, do it"; glyph: Theme.glyphs.check; tone: Theme.good; solid: true; onClicked: bridge.answer(true) }
            HudButton { text: "No"; glyph: Theme.glyphs.cancel; tone: Theme.bad; onClicked: bridge.answer(false) }
            Text {
                Layout.fillWidth: true
                horizontalAlignment: Text.AlignRight
                text: "…or just say yes or no. Silence means no."
                elide: Text.ElideRight
                font.family: Theme.body; font.pointSize: 8.625
                color: Theme.textFaint
            }
        }
    }
}
