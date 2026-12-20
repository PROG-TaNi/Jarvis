import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import Jarvis 1.0

// Jarvis's colour: one you choose, the mood of its answers, or the time of day. With the sphere next to it, to see what you get.
HudPanel {
    id: panel
    property var app
    readonly property string mode: bridge.settings.colour_follows || "one"
    readonly property string chosen: bridge.settings.colour || "#FF961E"
    readonly property real wanted: inside.implicitHeight + 62    // how high it has to be

    title: "Jarvis's colour"
    glyph: Theme.glyphs.brightness
    accent: bridge.tint

    component Swatch: Rectangle {
        property string tone
        property string label
        readonly property bool on: panel.chosen.toUpperCase() === tone.toUpperCase()
        width: 25; height: 25; radius: 12.5
        color: tone
        border { width: on ? 3 : 1; color: on ? Theme.text : Theme.fade(Theme.text, 0.35) }
        scale: over.containsMouse ? 1.12 : 1
        Behavior on scale { NumberAnimation { duration: 90 } }
        MouseArea {
            id: over
            anchors.fill: parent
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onClicked: bridge.setSetting("look.colour", tone)
            ToolTip.visible: containsMouse; ToolTip.delay: 400; ToolTip.text: label
        }
    }

    ColumnLayout {
        id: inside
        anchors { left: parent.left; right: parent.right }
        spacing: 8

        Row {
            spacing: 4
            Repeater {
                model: [{ value: "one", label: "One colour" }, { value: "mood", label: "Its mood" }, { value: "day", label: "Time of day" }]
                HudButton {
                    required property var modelData
                    objectName: "follow-" + modelData.value
                    compact: true
                    text: modelData.label
                    tone: panel.mode === modelData.value ? Theme.gold : Theme.cyan
                    solid: panel.mode === modelData.value
                    onClicked: bridge.setSetting("look.follow", modelData.value)
                }
            }
        }
    RowLayout {
        Layout.fillWidth: true
        spacing: 14

        HoloSphere {
            id: look
            Layout.preferredWidth: panel.width < 420 ? 96 : 132; Layout.preferredHeight: Layout.preferredWidth
            Layout.alignment: Qt.AlignTop
            colour: bridge.tint
            Behavior on colour { ColorAnimation { duration: 700 } }
            Connections { target: panel.app; enabled: panel.visible; function onTick(dt) { look.turn(dt) } }
        }

        ColumnLayout {
            Layout.fillWidth: true
            Layout.alignment: Qt.AlignTop
            spacing: 9

            Text {
                Layout.fillWidth: true
                wrapMode: Text.Wrap
                font.family: Theme.body; font.pixelSize: 12
                color: Theme.textDim
                text: panel.mode === "day" ? "Gold in the morning, blue at night, and all the colours of the sky in between."
                    : panel.mode === "mood" ? "The colour shows how an answer feels. Otherwise it has the colour you choose here."
                    : "Choose one, or move the slider for any other."
            }

            Flow {   // the colours to choose from
                visible: panel.mode !== "day"
                Layout.fillWidth: true
                spacing: 7
                Repeater { model: bridge.colours; Swatch { required property var modelData; tone: modelData.colour; label: modelData.name } }
            }
            Slider {   // any other colour
                id: hue
                visible: panel.mode === "one"
                Layout.fillWidth: true
                Layout.preferredHeight: 22
                from: 0; to: 0.999
                readonly property color now: Qt.color(panel.chosen)
                value: Math.max(0, now.hsvHue)
                function tone(v) { return String(Qt.hsva(v, 0.86, 1, 1)).toUpperCase() }
                onMoved: bridge.tryColour(tone(value))
                onPressedChanged: if (!pressed) bridge.setSetting("look.colour", tone(value))
                Keys.onReleased: bridge.setSetting("look.colour", tone(value))
                background: Rectangle {
                    x: hue.leftPadding; y: hue.topPadding + hue.availableHeight / 2 - 4
                    width: hue.availableWidth; height: 8; radius: 4
                    gradient: Gradient {
                        orientation: Gradient.Horizontal
                        GradientStop { position: 0.000; color: "#FF2424" } GradientStop { position: 0.167; color: "#FFFF24" }
                        GradientStop { position: 0.333; color: "#24FF24" } GradientStop { position: 0.500; color: "#24FFFF" }
                        GradientStop { position: 0.667; color: "#2424FF" } GradientStop { position: 0.833; color: "#FF24FF" }
                        GradientStop { position: 1.000; color: "#FF2424" }
                    }
                }
                handle: Rectangle {
                    x: hue.leftPadding + hue.visualPosition * (hue.availableWidth - width)
                    y: hue.topPadding + hue.availableHeight / 2 - height / 2
                    width: 16; height: 16; radius: 8
                    color: hue.tone(hue.value)
                    border { width: 2; color: Theme.text }
                }
            }

            Flow {   // what the colours of its mood mean
                visible: panel.mode === "mood"
                Layout.fillWidth: true
                spacing: 12
                Repeater {
                    model: bridge.moods
                    Row {
                        required property var modelData
                        spacing: 5
                        Rectangle { width: 10; height: 10; radius: 5; color: modelData.colour; anchors.verticalCenter: parent.verticalCenter }
                        Text { text: modelData.name; font.family: Theme.body; font.pixelSize: 12; color: bridge.feeling === modelData.key ? Theme.text : Theme.textDim }
                    }
                }
            }

            Item {   // the whole day, and where it is now
                visible: panel.mode === "day"
                Layout.fillWidth: true
                Layout.preferredHeight: 40
                Row {
                    id: sky
                    anchors { left: parent.left; right: parent.right; top: parent.top; topMargin: 5 }
                    height: 12
                    Repeater { model: bridge.dayColours; Rectangle { required property string modelData; width: sky.width / bridge.dayColours.length; height: sky.height; color: modelData } }
                }
                Rectangle {
                    readonly property date t: new Date(Theme.now * 1000)
                    x: sky.width * (t.getHours() + t.getMinutes() / 60) / 24 - width / 2
                    width: 4; height: 22; radius: 2
                    color: Theme.text
                }
                Repeater {
                    model: ["0", "6", "12", "18", "24"]
                    Text {
                        required property string modelData
                        required property int index
                        x: Math.max(0, Math.min(sky.width - width, sky.width * index / 4 - width / 2)); y: 24
                        text: modelData; font.family: Theme.body; font.pixelSize: 11; color: Theme.textFaint
                    }
                }
            }
        }
    }
    }
}
