import QtQuick
import QtQuick.Layouts

// Ask Jarvis to write a document. It writes in the background and tells you when it's ready.
HudPanel {
    id: panel
    property var app
    function focusTopic() { topic.forceActiveFocus() }

    title: "Write a document"
    glyph: Theme.glyphs.edit
    accent: Theme.gold

    component Label: Text {
        font.family: Theme.hud; font.capitalization: Font.AllUppercase; font.pixelSize: 11; font.letterSpacing: 1.6
        color: Theme.textDim
    }

    ColumnLayout {
        anchors.fill: parent
        spacing: 8
        Label { text: "What about?" }
        HudField {
            id: topic
            Layout.fillWidth: true
            placeholderText: "e.g. Solar energy in India"
            onAccepted: details.forceActiveFocus()
        }
        Label { text: "Anything special?  (optional)"; Layout.topMargin: 4 }
        HudArea {
            id: details
            Layout.fillWidth: true
            Layout.preferredHeight: 84
            placeholderText: "e.g. for a school project, with a table of costs"
        }
        Label { text: "Length"; Layout.topMargin: 4 }
        Segmented {
            id: length
            options: [{ value: "short", label: "Short" }, { value: "medium", label: "Medium" }, { value: "long", label: "Long" }]
            current: "medium"
        }
        Label { text: "Format"; Layout.topMargin: 4 }
        Segmented {
            id: format
            options: [{ value: "docx", label: "Word" }, { value: "txt", label: "Text" }, { value: "md", label: "Markdown" }]
            current: "docx"
        }
        Label { text: "Language"; Layout.topMargin: 4 }
        Segmented {
            id: language
            options: [{ value: "", label: "Auto" }, { value: "English", label: "English" }, { value: "Hindi", label: "Hindi" }]
            current: ""
        }
        Item { Layout.fillHeight: true }
        HudButton {
            Layout.fillWidth: true
            text: "Write it"
            glyph: Theme.glyphs.edit
            tone: Theme.gold
            solid: true
            enabled: topic.text.trim().length > 2 && bridge.connected
            onClicked: {
                bridge.writeDocument(topic.text, details.text, length.current, format.current, language.current)
                topic.text = ""
                details.text = ""
                panel.app.page = 1
            }
        }
        Text {
            Layout.fillWidth: true
            text: "Jarvis writes it in the background and tells you when it's ready. It goes in Documents › Jarvis, and shows up here."
            wrapMode: Text.Wrap
            font.family: Theme.body; font.pointSize: 8.625
            color: Theme.textFaint
        }
    }
}
