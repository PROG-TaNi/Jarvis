import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

// Always on the left: the laptop's health, Jarvis's voice, and how much of the free AI limits is used.
ColumnLayout {
    id: side
    property var app
    spacing: 12

    HudPanel {
        title: "System status"
        glyph: Theme.glyphs.health
        Layout.fillWidth: true
        Layout.preferredHeight: 236

        ColumnLayout {
            id: sys
            readonly property var h: bridge.health
            anchors.fill: parent
            spacing: 6
            StatBar {
                Layout.fillWidth: true
                label: "Processor"
                value: (sys.h.system_cpu || 0) / 100
                valueText: bridge.connected ? (sys.h.system_cpu || 0) + "%" : "—"
            }
            StatBar {
                Layout.fillWidth: true
                label: "Memory"
                value: (sys.h.system_ram || 0) / 100
                valueText: !bridge.connected ? "—" : (sys.h.system_ram || 0) + "%" + (sys.h.free_ram_gb !== undefined ? "  ·  " + sys.h.free_ram_gb + " GB free" : "")
            }
            StatBar {
                Layout.fillWidth: true
                visible: sys.h.battery !== undefined && sys.h.battery !== null
                label: sys.h.plugged ? "Battery · charging" : "Battery"
                value: (sys.h.battery || 0) / 100
                tone: (sys.h.battery || 0) < 20 && !sys.h.plugged ? Theme.bad : Theme.good
            }
            Item {
                Layout.fillWidth: true
                Layout.fillHeight: true
                Text {
                    id: mine
                    text: "JARVIS ITSELF"
                    font.family: Theme.hud; font.pixelSize: 11; font.letterSpacing: 1.6
                    color: Theme.textDim
                }
                Text {
                    anchors.right: parent.right
                    text: bridge.connected ? (sys.h.cpu || 0).toFixed(1) + "% CPU  ·  " + (sys.h.ram_mb || 0) + " MB" : "—"
                    font.family: Theme.display; font.pointSize: 9.375
                    color: Theme.goldHi
                }
                Sparkline {
                    anchors { left: parent.left; right: parent.right; top: mine.bottom; bottom: parent.bottom; topMargin: 6 }
                    values: bridge.cpuHistory
                    tone: Theme.gold
                }
            }
        }
    }

    HudPanel {
        title: "Voice"
        glyph: Theme.glyphs.voice
        Layout.fillWidth: true
        Layout.preferredHeight: 170

        ColumnLayout {
            anchors.fill: parent
            spacing: 8
            Waveform {
                Layout.fillWidth: true
                Layout.preferredHeight: 50
                levels: bridge.levels
                tone: bridge.state === "speaking" ? Theme.gold : Theme.cyan
            }
            Text {
                Layout.fillWidth: true
                text: bridge.connected ? bridge.stateText : "Not running"
                elide: Text.ElideRight
                font.family: Theme.body; font.pixelSize: 13
                color: Theme.moodColor(bridge.connected ? bridge.state : "asleep")
            }
            RowLayout {
                Layout.fillWidth: true
                spacing: 6
                HudButton {
                    Layout.fillWidth: true
                    text: "Talk"
                    glyph: Theme.glyphs.mic
                    tone: Theme.gold
                    solid: true
                    enabled: bridge.connected && bridge.state !== "paused"
                    tip: "Start listening now (or just say \"Hey Jarvis\")"
                    onClicked: bridge.talk()
                }
                HudButton {
                    glyph: bridge.state === "paused" ? Theme.glyphs.mic : Theme.glyphs.micOff
                    text: bridge.state === "paused" ? "Listen" : "Mute"
                    enabled: bridge.connected
                    tip: bridge.state === "paused" ? "Turn the microphone back on" : "Turn the microphone off until you turn it on again"
                    onClicked: bridge.pause(bridge.state !== "paused")
                }
                HudButton {
                    glyph: Theme.glyphs.stop
                    tone: Theme.bad
                    enabled: bridge.connected
                    tip: "Stop everything Jarvis is doing (" + (bridge.settings.kill_switch || "Ctrl+Alt+J").toUpperCase() + ")"
                    onClicked: bridge.stop()
                }
            }
        }
    }

    HudPanel {
        title: "Free AI limits"
        glyph: Theme.glyphs.spark
        Layout.fillWidth: true
        Layout.fillHeight: true
        headerRight: Text {
            text: "TODAY"
            font.family: Theme.hud; font.pointSize: 7.875; font.letterSpacing: 1.6
            color: Theme.textFaint
            anchors.verticalCenter: parent.verticalCenter
        }

        ListView {
            id: limits
            anchors.fill: parent
            model: bridge.usageModel
            spacing: 6
            clip: true
            interactive: contentHeight > height
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: HudScrollBar {}
            delegate: Item {
                id: u
                required property string provider
                required property string modelName
                required property var used
                required property var limit
                required property bool has_key
                required property var resting_s
                required property string alert
                required property string service
                required property string serviceName
                readonly property string wait: {
                    const minutes = Math.ceil((resting_s || 0) / 60), h = Math.floor(minutes / 60), m = minutes % 60
                    return h === 0 ? m + " min" : m === 0 ? h + " h" : h + " h " + m + " min"
                }
                width: ListView.view.width - 6
                height: 28
                opacity: has_key ? 1 : 0.5
                AbstractButton {
                    id: sign
                    objectName: "limitAlert"
                    visible: u.alert !== ""
                    width: 22; height: 20
                    hoverEnabled: true
                    focusPolicy: Qt.TabFocus
                    Accessible.name: ToolTip.text
                    onClicked: bridge.openKeyPage(u.service)
                    ToolTip.visible: hovered
                    ToolTip.delay: 300
                    ToolTip.text: (u.alert === "key" ? u.serviceName + " doesn't accept your key any more.\nClick to make a new one."
                        : "Used up for now." + (u.resting_s > 0 ? " Back in " + u.wait + "." : "") + "\nClick to open " + u.serviceName + "'s key page.\n"
                          + "A new key in the same account has the same limit.")
                    background: Rectangle {
                        radius: 3
                        color: Theme.fade(Theme.warn, sign.down ? 0.4 : sign.hovered || sign.visualFocus ? 0.25 : 0)
                    }
                    contentItem: Glyph {
                        text: Theme.glyphs.warning; size: 14
                        color: u.alert === "key" ? Theme.bad : Theme.warn
                    }
                    HoverHandler { cursorShape: Qt.PointingHandCursor }
                }
                Row {
                    x: sign.visible ? sign.width + 4 : 0
                    width: parent.width - usedText.width - 8 - x
                    spacing: 7
                    clip: true
                    Text {
                        id: modelText
                        text: u.modelName
                        font.family: Theme.body; font.pointSize: 9.375
                        color: Theme.text
                    }
                    Text {
                        anchors.baseline: modelText.baseline
                        text: u.provider
                        font.family: Theme.hud; font.capitalization: Font.AllUppercase; font.pointSize: 7.125; font.letterSpacing: 1.4
                        color: Theme.textFaint
                    }
                }
                Text {
                    id: usedText
                    anchors.right: parent.right
                    text: !u.has_key ? "no key yet"
                        : u.alert === "key" ? "key refused"
                        : u.resting_s > 0 ? (u.alert !== "" ? "back in " : "resting ") + u.wait
                        : (u.used || 0) + (u.limit ? " / " + u.limit : "")
                    font.family: Theme.display; font.pointSize: 8.625
                    color: u.alert === "key" ? Theme.bad : u.resting_s > 0 || u.alert !== "" ? Theme.warn : Theme.textDim
                }
                Rectangle {
                    anchors.bottom: parent.bottom
                    width: parent.width; height: 3
                    color: Theme.fade(Theme.cyan, 0.12)
                    Rectangle {
                        height: parent.height
                        width: u.limit ? parent.width * Math.min(1, (u.used || 0) / u.limit) : 0
                        color: (u.used || 0) / (u.limit || 1) > 0.8 ? Theme.warn : Theme.cyan
                    }
                }
            }
        }
        Text {
            anchors.centerIn: parent
            visible: limits.count === 0
            text: bridge.connected ? "No AI used yet today." : "—"
            font.family: Theme.body; font.pointSize: 9.375
            color: Theme.textFaint
        }
    }
}
