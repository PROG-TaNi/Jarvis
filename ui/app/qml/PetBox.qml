import QtQuick
import QtQuick.Window

// Where you type to the pet, and say what to do with a file you dropped on it. Esc, or a click somewhere else, closes it.
Window {
    id: b
    property var owner
    readonly property bool holding: pet.files.length > 0

    function open(text) {
        field.text = text || ""
        visible = true
        raise(); requestActivate()
        field.forceActiveFocus()
    }
    function shut() { visible = false; field.clear(); pet.letGo() }
    function send(words) {
        if (words.trim() === "") return
        pet.ask(words)
        shut()
    }

    title: "Type to the Jarvis pet"
    flags: Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.NoDropShadowWindowHint
    color: "transparent"
    visible: false
    width: 340
    height: Math.ceil(inside.height + 24)
    x: Math.round(Math.max(owner.Screen.virtualX + 6, Math.min(owner.x + (owner.width - width) / 2, owner.Screen.virtualX + owner.Screen.width - width - 6)))
    y: Math.round(owner.y - height + owner.height * 0.08 > owner.Screen.virtualY + 4 ? owner.y - height + owner.height * 0.08 : owner.y + owner.height * 0.94)
    onActiveChanged: if (!active && visible) leaving.restart(); else leaving.stop()
    Timer { id: leaving; interval: 250; onTriggered: if (!b.active) b.shut() }

    HudFrame { anchors.fill: parent; cut: 10; fill: "#F80B2138"; fill2: "#F8061426"; stroke: Theme.fade(Theme.cyan, 0.65) }
    Column {
        id: inside
        x: 12; y: 12
        width: b.width - 24
        spacing: 8
        Text {
            visible: b.holding
            width: parent.width
            text: pet.files.join(", ")
            elide: Text.ElideMiddle
            font.family: Theme.body; font.pixelSize: 13
            color: Theme.goldHi
        }
        Row {
            visible: b.holding && pet.offers.length > 0
            spacing: 8
            Repeater {
                model: pet.offers
                HudButton {
                    required property var modelData
                    compact: true; text: modelData.label
                    onClicked: if (modelData.words.endsWith(" ")) { field.text = modelData.words; field.forceActiveFocus() } else b.send(modelData.words)
                }
            }
        }
        HudField {
            id: field
            objectName: "petField"
            width: parent.width
            placeholderText: b.holding ? "What should I do with it?" : bridge.connected ? "Type to Jarvis…" : "Jarvis is asleep. Click the orb to wake it."
            onAccepted: b.send(text)
            Keys.onEscapePressed: b.shut()
        }
    }
}
