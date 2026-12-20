import QtQuick
import QtQuick.Layouts

// One of the voices on this laptop: listen to it, or use it.
Item {
    id: v
    required property string name
    required property string label
    required property string about
    required property string gender
    required property string language
    property string current: ""
    readonly property bool inUse: current === name

    implicitHeight: 54

    HudFrame {
        anchors.fill: parent
        cut: 8
        accentLength: 0
        stroke: v.inUse ? Theme.fade(Theme.gold, 0.8) : Theme.line
        fill: v.inUse ? Theme.fade(Theme.gold, 0.1) : Theme.fade(Theme.ink, 0.4)
        fill2: v.inUse ? Theme.fade(Theme.gold, 0.04) : Theme.fade(Theme.ink, 0.25)
    }
    RowLayout {
        anchors.fill: parent
        anchors.leftMargin: 12
        anchors.rightMargin: 9
        spacing: 9
        Glyph { text: Theme.glyphs.voice; size: 16; color: v.inUse ? Theme.gold : Theme.cyan }
        Column {
            Layout.fillWidth: true
            spacing: 1
            Text {
                width: parent.width
                text: v.label + (v.gender ? "   ·   " + v.gender : "")
                elide: Text.ElideRight
                font.family: Theme.body; font.pointSize: 10.125; font.weight: Font.DemiBold
                color: Theme.text
            }
            Text {
                width: parent.width
                text: v.about
                elide: Text.ElideRight
                font.family: Theme.body; font.pointSize: 8.625
                color: Theme.textDim
            }
        }
        HudButton { compact: true; glyph: Theme.glyphs.play; tip: "Hear this voice"; onClicked: bridge.previewVoice(v.name) }
        HudButton {
            compact: true
            text: v.inUse ? "In use" : "Use"
            tone: v.inUse ? Theme.gold : Theme.cyan
            solid: v.inUse
            enabled: !v.inUse
            onClicked: bridge.setSetting("tts.voices." + v.language, v.name)
        }
    }
}
