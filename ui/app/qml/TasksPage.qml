import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

// Everything you've asked Jarvis to do, with each step it took; timers; what to try; what's coming.
Item {
    id: page
    property var app
    property string filter: "all"

    function matches(status) {
        if (filter === "running") return status === "running" || status === "waiting"
        if (filter === "done") return status === "done"
        if (filter === "problems") return ["failed", "stopped", "declined", "refused"].indexOf(status) >= 0
        return true
    }

    RowLayout {
        anchors.fill: parent
        spacing: 14

        HudPanel {
            title: "Tasks"
            glyph: Theme.glyphs.tasks
            Layout.fillWidth: true
            Layout.fillHeight: true
            headerRight: [
                Segmented {
                    anchors.verticalCenter: parent.verticalCenter
                    options: [{ value: "all", label: "All" }, { value: "running", label: "Running" },
                              { value: "done", label: "Done" }, { value: "problems", label: "Problems" }]
                    current: page.filter
                    onCurrentChanged: page.filter = current
                },
                HudButton {
                    anchors.verticalCenter: parent.verticalCenter
                    compact: true
                    text: "Clear finished"
                    glyph: Theme.glyphs.clear
                    tip: "Forget the finished tasks (your files stay where they are)"
                    onClicked: bridge.forgetTasks()
                }
            ]
            ListView {
                id: list
                anchors.fill: parent
                anchors.topMargin: 4
                model: bridge.taskModel
                spacing: 10
                clip: true
                boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: HudScrollBar {}
                delegate: TaskCard { shown: page.matches(status) }
            }
            Text {
                anchors.centerIn: parent
                visible: list.count === 0
                horizontalAlignment: Text.AlignHCenter
                text: "No tasks yet.\nEverything you ask Jarvis to do shows up here, step by step."
                font.family: Theme.body; font.pixelSize: 13
                color: Theme.textFaint
            }
        }

        ColumnLayout {
            Layout.fillWidth: false
            Layout.preferredWidth: 300
            Layout.fillHeight: true
            spacing: 12

            HudPanel {
                title: "Timers"
                glyph: Theme.glyphs.timer
                accent: Theme.gold
                Layout.fillWidth: true
                Layout.preferredHeight: 150
                ListView {
                    id: timers
                    anchors.fill: parent
                    model: bridge.timerModel
                    spacing: 6
                    clip: true
                    delegate: Item {
                        id: t
                        required property string uid
                        required property string label
                        required property var remaining
                        required property var total
                        width: ListView.view.width
                        height: 34
                        Text {
                            text: t.label || "Timer"
                            font.family: Theme.body; font.pixelSize: 13
                            color: Theme.text
                        }
                        Text {
                            anchors.right: cancel.left; anchors.rightMargin: 8
                            text: Theme.duration(t.remaining)
                            font.family: Theme.display; font.pixelSize: 15
                            color: Theme.goldHi
                        }
                        HudButton {
                            id: cancel
                            anchors.right: parent.right
                            compact: true
                            glyph: Theme.glyphs.cancel
                            tip: "Cancel this timer"
                            onClicked: bridge.cancelTask(t.uid)
                        }
                        Rectangle {
                            anchors.bottom: parent.bottom
                            width: parent.width; height: 3
                            color: Theme.fade(Theme.gold, 0.15)
                            Rectangle { height: parent.height; width: parent.width * Math.max(0, t.remaining / Math.max(1, t.total)); color: Theme.gold }
                        }
                    }
                }
                Text {
                    anchors.centerIn: parent
                    visible: timers.count === 0
                    width: parent.width
                    horizontalAlignment: Text.AlignHCenter
                    wrapMode: Text.Wrap
                    text: "No timers. Say \"set a timer for 10 minutes\"."
                    font.family: Theme.body; font.pointSize: 9.375
                    color: Theme.textFaint
                }
            }

            HudPanel {
                title: "Try saying"
                glyph: Theme.glyphs.voice
                Layout.fillWidth: true
                Layout.fillHeight: true
                Column {
                    anchors.fill: parent
                    spacing: 7
                    Repeater {
                        model: ["Hello Jarvis, open Notepad and write a short poem",
                                "Write a report on solar energy in India",
                                "Set a timer for 10 minutes for the tea",
                                "Find my resume and open it",
                                "Add eggs to my shopping list",
                                "Search YouTube for Arijit Singh",
                                "Volume 30  ·  brightness up  ·  pause the music",
                                "मौसम कैसा है?"]
                        Text {
                            required property string modelData
                            width: parent.width
                            text: "›  " + modelData
                            elide: Text.ElideRight
                            font.family: Theme.body; font.pointSize: 9.375
                            color: Theme.textDim
                        }
                    }
                }
            }

            HudPanel {
                title: "Coming next"
                glyph: Theme.glyphs.spark
                accent: Theme.violet
                Layout.fillWidth: true
                Layout.preferredHeight: 182
                Column {
                    anchors.fill: parent
                    spacing: 6
                    Repeater {
                        model: [["Camera: what's in front of me", "Phase 4"], ["Reading your screen", "Phase 5"],
                                ["Reminders and memory", "Phase 6"], ["Your browser, and writing emails", "Phase 7"],
                                ["WhatsApp chat mode", "Phase 7"]]
                        Item {
                            required property var modelData
                            width: parent.width; height: 20
                            Text {
                                width: parent.width - 70
                                text: modelData[0]
                                elide: Text.ElideRight
                                font.family: Theme.body; font.pointSize: 9.375
                                color: Theme.textDim
                            }
                            Text {
                                anchors.right: parent.right
                                text: modelData[1]
                                font.family: Theme.hud; font.capitalization: Font.AllUppercase; font.pixelSize: 10; font.letterSpacing: 1.2
                                color: Theme.violet
                            }
                        }
                    }
                }
            }
        }
    }
}
