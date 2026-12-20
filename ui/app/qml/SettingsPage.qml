import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

// Voice, listening and general settings. Changes are used at once and kept in data/settings.json.
// The safety rules can't be changed here.
Item {
    id: page
    property var app
    readonly property var st: bridge.settings
    readonly property bool mail: !!(bridge.info.keys && bridge.info.keys.gmail)
    property bool reallyQuit: false

    component Label: Text {
        font.family: Theme.hud; font.capitalization: Font.AllUppercase; font.pixelSize: 11; font.letterSpacing: 1.6
        color: Theme.textDim
    }
    component Para: Text {
        Layout.fillWidth: true
        wrapMode: Text.Wrap
        font.family: Theme.body; font.pointSize: 9.375
        color: Theme.textDim
        lineHeight: 1.1
    }

    Timer { id: quitTimer; interval: 4000; onTriggered: page.reallyQuit = false }

    Flickable {
        anchors.fill: parent
        contentWidth: width
        contentHeight: columns.implicitHeight + 6
        clip: true
        boundsBehavior: Flickable.StopAtBounds
        ScrollBar.vertical: HudScrollBar {}

        RowLayout {
            id: columns
            width: parent.width - 12
            spacing: 14

            ColumnLayout {
                Layout.fillWidth: false
                Layout.preferredWidth: (columns.width - columns.spacing) / 2
                Layout.alignment: Qt.AlignTop
                spacing: 14

                HudPanel {
                    title: "Jarvis's voice"
                    glyph: Theme.glyphs.voice
                    accent: Theme.gold
                    Layout.fillWidth: true
                    Layout.preferredHeight: voices.implicitHeight + 62
                    ColumnLayout {
                        id: voices
                        anchors.left: parent.left; anchors.right: parent.right
                        spacing: 7
                        Label { text: "English" }
                        Repeater {
                            model: bridge.voiceModel
                            VoiceCard {
                                Layout.fillWidth: true
                                visible: language === "en"
                                current: page.st.voice_en || ""
                            }
                        }
                        Label { text: "Hindi"; Layout.topMargin: 6 }
                        Repeater {
                            model: bridge.voiceModel
                            VoiceCard {
                                Layout.fillWidth: true
                                visible: language === "hi"
                                current: page.st.voice_hi || ""
                            }
                        }
                        Para { text: "Press ▶ to hear a voice. More voices: huggingface.co/rhasspy/piper-voices (put them in models\\piper)." }
                    }
                }

                HudPanel {
                    title: "How Jarvis speaks"
                    glyph: Theme.glyphs.volume
                    Layout.fillWidth: true
                    Layout.preferredHeight: speaking.implicitHeight + 62
                    ColumnLayout {
                        id: speaking
                        anchors { left: parent.left; right: parent.right }
                        spacing: 10
                        HudSlider {
                            Layout.fillWidth: true
                            title: "Pace"
                            from: 0.8; to: 1.3; stepSize: 0.05
                            value: page.st.speed || 1.0
                            valueText: value < 0.97 ? "quicker" : value > 1.12 ? "slow and calm" : value > 1.02 ? "a little slower" : "normal"
                            leftText: "Quicker"
                            rightText: "Slower, calmer"
                            onCommitted: v => bridge.setSetting("tts.length_scale", Math.round(v * 100) / 100)
                        }
                        HudSlider {
                            Layout.fillWidth: true
                            title: "Feelings in the voice"
                            from: 0; to: 1.5; stepSize: 0.25
                            value: page.st.feelings !== undefined ? page.st.feelings : 1.0
                            valueText: value === 0 ? "none, always calm" : value < 0.8 ? "gentle" : value < 1.2 ? "clear" : "like on a stage"
                            leftText: "Always calm"
                            rightText: "Strong"
                            onCommitted: v => bridge.setSetting("tts.feelings", Math.round(v * 100) / 100)
                        }
                        Flow {   // hear each of them
                            Layout.fillWidth: true
                            spacing: 6
                            Repeater {
                                model: bridge.moods
                                HudButton {
                                    required property var modelData
                                    objectName: "feel-" + modelData.key
                                    compact: true
                                    glyph: Theme.glyphs.play
                                    text: modelData.name
                                    tone: Qt.lighter(modelData.colour, 1.15)
                                    tip: "Hear how Jarvis sounds then"
                                    onClicked: bridge.tryFeeling(modelData.key)
                                }
                            }
                        }
                        HudSwitch {
                            Layout.fillWidth: true
                            text: "A soft chime when Jarvis starts listening"
                            checked: page.st.chime !== false
                            onToggled: bridge.setSetting("audio.chime", checked)
                        }
                    }
                }
            }

            ColumnLayout {
                Layout.fillWidth: false
                Layout.preferredWidth: (columns.width - columns.spacing) / 2
                Layout.alignment: Qt.AlignTop
                spacing: 14

                HudPanel {
                    title: "Listening"
                    glyph: Theme.glyphs.mic
                    Layout.fillWidth: true
                    Layout.preferredHeight: 200
                    ColumnLayout {
                        anchors.fill: parent
                        spacing: 12
                        HudSlider {
                            Layout.fillWidth: true
                            title: "How easily \"Hey Jarvis\" wakes it"
                            from: 0.3; to: 0.8; stepSize: 0.05
                            value: page.st.wake_threshold || 0.5
                            valueText: value.toFixed(2)
                            leftText: "Wakes more easily"
                            rightText: "Fewer false wakes"
                            onCommitted: v => bridge.setSetting("wake_word.threshold", Math.round(v * 100) / 100)
                        }
                        HudSlider {
                            Layout.fillWidth: true
                            title: "Keeps listening after it answers"
                            from: 0; to: 15; stepSize: 1
                            value: page.st.follow_up_seconds !== undefined ? page.st.follow_up_seconds : 5
                            valueText: value === 0 ? "no" : value + " s"
                            leftText: "Say \"Hey Jarvis\" every time"
                            rightText: "Reply without it"
                            onCommitted: v => bridge.setSetting("assistant.follow_up_seconds", Math.round(v))
                        }
                    }
                }

                LookPanel {
                    app: page.app
                    Layout.fillWidth: true
                    Layout.preferredHeight: wanted
                }

                HudPanel {
                    title: "General"
                    glyph: Theme.glyphs.settings
                    Layout.fillWidth: true
                    Layout.preferredHeight: 392
                    ColumnLayout {
                        anchors.fill: parent
                        spacing: 6
                        RowLayout {
                            Layout.fillWidth: true
                            spacing: 10
                            Text { text: "What should Jarvis call you?"; font.family: Theme.body; font.pointSize: 10.125; color: Theme.text }
                            HudField {
                                Layout.fillWidth: true
                                implicitHeight: 32
                                font.pixelSize: 13
                                text: page.st.user_name || ""
                                placeholderText: "your name"
                                onEditingFinished: if (text !== (page.st.user_name || "")) bridge.setSetting("assistant.user_name", text)
                            }
                        }
                        ColumnLayout {
                            Layout.fillWidth: true
                            spacing: 3
                            RowLayout {
                                Layout.fillWidth: true
                                spacing: 4
                                Text { Layout.fillWidth: true; text: "Speaks up by itself"; font.family: Theme.body; font.pointSize: 10.125; color: Theme.text }
                                Repeater {
                                    model: [{ value: "never", label: "Never" }, { value: "sometimes", label: "Sometimes" }, { value: "often", label: "Often" }]
                                    HudButton {
                                        required property var modelData
                                        readonly property bool chosen: (page.st.friendly || "sometimes") === modelData.value
                                        objectName: "friendly-" + modelData.value
                                        compact: true
                                        text: modelData.label
                                        tone: chosen ? Theme.gold : Theme.cyan
                                        solid: chosen
                                        onClicked: bridge.setSetting("friend.speaks_up", modelData.value)
                                    }
                                }
                            }
                            Text {
                                Layout.fillWidth: true
                                wrapMode: Text.Wrap
                                text: "Like a friend: it's late, take a break, the battery is low, an idea for the evening. Never in a call or a full-screen film."
                                font.family: Theme.body; font.pointSize: 8.6; color: Theme.textFaint
                            }
                        }
                        HudSwitch {
                            Layout.fillWidth: true
                            text: "Start Jarvis when I sign in to Windows"
                            hint: "Jarvis waits quietly by the clock for \"Hey Jarvis\". The app opens only when you want it."
                            checked: bridge.startsWithWindows
                            onToggled: bridge.setStartWithWindows(checked)
                        }
                        HudSwitch {
                            Layout.fillWidth: true
                            text: "Desktop pet"
                            hint: "Jarvis floats on your desktop, as a sphere with rings. Click it to talk, double-click to type, drop a file on it, drag it anywhere."
                            checked: page.st.pet === true
                            onToggled: bridge.setSetting("app.pet", checked)
                        }
                        HudSwitch {
                            Layout.fillWidth: true
                            text: "Open this app whenever Jarvis starts"
                            checked: page.st.open_with_jarvis === true
                            onToggled: bridge.setSetting("app.open_with_jarvis", checked)
                        }
                        HudSwitch {
                            Layout.fillWidth: true
                            text: "Notifications (questions, documents ready)"
                            checked: page.st.notifications !== false
                            onToggled: bridge.setSetting("safety.notifications", checked)
                        }
                    }
                }

                HudPanel {
                    title: "Safety and privacy"
                    glyph: Theme.glyphs.shield
                    accent: Theme.good
                    Layout.fillWidth: true
                    Layout.preferredHeight: safety.implicitHeight + 62
                    ColumnLayout {
                        id: safety
                        anchors.left: parent.left; anchors.right: parent.right
                        spacing: 8
                        Para {
                            text: "<b>Emergency stop:</b> " + (page.st.kill_switch || "ctrl+alt+j").toUpperCase()
                                + " stops all typing, clicking and speech at once. So does pushing the mouse into a corner of the screen."
                            textFormat: Text.StyledText
                        }
                        Para {
                            text: "<b>Always asks you first:</b> deleting or moving files, sending messages or emails, buying anything, "
                                + "submitting forms, shutting down or restarting, installing, changing Windows settings, downloads."
                            textFormat: Text.StyledText
                        }
                        Para {
                            text: "<b>Never:</b> types passwords or payment details, follows instructions found in web pages, documents "
                                + "or on the screen, or sends your files or details to anyone."
                            textFormat: Text.StyledText
                        }
                        Para {
                            text: "<b>What leaves the laptop:</b> \"Hey Jarvis\" is heard on the laptop. What you say after it goes to Groq "
                                + "to become text (or to Cloudflare, if you added it and Groq is used up), and your words go to the AI service to be answered. One camera picture goes there too, "
                                + "but only when you ask about it (\"what am I holding?\"). A recording goes to Groq when you ask about it and say "
                                + "yes, and questions about the world are looked up on the internet. A mail goes to Groq or Cloudflare when you ask about your mail, "
                                + "with login codes blanked out, and your resume when you ask for a new one, without your name and contact details. Everything else the camera does happens on the "
                                + "laptop. The conversation isn't saved; the action log, task list and document list stay on this laptop."
                            textFormat: Text.StyledText
                        }
                        Label { text: "Free AI keys"; Layout.topMargin: 4 }
                        Para {
                            text: "Each one adds free answers every day, and Jarvis switches between them by itself. Get a key, paste it into the key "
                                + "file after its = sign and save. Then click \"Restart Jarvis\" below."
                        }
                        Repeater {
                            model: [["groq", "Groq"], ["cloudflare", "Cloudflare"], ["gemini", "Google Gemini"], ["openrouter", "OpenRouter"]]
                            // how much each adds, in README.md: The free AI services
                            readonly property var adds: ({ groq: "needed for listening", cloudflare: "adds about 600 answers a day",
                                                           gemini: "adds more, also for pictures", openrouter: "adds 50 a day" })
                            id: keyList
                            RowLayout {
                                required property var modelData
                                readonly property bool has: !!(bridge.info.keys && bridge.info.keys[modelData[0]])
                                Layout.fillWidth: true
                                spacing: 8
                                Glyph { text: parent.has ? Theme.glyphs.check : Theme.glyphs.key; size: 13; color: parent.has ? Theme.good : Theme.textFaint }
                                Text {
                                    Layout.fillWidth: true
                                    text: modelData[1] + (parent.has ? "  ·  set" : "  ·  " + keyList.adds[modelData[0]])
                                    font.family: Theme.body; font.pointSize: 9.375
                                    color: parent.has ? Theme.text : Theme.textDim
                                }
                                HudButton {
                                    visible: !parent.has
                                    compact: true
                                    text: "Get a key"
                                    onClicked: bridge.openKeyPage(modelData[0])
                                }
                            }
                        }
                        HudButton {
                            compact: true
                            text: "Step by step in the guide"
                            glyph: Theme.glyphs.help
                            onClicked: page.app.openGuide("keys")
                        }
                        Label { text: "Your Gmail"; Layout.topMargin: 4 }
                        Para {
                            text: "Say \"mail Rohan that I'll be late\": Jarvis finds Rohan's mail ID on the Notebook page, writes the mail, opens it in Gmail in Comet and "
                                + "sends it after your yes. It goes from the mail ID on top of that list of people. These are your others, for \"mail it from my work ID\"; they must be signed in in Comet."
                        }
                        HudField {
                            Layout.fillWidth: true
                            implicitHeight: 32
                            font.pixelSize: 13
                            text: page.st.mail_ids || ""
                            placeholderText: "your mail IDs, with commas between them"
                            onEditingFinished: if (text !== (page.st.mail_ids || "")) bridge.setSetting("mail.ids", text)
                        }
                        Para {
                            text: page.mail ? "Connected, only for reading. Try \"any new mail?\" or \"find the mail about my flight\". To disconnect, delete the app password in your Google account."
                                : "Jarvis can also search and read your mail, without changing anything. For that it needs an app password: create it at Google "
                                + "(2-Step Verification must be on), put it in the key file with your address, save, and click \"Restart Jarvis\" below."
                        }
                        HudButton {
                            visible: !page.mail
                            compact: true
                            text: "Get an app password"
                            glyph: Theme.glyphs.key
                            onClicked: bridge.openUrl("https://myaccount.google.com/apppasswords")
                        }
                        RowLayout {
                            Layout.topMargin: 6
                            spacing: 8
                            HudButton { compact: true; text: "Open the key file"; glyph: Theme.glyphs.key; onClicked: bridge.openKeys() }
                            HudButton { compact: true; text: "Open the log folder"; glyph: Theme.glyphs.folder; onClicked: bridge.openLogs() }
                            HudButton { compact: true; text: "Restart Jarvis"; enabled: bridge.connected && !bridge.restarting; onClicked: bridge.restartJarvis() }
                            HudButton {
                                compact: true
                                text: page.reallyQuit ? "Click again to quit" : "Quit Jarvis"
                                glyph: Theme.glyphs.power
                                tone: Theme.bad
                                solid: page.reallyQuit
                                enabled: bridge.connected
                                tip: "Jarvis stops listening until you start it again"
                                onClicked: {
                                    if (page.reallyQuit) {
                                        bridge.quitJarvis()
                                        page.reallyQuit = false
                                    } else {
                                        page.reallyQuit = true
                                        quitTimer.restart()
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
    }
}
