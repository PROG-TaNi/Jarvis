import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

// Jarvis's notebook: facts about you on the left, things to remember on the right. Click a line to change it.
Item {
    id: page
    property var app

    function keep(uid, about, text) { if (text.trim() !== "") bridge.keepNote(uid, about, text) }

    component Entry: Item {
        id: entry
        property string uid: ""
        property string about: ""
        property string words: ""
        width: ListView.view ? ListView.view.width - 10 : 0
        height: about !== "" ? 58 : Math.max(44, field.implicitHeight + 12)

        Text {
            id: label
            visible: entry.about !== ""
            x: 12; y: 6
            text: entry.about
            font.family: Theme.hud; font.capitalization: Font.AllUppercase; font.pixelSize: 11; font.letterSpacing: 1.4
            color: Theme.gold
        }
        TextArea {
            id: field
            objectName: "noteText"
            x: 4; width: parent.width - 42
            y: label.visible ? 18 : 4
            text: entry.words
            wrapMode: label.visible ? TextEdit.NoWrap : TextEdit.Wrap
            font.family: Theme.body; font.pixelSize: 14
            color: Theme.text
            selectionColor: Theme.fade(Theme.cyan, 0.4); selectedTextColor: Theme.text
            selectByMouse: true
            padding: 8
            background: Rectangle { color: field.activeFocus ? Theme.fade(Theme.ink, 0.7) : "transparent"; border.color: field.activeFocus ? Theme.cyan : "transparent"; radius: 2 }
            onEditingFinished: if (text.trim() !== "" && text !== entry.words) page.keep(entry.uid, entry.about, text); else text = Qt.binding(() => entry.words)
            Keys.onReturnPressed: focus = false
            Keys.onEnterPressed: focus = false
        }
        HudButton {
            anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
            compact: true; glyph: Theme.glyphs.trash; tone: Theme.textDim; tip: "Delete this"
            onClicked: bridge.dropNote(entry.uid)
        }
        Rectangle { anchors { left: parent.left; right: parent.right; bottom: parent.bottom } height: 1; color: Theme.fade(Theme.cyan, 0.12) }
    }

    RowLayout {
        anchors.fill: parent
        spacing: 14

        HudPanel {
            title: "About you"
            glyph: Theme.glyphs.face
            accent: Theme.gold
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.preferredWidth: 10
            ColumnLayout {
                anchors.fill: parent
                spacing: 8
                ListView {
                    Layout.fillWidth: true; Layout.fillHeight: true
                    model: bridge.factModel
                    clip: true
                    boundsBehavior: Flickable.StopAtBounds
                    ScrollBar.vertical: HudScrollBar {}
                    delegate: Entry {
                        required property var model
                        uid: model.uid; about: model.about; words: model.text
                    }
                    Text {
                        anchors.centerIn: parent; width: parent.width - 40
                        visible: parent.count === 0
                        horizontalAlignment: Text.AlignHCenter; wrapMode: Text.Wrap
                        text: "Nothing yet. Say \"My name is …\", or fill it in below."
                        font.family: Theme.body; font.pixelSize: 13; color: Theme.textFaint
                    }
                }
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 8
                    HudField { id: newAbout; objectName: "newAbout"; Layout.preferredWidth: 110; placeholderText: "Hobby"; onAccepted: newFact.forceActiveFocus() }
                    HudField { id: newFact; objectName: "newFact"; Layout.fillWidth: true; placeholderText: "Cricket"; onAccepted: add.clicked() }
                    HudButton {
                        id: add
                        glyph: Theme.glyphs.add; tip: "Add this"
                        enabled: newAbout.text.trim() !== "" && newFact.text.trim() !== ""
                        onClicked: if (enabled) { page.keep("", newAbout.text, newFact.text); newAbout.clear(); newFact.clear() }
                    }
                }
            }
        }

        HudPanel {
            title: "Remember this"
            glyph: Theme.glyphs.note
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.preferredWidth: 12
            ColumnLayout {
                anchors.fill: parent
                spacing: 8
                ListView {
                    Layout.fillWidth: true; Layout.fillHeight: true
                    model: bridge.noteModel
                    clip: true
                    boundsBehavior: Flickable.StopAtBounds
                    ScrollBar.vertical: HudScrollBar {}
                    delegate: Entry {
                        required property var model
                        uid: model.uid; words: model.text
                    }
                    Text {
                        anchors.centerIn: parent; width: parent.width - 40
                        visible: parent.count === 0
                        horizontalAlignment: Text.AlignHCenter; wrapMode: Text.Wrap
                        text: "Say \"Remember that the spare key is with Rohan\", and ask for it whenever you need it."
                        font.family: Theme.body; font.pixelSize: 13; color: Theme.textFaint
                    }
                }
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 8
                    HudField { id: newNote; objectName: "newNote"; Layout.fillWidth: true; placeholderText: "Something to remember"; onAccepted: addNote.clicked() }
                    HudButton {
                        id: addNote
                        glyph: Theme.glyphs.add; tip: "Add this"
                        enabled: newNote.text.trim() !== ""
                        onClicked: if (enabled) { page.keep("", "", newNote.text); newNote.clear() }
                    }
                }
                Text {
                    Layout.fillWidth: true
                    wrapMode: Text.Wrap
                    text: "Kept only on this laptop. Jarvis looks in here when your question needs it, and then asks only AI services that don't learn from it. No passwords, please."
                    font.family: Theme.body; font.pixelSize: 12; color: Theme.textFaint
                }
            }
        }
    }
}
