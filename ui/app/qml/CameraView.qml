import QtQuick
import QtQuick.Layouts
import QtQuick.Shapes

// The camera's picture with what Jarvis recognises in it: faces, and the hand that moves the mouse. Mirrored, like a mirror.
Item {
    id: view
    property var app
    property bool live: false                 // there is a picture to show
    property bool waiting: false              // the camera is being switched on
    readonly property var cam: bridge.camera
    readonly property bool learning: cam.learning !== undefined && cam.learning >= 0
    readonly property var bones: [[0, 1, 2, 3, 4], [0, 5, 6, 7, 8], [5, 9, 10, 11, 12], [9, 13, 14, 15, 16], [13, 17, 18, 19, 20], [0, 17]]
    property real phase: 0

    component Corners: Item {
        id: corners
        property color tone: Theme.cyan
        property real size: 14
        Repeater {
            model: 4
            Item {
                id: corner
                required property int index
                width: corners.size; height: corners.size
                x: index % 2 ? corners.width - width : 0
                y: index > 1 ? corners.height - height : 0
                Rectangle { width: parent.width; height: 2; color: corners.tone; y: corner.index > 1 ? parent.height - 2 : 0 }
                Rectangle { width: 2; height: parent.height; color: corners.tone; x: corner.index % 2 ? parent.width - 2 : 0 }
            }
        }
    }

    Connections {
        target: view.app
        enabled: view.visible && view.waiting
        function onTick(dt) { view.phase = (view.phase + dt) % 1000 }
    }

    Item {
        id: screen
        width: Math.min(view.width, view.height * 4 / 3); height: width * 3 / 4
        anchors.centerIn: parent

        Rectangle { anchors.fill: parent; color: "#B3020A14"; border.color: Theme.fade(Theme.cyan, 0.25) }
        Image { anchors.fill: parent; anchors.margins: 1; source: Theme.asset("hud/grid.png"); fillMode: Image.Tile; opacity: 0.7; visible: !view.live }
        Image {
            anchors.fill: parent; anchors.margins: 1
            visible: view.live
            source: view.live ? "image://camera/" + bridge.frame : ""
            cache: false; asynchronous: false; mirror: true
            fillMode: Image.PreserveAspectCrop
        }

        // faces
        Repeater {
            model: view.live ? bridge.faces : []
            Item {
                id: face
                required property var modelData
                readonly property color tone: modelData.you ? Theme.good : Theme.cyan
                x: (1 - modelData.x - modelData.w) * screen.width; y: modelData.y * screen.height
                width: modelData.w * screen.width; height: modelData.h * screen.height
                Corners { anchors.fill: parent; tone: face.tone; size: Math.max(9, face.width * 0.2) }
                Rectangle {
                    anchors.bottom: parent.top; anchors.bottomMargin: 5; anchors.left: parent.left
                    width: name.implicitWidth + 12; height: 17
                    color: Theme.fade(Theme.ink, 0.75); border.color: Theme.fade(face.tone, 0.7)
                    Text {
                        id: name
                        anchors.centerIn: parent
                        text: face.modelData.you ? (bridge.settings.user_name || "You") : "Somebody"
                        font.family: Theme.hud; font.capitalization: Font.AllUppercase; font.pixelSize: 10; font.letterSpacing: 1.3; font.weight: Font.DemiBold
                        color: face.tone
                    }
                }
            }
        }

        // the hand
        Item {
            id: hand
            readonly property var at: view.live ? bridge.hand.map(p => Qt.point((1 - p[0]) * screen.width, p[1] * screen.height)) : []
            anchors.fill: parent
            visible: at.length === 21
            Shape {
                anchors.fill: parent
                preferredRendererType: Shape.CurveRenderer
                ShapePath {
                    strokeColor: Theme.gold; strokeWidth: 2; fillColor: "transparent"
                    capStyle: ShapePath.RoundCap; joinStyle: ShapePath.RoundJoin
                    PathMultiline { paths: hand.at.length === 21 ? view.bones.map(bone => bone.map(n => hand.at[n])) : [] }
                }
            }
            Repeater {
                model: hand.at
                Rectangle {
                    required property var modelData
                    required property int index
                    readonly property bool tip: index === 8 || index === 4
                    width: tip ? 9 : 5; height: width; radius: width / 2
                    x: modelData.x - width / 2; y: modelData.y - height / 2
                    color: tip ? Theme.goldHi : Theme.gold
                }
            }
        }

        // the gesture it recognises
        Rectangle {
            id: sign
            readonly property string words: ({ point: "Pointing", pinch: "Pinch: click", palm: "Open palm: hold it to stop" })[bridge.sign] || ""
            visible: hand.visible && words !== "" && !view.learning
            anchors { left: parent.left; bottom: parent.bottom; margins: 14 }
            width: signText.implicitWidth + 20; height: 24
            color: Theme.fade(Theme.ink, 0.8); border.color: Theme.fade(Theme.gold, 0.7)
            Text {
                id: signText
                anchors.centerIn: parent
                text: sign.words
                font.family: Theme.hud; font.capitalization: Font.AllUppercase; font.pixelSize: 12; font.letterSpacing: 1.3; font.weight: Font.DemiBold
                color: Theme.goldHi
            }
        }

        // nothing to show
        Column {
            anchors.centerIn: parent
            width: parent.width - 60
            spacing: 10
            visible: !view.live
            Item {
                width: 92; height: 92
                anchors.horizontalCenter: parent.horizontalCenter
                Corners { anchors.fill: parent; tone: view.waiting ? Theme.gold : Theme.cyanDim; size: 16 }
                Glyph {
                    anchors.centerIn: parent
                    text: Theme.glyphs.camera; size: 34
                    color: view.waiting ? Theme.gold : view.cam.problem ? Theme.warn : Theme.cyanDim
                    opacity: view.waiting ? 0.6 + 0.4 * Math.sin(view.phase * 6) : 1
                }
            }
            Text {
                width: parent.width
                horizontalAlignment: Text.AlignHCenter; wrapMode: Text.Wrap
                text: !bridge.connected ? "Jarvis is asleep" : view.waiting ? "Switching the camera on…" : view.cam.problem_text ? view.cam.problem_text
                    : view.cam.on ? "The camera is on: " + view.cam.reason : "The camera is off"
                font.family: Theme.display; font.pixelSize: 15
                color: view.cam.problem && !view.waiting ? Theme.warn : Theme.text
            }
            Text {
                width: parent.width
                horizontalAlignment: Text.AlignHCenter; wrapMode: Text.Wrap
                visible: !view.waiting
                text: view.cam.problem === "black" ? "Slide the little cover above the screen to the side, or press F10."
                    : "Jarvis uses it only for what you switch on or ask for. The light next to it shows when."
                font.family: Theme.body; font.pointSize: 9
                color: Theme.textFaint
            }
        }

        // learning your face
        Item {
            visible: view.learning
            anchors { left: parent.left; right: parent.right; bottom: parent.bottom; margins: 1 }
            height: 54
            Rectangle { anchors.fill: parent; color: "#D9061220" }
            Rectangle { width: parent.width * Math.max(0, view.cam.learning || 0); height: 3; color: Theme.gold }
            Text {
                anchors.centerIn: parent
                width: parent.width - 24
                horizontalAlignment: Text.AlignHCenter; elide: Text.ElideRight
                text: view.cam.hint || "Good. Keep turning your head slowly."
                font.family: Theme.display; font.pixelSize: 14
                color: Theme.goldHi
            }
        }

        Corners { anchors.fill: parent; tone: view.live ? Theme.cyan : Theme.cyanDim; size: 22 }
    }
}
