import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

// The main screen: the clock, Jarvis, a line to type in; the conversation, tasks and documents on the right.
Item {
    id: home
    property var app

    function fill(words) {
        field.text = words
        field.forceActiveFocus()
    }

    component TimerPill: Item {
        id: pill
        required property string uid
        required property string label
        required property var remaining
        width: row.implicitWidth + 24
        height: 26
        HudFrame {
            anchors.fill: parent
            cut: 7; accentLength: 0
            stroke: Theme.fade(Theme.gold, 0.7)
            fill: Theme.fade(Theme.gold, 0.12); fill2: Theme.fade(Theme.gold, 0.04)
        }
        Row {
            id: row
            anchors.centerIn: parent
            spacing: 7
            Glyph { text: Theme.glyphs.timer; size: 12; color: Theme.gold; anchors.verticalCenter: parent.verticalCenter }
            Text {
                text: (pill.label || "Timer") + "   " + Theme.duration(pill.remaining)
                font.family: Theme.display; font.pointSize: 9.375
                color: Theme.goldHi
                anchors.verticalCenter: parent.verticalCenter
            }
            Glyph {
                text: Theme.glyphs.cancel; size: 9; color: Theme.textDim
                anchors.verticalCenter: parent.verticalCenter
                MouseArea {
                    anchors.fill: parent; anchors.margins: -5
                    cursorShape: Qt.PointingHandCursor
                    onClicked: bridge.cancelTask(pill.uid)
                }
            }
        }
    }

    RowLayout {
        anchors.fill: parent
        spacing: 14

        Item {
            id: middle
            Layout.fillWidth: true
            Layout.fillHeight: true

            ClockBlock {
                id: clock
                anchors.horizontalCenter: parent.horizontalCenter
                anchors.top: parent.top
            }
            Row {
                id: timers
                anchors.horizontalCenter: parent.horizontalCenter
                anchors.top: clock.bottom; anchors.topMargin: timerList.count ? 8 : 0
                height: timerList.count ? 26 : 0
                spacing: 8
                Repeater { id: timerList; model: bridge.timerModel; delegate: TimerPill {} }
            }
            Orb {
                id: orb
                app: home.app
                anchors { left: parent.left; right: parent.right; top: timers.bottom; bottom: status.top; topMargin: 2; bottomMargin: 2 }
            }
            Column {
                id: status
                anchors.horizontalCenter: parent.horizontalCenter
                anchors.bottom: input.top; anchors.bottomMargin: 12
                spacing: 3
                opacity: bridge.question && bridge.connected ? 0 : 1
                Text {
                    anchors.horizontalCenter: parent.horizontalCenter
                    text: bridge.connected ? bridge.stateText : (bridge.waking ? "Waking Jarvis up…" : "Jarvis is asleep")
                    font.family: Theme.hud; font.capitalization: Font.AllUppercase; font.pixelSize: 15
                    font.letterSpacing: 2.4; font.weight: Font.DemiBold
                    color: Theme.moodColor(bridge.connected ? bridge.state : "asleep")
                }
                Text {
                    anchors.horizontalCenter: parent.horizontalCenter
                    text: !bridge.connected ? "Click the orb, or the button below, to start Jarvis."
                        : bridge.state === "idle" ? "Say \"Hey Jarvis\" or \"Hello Jarvis\", click the orb, or type below."
                        : bridge.state === "paused" ? "The microphone is off. Turn it on in the Voice panel."
                        : " "
                    font.family: Theme.body; font.pixelSize: 12
                    color: Theme.textFaint
                }
            }
            RowLayout {
                id: input
                anchors.bottom: parent.bottom; anchors.bottomMargin: 4
                anchors.horizontalCenter: parent.horizontalCenter
                width: Math.min(parent.width, 640)
                spacing: 8
                HudField {
                    id: field
                    Layout.fillWidth: true
                    enabled: bridge.connected
                    placeholderText: bridge.connected ? "Type to Jarvis…   (Enter to send)" : "Jarvis is asleep"
                    function send() {
                        if (text.trim() !== "") {
                            bridge.say(text)
                            text = ""
                        }
                    }
                    onAccepted: send()
                }
                HudButton {
                    glyph: Theme.glyphs.send
                    enabled: field.text.trim() !== ""
                    tip: "Send"
                    onClicked: field.send()
                }
                HudButton {
                    visible: bridge.connected
                    text: "Talk"
                    glyph: Theme.glyphs.mic
                    tone: Theme.gold
                    solid: true
                    enabled: bridge.state !== "paused"
                    onClicked: bridge.talk()
                }
                HudButton {
                    visible: !bridge.connected
                    text: bridge.waking ? "Starting…" : "Wake Jarvis"
                    glyph: Theme.glyphs.power
                    tone: Theme.gold
                    solid: true
                    enabled: !bridge.waking
                    onClicked: bridge.wake()
                }
            }
            QuestionCard {
                anchors.horizontalCenter: parent.horizontalCenter
                anchors.bottom: input.top; anchors.bottomMargin: 10
                width: Math.min(parent.width - 20, 560)
            }
        }

        ColumnLayout {
            Layout.fillWidth: false
            Layout.preferredWidth: 350
            Layout.fillHeight: true
            spacing: 12

            HudPanel {
                title: "Conversation"
                glyph: Theme.glyphs.chat
                Layout.fillWidth: true
                Layout.fillHeight: true
                headerRight: HudButton {
                    compact: true
                    text: "Clear"
                    visible: bridge.chatModel.count > 0
                    onClicked: bridge.clearChat()
                }
                ChatView { anchors.fill: parent }
            }
            HudPanel {
                title: "Tasks"
                glyph: Theme.glyphs.tasks
                Layout.fillWidth: true
                Layout.preferredHeight: 196
                headerRight: HudButton { compact: true; text: "All tasks"; onClicked: home.app.page = 1 }
                ListView {
                    id: taskList
                    anchors.fill: parent
                    model: bridge.taskModel
                    interactive: false
                    clip: true
                    spacing: 2
                    delegate: TaskRow {}
                }
                Text {
                    anchors.centerIn: parent
                    visible: taskList.count === 0
                    width: parent.width
                    horizontalAlignment: Text.AlignHCenter
                    wrapMode: Text.Wrap
                    text: "Nothing yet. Ask Jarvis to do something."
                    font.family: Theme.body; font.pointSize: 9.375
                    color: Theme.textFaint
                }
            }
            HudPanel {
                title: "Documents"
                glyph: Theme.glyphs.doc
                accent: Theme.gold
                Layout.fillWidth: true
                Layout.preferredHeight: 150
                headerRight: HudButton { compact: true; text: "Write"; glyph: Theme.glyphs.add; tone: Theme.gold; onClicked: home.app.write() }
                ListView {
                    id: docList
                    anchors.fill: parent
                    model: bridge.documentModel
                    interactive: false
                    clip: true
                    delegate: DocRow {}
                }
                Text {
                    anchors.centerIn: parent
                    visible: docList.count === 0
                    width: parent.width
                    horizontalAlignment: Text.AlignHCenter
                    wrapMode: Text.Wrap
                    text: "Documents Jarvis writes or changes for you show up here."
                    font.family: Theme.body; font.pointSize: 9.375
                    color: Theme.textFaint
                }
            }
        }
    }
}
