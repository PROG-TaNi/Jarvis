import QtQuick
import QtQuick.Shapes

// The row of round buttons at the bottom, one per screen.
Item {
    id: dock
    property var app
    readonly property var pages: [
        { glyph: Theme.glyphs.home, text: "Home" },
        { glyph: Theme.glyphs.tasks, text: "Tasks" },
        { glyph: Theme.glyphs.doc, text: "Documents" },
        { glyph: Theme.glyphs.activity, text: "Activity" },
        { glyph: Theme.glyphs.camera, text: "Camera" },
        { glyph: Theme.glyphs.settings, text: "Settings" },
        { glyph: Theme.glyphs.help, text: "Guide" }
    ]

    width: buttons.implicitWidth + 130
    height: 86

    Shape {
        anchors.fill: parent
        preferredRendererType: Shape.CurveRenderer
        ShapePath {
            strokeColor: Theme.fade(Theme.cyan, 0.5)
            strokeWidth: 1
            fillGradient: LinearGradient {
                x1: 0; y1: 0; x2: 0; y2: dock.height
                GradientStop { position: 0; color: "#330B2440" }
                GradientStop { position: 1; color: "#E00A1D33" }
            }
            startX: 0; startY: dock.height
            PathLine { x: 46; y: 0.5 }
            PathLine { x: dock.width - 46; y: 0.5 }
            PathLine { x: dock.width; y: dock.height }
        }
        ShapePath {
            strokeColor: Theme.cyan
            strokeWidth: 2
            fillColor: "transparent"
            startX: 90; startY: 1
            PathLine { x: dock.width - 90; y: 1 }
        }
    }
    Row {
        id: buttons
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.top: parent.top; anchors.topMargin: 8
        spacing: 8
        Repeater {
            model: dock.pages
            DockButton {
                required property var modelData
                required property int index
                glyph: modelData.glyph
                text: modelData.text
                selected: dock.app.page === index
                badge: index === 1 ? bridge.runningTasks : 0
                onClicked: dock.app.page = index
            }
        }
    }
}
