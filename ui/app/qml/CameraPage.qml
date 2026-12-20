import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

// What the camera sees, and what Jarvis may use it for. The picture is only there while you want to see it.
Item {
    id: page
    property var app
    readonly property var cam: bridge.camera
    readonly property bool ready: bridge.connected && cam.on !== undefined
    property bool wanted: false                                                    // you pressed "Show the picture"
    readonly property bool showing: wanted && visible && app.shown && ready
    readonly property bool live: !!cam.preview
    readonly property bool asked: ["hearing", "thinking", "acting", "speaking"].indexOf(bridge.state) >= 0

    onShowingChanged: bridge.showCamera(showing)
    onLiveChanged: wanted = live && (wanted || previewMode)                         // it ended: the kill switch, or a closed cover
    Timer { interval: 60000; repeat: true; running: page.showing; onTriggered: bridge.showCamera(true) }

    component Para: Text {
        Layout.fillWidth: true
        wrapMode: Text.Wrap
        font.family: Theme.body; font.pointSize: 9
        color: Theme.textDim
    }

    RowLayout {
        anchors.fill: parent
        spacing: 14

        HudPanel {
            title: "What the camera sees"
            glyph: Theme.glyphs.camera
            accent: page.cam.on ? Theme.gold : Theme.cyan
            Layout.fillWidth: true
            Layout.fillHeight: true
            headerRight: [
                HudButton {
                    compact: true
                    enabled: page.ready
                    text: page.wanted ? "Hide" : "Show the picture"
                    glyph: page.wanted ? Theme.glyphs.stop : Theme.glyphs.eye
                    tone: page.wanted ? Theme.gold : Theme.cyan
                    onClicked: page.wanted = !page.wanted
                }
            ]
            ColumnLayout {
                anchors.fill: parent
                spacing: 10
                CameraView {
                    app: page.app
                    live: page.live && bridge.frame > 0
                    waiting: page.wanted && !live
                    Layout.fillWidth: true
                    Layout.fillHeight: true
                }
                Flow {
                    Layout.fillWidth: true
                    spacing: 8
                    Repeater {
                        model: ["What am I holding?", "How do I look?", "Can you see me?", "Take a photo"]
                        HudButton {
                            required property string modelData
                            required property int index
                            compact: true
                            enabled: page.ready
                            text: modelData
                            glyph: [Theme.glyphs.hand, Theme.glyphs.spark, Theme.glyphs.face, Theme.glyphs.camera][index]
                            onClicked: bridge.say(modelData)
                        }
                    }
                }
                Text {
                    readonly property var last: bridge.lastLine
                    Layout.fillWidth: true
                    visible: text !== ""
                    text: last.who === "jarvis" ? last.text : page.asked ? "…" : ""
                    wrapMode: Text.Wrap; maximumLineCount: 2; elide: Text.ElideRight
                    font.family: Theme.body; font.pointSize: 10.5
                    color: Theme.goldHi
                }
                Para { text: "When you ask about something in front of the camera, one picture goes to the AI service. Everything else here happens on this laptop. Nothing is saved, except photos you ask for." }
            }
        }

        Flickable {
            Layout.fillWidth: false
            Layout.preferredWidth: Math.min(380, page.width * 0.46)
            Layout.fillHeight: true
            contentWidth: width
            contentHeight: side.implicitHeight + 6
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: HudScrollBar {}

            ColumnLayout {
                id: side
                width: parent.width - 12
                spacing: 14

                HudPanel {
                    title: "What Jarvis does with it"
                    glyph: Theme.glyphs.sliders
                    Layout.fillWidth: true
                    Layout.preferredHeight: features.implicitHeight + 62
                    ColumnLayout {
                        id: features
                        anchors.left: parent.left; anchors.right: parent.right
                        spacing: 6
                        enabled: page.ready
                        opacity: enabled ? 1 : 0.5
                        HudSwitch {
                            Layout.fillWidth: true
                            text: "Hand control" + (page.cam.hands && !page.cam.hands_ready ? "  (starting…)" : "")
                            hint: "Point to move the mouse, pinch to click, show an open palm to stop. It never starts by itself."
                            checked: !!page.cam.hands
                            onToggled: bridge.setCamera("hands", checked)
                        }
                        HudSwitch {
                            Layout.fillWidth: true
                            text: "Lock when I leave"
                            hint: "Takes a glance only when nothing has been touched for a while."
                            checked: !!page.cam.lock
                            onToggled: bridge.setCamera("lock", checked)
                        }
                        HudSlider {
                            Layout.fillWidth: true
                            Layout.leftMargin: 12
                            visible: !!page.cam.lock
                            title: "Lock after"
                            from: 20; to: 300; stepSize: 10
                            value: page.cam.lock_after_s || 60
                            valueText: value < 120 ? Math.round(value) + " seconds" : Theme.duration(value) + " minutes"
                            leftText: "soon"; rightText: "late"
                            onCommitted: v => bridge.setSetting("camera.lock_after_s", v)
                        }
                        HudSwitch {
                            Layout.fillWidth: true
                            text: "Pause when I look away"
                            hint: "The camera is on only while music or a video is playing."
                            checked: !!page.cam.pause
                            onToggled: bridge.setCamera("pause", checked)
                        }
                        HudSwitch {
                            Layout.fillWidth: true
                            text: "Greet me when I sit down"
                            hint: page.cam.face_known ? "When you've been away for two minutes or more." : "Jarvis has to learn your face first."
                            checked: !!page.cam.greet
                            onToggled: bridge.setCamera("greet", checked)
                        }
                    }
                }

                HudPanel {
                    title: "Your face"
                    glyph: Theme.glyphs.face
                    accent: page.cam.face_known ? Theme.good : Theme.cyan
                    Layout.fillWidth: true
                    Layout.preferredHeight: face.implicitHeight + 62
                    ColumnLayout {
                        id: face
                        anchors.left: parent.left; anchors.right: parent.right
                        spacing: 9
                        Text {
                            Layout.fillWidth: true
                            wrapMode: Text.Wrap
                            text: page.cam.learning >= 0 ? "Learning…  " + Math.round(page.cam.learning * 100) + "%"
                                : page.cam.face_known ? "Jarvis knows your face  ·  learned " + Theme.ago(page.cam.learned_at) : "Jarvis doesn't know your face yet"
                            font.family: Theme.body; font.pointSize: 10.125
                            color: Theme.text
                        }
                        Para { text: "Takes about ten seconds: look at the camera, then turn your head slowly both ways. What's kept is a list of numbers, encrypted, on this laptop only. No picture." }
                        RowLayout {
                            spacing: 8
                            HudButton {
                                compact: true; solid: !page.cam.face_known
                                enabled: page.ready && !(page.cam.learning >= 0)
                                text: page.cam.face_known ? "Learn it again" : "Learn my face"
                                glyph: Theme.glyphs.face
                                onClicked: { page.wanted = true; bridge.learnFace() }
                            }
                            HudButton {
                                compact: true
                                visible: !!page.cam.face_known
                                text: "Forget it"; glyph: Theme.glyphs.trash; tone: Theme.bad
                                onClicked: bridge.forgetFace()
                            }
                        }
                    }
                }
            }
        }
    }
}
