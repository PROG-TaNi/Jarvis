import QtQuick
import QtQuick.Window

// What the pet says: Jarvis's words while it's talking, what it's doing, and its questions with Yes and No.
// It never takes the keyboard away from the window you're working in.
Window {
    id: b
    property var owner
    property bool hidden: false
    readonly property var q: bridge.connected ? bridge.question : null
    readonly property bool working: bridge.connected && bridge.state === "acting"
    property string words: ""
    property bool settled: previewMode   // what was said before the pet came, or before Jarvis started again, isn't said again
    property string before: ""
    function latest() { const last = bridge.lastLine; return last && last.who === "jarvis" ? last.text : "" }
    property real now: Date.now() / 1000
    readonly property string shown: q ? q.text : words !== "" ? words : working ? bridge.stateText : ""

    title: "What the Jarvis pet says"
    flags: Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowDoesNotAcceptFocus | Qt.NoDropShadowWindowHint
    color: "transparent"
    visible: owner.visible && !hidden && shown !== "" && (!!q || pet.talks)
    width: 312
    height: Math.ceil(inside.height + 26)
    x: Math.round(Math.max(owner.Screen.virtualX + 6, Math.min(owner.x + (owner.width - width) / 2, owner.Screen.virtualX + owner.Screen.width - width - 6)))
    y: Math.round(owner.y - height + owner.height * 0.08 > owner.Screen.virtualY + 4 ? owner.y - height + owner.height * 0.08 : owner.y + owner.height * 0.94)

    Connections {
        target: bridge
        function onConnectedChanged() { if (!previewMode) { b.settled = false; b.words = ""; settle.restart() } }
        function onChanged() {
            if (!b.settled) return
            const last = bridge.lastLine, text = b.latest()
            if (text !== b.before) { b.before = text; b.words = text; if (text !== "") away.restart() }
            else if (bridge.state === "speaking" && b.words !== "") away.restart()
            else if (last && last.who === "you") b.words = ""
        }
    }
    Timer { id: settle; interval: 700; running: !previewMode; onTriggered: { b.before = b.latest(); b.settled = true } }
    Timer { id: away; interval: 3500 + Math.min(9000, b.words.length * 45); onTriggered: b.words = "" }
    Timer { interval: 100; repeat: true; running: b.visible && !!b.q; onTriggered: b.now = Date.now() / 1000 }

    HudFrame {
        anchors.fill: parent
        cut: 10
        fill: "#F50B2138"; fill2: "#F5061426"
        stroke: Theme.fade(b.q ? Theme.gold : Theme.cyan, 0.65)
        accent: b.q ? Theme.gold : Theme.cyan
    }
    MouseArea { anchors.fill: parent; enabled: !b.q; onClicked: b.words = "" }
    Column {
        id: inside
        x: 16; y: 13
        width: b.width - 32
        spacing: 9
        Text {
            width: parent.width
            text: b.shown
            wrapMode: Text.Wrap; maximumLineCount: 7; elide: Text.ElideRight
            font.family: Theme.body; font.pixelSize: 14
            color: Theme.text
        }
        Rectangle {
            visible: !!b.q
            width: parent.width; height: 3; color: Theme.fade(Theme.gold, 0.15)
            Rectangle { height: 3; color: Theme.gold; width: b.q ? parent.width * Math.max(0, Math.min(1, (b.q.until - b.now) / b.q.seconds)) : 0 }
        }
        Row {
            visible: !!b.q
            spacing: 8
            HudButton { compact: true; text: "Yes, do it"; glyph: Theme.glyphs.check; tone: Theme.good; solid: true; onClicked: bridge.answer(true) }
            HudButton { compact: true; text: "No"; glyph: Theme.glyphs.cancel; tone: Theme.bad; onClicked: bridge.answer(false) }
        }
    }
}
