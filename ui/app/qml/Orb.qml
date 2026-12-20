import QtQuick
import QtQuick.Controls.Basic

// Jarvis: a gold holographic orb inside cyan rings. The layers are still pictures that only turn,
// which costs the graphics chip next to nothing. Click it to talk.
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
                        y: parent.height / 2 - stage.width * 0.352 - height
                        color: Theme.goldHi
                        opacity: 0.85
                    }
                }
            }
        }

        Item {
            id: sphere
            anchors.centerIn: parent
            width: stage.width * 0.86; height: width
            scale: 1 + 0.012 * Math.sin(orb.spin * 0.9) + orb.glow * 0.07 + (touch.containsMouse ? 0.015 : 0)
            opacity: orb.mood === "asleep" ? 0.32 : orb.mood === "paused" ? 0.5 : 1
            Behavior on opacity { NumberAnimation { duration: 700 } }

            Image {
                anchors.centerIn: parent
                width: parent.width * 1.3; height: width
                source: Theme.asset("orb/glow.png")
                smooth: true
                opacity: 0.5 + orb.glow * 0.5 + (touch.containsMouse ? 0.15 : 0)
            }
            Image { anchors.fill: parent; source: Theme.asset("orb/shell.png"); rotation: orb.spin * 5; mipmap: true; smooth: true }
            Image { anchors.fill: parent; source: Theme.asset("orb/inner.png"); rotation: -orb.spin * 8; mipmap: true; smooth: true; opacity: 0.9 }
            Image { anchors.fill: parent; source: Theme.asset("orb/arcs.png"); rotation: 40 + orb.spin * 2.5; mipmap: true; smooth: true }
            Image { anchors.fill: parent; source: Theme.asset("orb/swirl.png"); rotation: orb.spin * 16; mipmap: true; smooth: true }
            Image {
                anchors.centerIn: parent
                width: parent.width * (0.46 + orb.glow * 0.14); height: width
                source: Theme.asset("orb/core.png")
                smooth: true
                opacity: 0.75 + orb.glow * 0.25
            }
        }

        MouseArea {
            id: touch
            anchors.centerIn: parent
            width: sphere.width * 0.75; height: width
            hoverEnabled: true
            cursorShape: Qt.PointingHandCursor
            onClicked: bridge.connected ? bridge.talk() : bridge.wake()
            ToolTip.visible: containsMouse
            ToolTip.delay: 700
            ToolTip.text: bridge.connected ? "Click to talk, or just say \"Hey Jarvis\"" : "Click to wake Jarvis up"
        }
    }
}
