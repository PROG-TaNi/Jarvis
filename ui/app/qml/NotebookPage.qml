import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

// Jarvis's notebook: facts about you and things to remember on the left, the people you write to on the right. Click a line to change it.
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

    component Line: TextField {
        font.family: Theme.body; font.pixelSize: 14
        color: Theme.text
        selectionColor: Theme.fade(Theme.cyan, 0.4); selectedTextColor: Theme.text
        selectByMouse: true
        padding: 8
        background: Rectangle { color: parent.activeFocus ? Theme.fade(Theme.ink, 0.7) : "transparent"; border.color: parent.activeFocus ? Theme.cyan : "transparent"; radius: 2 }
        Keys.onReturnPressed: focus = false
        Keys.onEnterPressed: focus = false
        // too long for the field? Then show how it begins, not how it ends
        onTextChanged: if (!activeFocus) cursorPosition = 0
        onWidthChanged: if (!activeFocus) cursorPosition = 0
        onActiveFocusChanged: if (!activeFocus) cursorPosition = 0
        ToolTip.visible: hovered && !activeFocus && contentWidth > width - 2 * padding; ToolTip.delay: 400; ToolTip.text: text
    }

    component Person: Item {
        id: person
        property string uid: ""
        property string name: ""
        property string mail: ""
        width: ListView.view ? ListView.view.width - 10 : 0
        height: 44
        function keep() { if (who.text.trim() !== "" && where.text.trim() !== "" && (who.text !== name || where.text !== mail)) bridge.keepPerson(uid, who.text, where.text) }

        Line {
            id: who
            objectName: "personName"
            x: 4; width: parent.width * 0.36; anchors.verticalCenter: parent.verticalCenter
            text: person.name
            color: Theme.gold
            onEditingFinished: { if (text.trim() !== "") person.keep(); text = Qt.binding(() => person.name) }
        }
        Line {
            id: where
            objectName: "personMail"
            anchors { left: who.right; leftMargin: 4; right: bin.left; verticalCenter: parent.verticalCenter }
            text: person.mail
            inputMethodHints: Qt.ImhEmailCharactersOnly
            onEditingFinished: { if (text.trim() !== "") person.keep(); text = Qt.binding(() => person.mail) }
        }
        HudButton {
            id: bin
            anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
            compact: true; glyph: Theme.glyphs.trash; tone: Theme.textDim; tip: "Delete this person"
            onClicked: bridge.dropPerson(person.uid)
        }
        Rectangle { anchors { left: parent.left; right: parent.right; bottom: parent.bottom } height: 1; color: Theme.fade(Theme.cyan, 0.12) }
    }

    RowLayout {
        anchors.fill: parent
        spacing: 14

        ColumnLayout {
        Layout.fillWidth: true
        Layout.fillHeight: true
        Layout.preferredWidth: 10
        spacing: 14

        HudPanel {
            title: "About you"
            glyph: Theme.glyphs.face
            accent: Theme.gold
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.preferredHeight: 10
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
            Layout.preferredHeight: 11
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
            }
        }
        }

        HudPanel {
            title: "People and their mail IDs"
            glyph: Theme.glyphs.send
            Layout.fillWidth: true
            Layout.fillHeight: true
            Layout.preferredWidth: 11
            ColumnLayout {
                anchors.fill: parent
                spacing: 8
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 10
                    Text { text: "Your mails go from"; font.family: Theme.body; font.pixelSize: 14; color: Theme.text }
                    HudField {
                        id: from
                        objectName: "mailFrom"
                        Layout.fillWidth: true
                        text: bridge.settings.mail_from || ""
                        placeholderText: "your own mail ID; empty = Jarvis asks each time"
                        onEditingFinished: if (text.trim() !== (bridge.settings.mail_from || "")) bridge.setSetting("mail.from", text.trim())
                    }
                }
                Rectangle { Layout.fillWidth: true; height: 1; color: Theme.fade(Theme.cyan, 0.25) }
                ListView {
                    Layout.fillWidth: true; Layout.fillHeight: true
                    model: bridge.peopleModel
                    clip: true
                    boundsBehavior: Flickable.StopAtBounds
                    ScrollBar.vertical: HudScrollBar {}
                    delegate: Person {
                        required property var model
                        uid: model.uid; name: model.name; mail: model.mail
                    }
                    Text {
                        anchors.centerIn: parent; width: parent.width - 40
                        visible: parent.count === 0
                        horizontalAlignment: Text.AlignHCenter; wrapMode: Text.Wrap
                        text: "Add a name and a mail ID below, as many as you like. Then \"mail Rohan that I'll be late\" is all you have to say."
                        font.family: Theme.body; font.pixelSize: 13; color: Theme.textFaint
                    }
                }
                RowLayout {
                    Layout.fillWidth: true
                    spacing: 8
                    HudField { id: newName; objectName: "newName"; Layout.preferredWidth: 130; placeholderText: "Rohan"; onAccepted: newMail.forceActiveFocus() }
                    HudField { id: newMail; objectName: "newMail"; Layout.fillWidth: true; placeholderText: "rohan@example.com"; onAccepted: addPerson.clicked() }
                    HudButton {
                        id: addPerson
                        objectName: "addPerson"
                        glyph: Theme.glyphs.add; tip: "Add this person"
                        enabled: newName.text.trim() !== "" && /^\S+@\S+\.\S+$/.test(newMail.text.trim())
                        onClicked: if (enabled) { bridge.keepPerson("", newName.text, newMail.text); newName.clear(); newMail.clear(); newName.forceActiveFocus() }
                    }
                }
                Text {
                    Layout.fillWidth: true
                    wrapMode: Text.Wrap
                    text: "This whole page is kept only on this laptop. Jarvis looks in here when it needs to, and then asks only AI services that don't learn from it. No passwords, please."
                    font.family: Theme.body; font.pixelSize: 12; color: Theme.textFaint
                }
            }
        }
    }
}
