import QtQuick
import QtQuick.Controls.Basic
import Jarvis 1.0

// Jarvis: the holographic sphere (ui/app/sphere.py) inside cyan rings. Click it to talk.
Item {
    id: orb
    property var app
    readonly property string mood: bridge.connected ? bridge.state : (bridge.waking ? "thinking" : "asleep")
    readonly property real level: bridge.connected ? bridge.level : 0
    readonly property real s: Math.min(width, height)
    readonly property bool voiced: ["listening", "speaking", "asking", "dictating"].indexOf(mood) >= 0
    readonly property real pace: ["thinking", "acting", "hearing"].indexOf(mood) >= 0 ? 3.4
                                : voiced ? 1.7 : (mood === "asleep" || mood === "paused") ? 0.3 : 1.0
    property real spin: 0
    property real glow: 0
    readonly property var lv: bridge.levels

    Connections {
        target: orb.app
        enabled: orb.visible
        function onTick(dt) {
            orb.spin += dt * orb.pace
            sphere.turn(dt * orb.pace)
            orb.glow += (orb.level - orb.glow) * Math.min(1, dt * 9)
        }
    }

    Item {
        id: stage
        width: orb.s; height: orb.s
        anchors.centerIn: parent

        Image {
            anchors.centerIn: parent
            width: stage.width; height: width
            source: Theme.asset("hud/ring-ticks.png")
            rotation: orb.spin * 1.2
            mipmap: true; smooth: true
            opacity: 0.85
        }
        Image {
            anchors.centerIn: parent
            width: stage.width * 0.98; height: width
            source: Theme.asset("hud/ring-segments.png")
            rotation: -orb.spin * 4.5
            mipmap: true; smooth: true
        }
        Image {
            anchors.centerIn: parent
            width: stage.width * 0.96; height: width
            source: Theme.asset("hud/ring-inner.png")
            rotation: orb.spin * 0.7
            mipmap: true; smooth: true
            opacity: 0.9
        }

        Item {   // the voice, as bars around the orb
            anchors.fill: parent
            opacity: orb.voiced ? 1 : 0
            visible: opacity > 0
            Behavior on opacity { NumberAnimation { duration: 400 } }
            Repeater {
                model: 48
                Item {
                    required property int index
                    anchors.fill: parent
                    rotation: index * 7.5
                    Rectangle {
                        width: Math.max(2, stage.width * 0.006)
                        radius: width / 2
                        height: 2 + stage.width * 0.05 * (orb.lv[index] || 0)
                        x: parent.width / 2 - width / 2
                        y: parent.height / 2 - stage.width * 0.40 - height
                        color: Qt.lighter(bridge.tint, 1.25)
                        opacity: 0.85
                    }
                }
            }
        }

        HoloSphere {
            id: sphere
            anchors.centerIn: parent
            width: Math.round(stage.width * 0.84); height: width
            opacity: orb.mood === "asleep" ? 0.35 : orb.mood === "paused" ? 0.55 : 1
            colour: bridge.tint
            level: orb.glow
            core: (orb.mood === "asleep" ? 0.3 : 1) + (touch.containsMouse ? 0.2 : 0)
            Behavior on opacity { NumberAnimation { duration: 700 } }
            Behavior on colour { ColorAnimation { duration: 900 } }
        }

        MouseArea {
            id: touch
            anchors.centerIn: parent
            width: sphere.width * 0.8; height: width
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onClicked: bridge.connected ? bridge.talk() : bridge.wake()
            ToolTip.visible: containsMouse
            ToolTip.delay: 700
            ToolTip.text: bridge.connected ? "Click to talk, or just say \"Hey Jarvis\"" : "Click to wake Jarvis up"
        }
    }
}
