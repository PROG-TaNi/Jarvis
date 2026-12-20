import QtQuick
import QtQuick.Shapes

// A glass panel with two cut corners and bright marks along them.
// (An Item around the Shape, so the outline never decides the panel's size.)
Item {
    id: f
    property real cut: 14
    property color fill: Theme.panelTop
    property color fill2: Theme.panelBottom
    property color stroke: Theme.line
    property real strokeWidth: 1
    property color accent: Theme.cyan
    property real accentLength: 22

    Shape {
    anchors.fill: parent
    preferredRendererType: Shape.CurveRenderer

    ShapePath {
        strokeColor: f.stroke
        strokeWidth: f.strokeWidth
        fillGradient: LinearGradient {
            x1: 0; y1: 0; x2: 0; y2: f.height
            GradientStop { position: 0; color: f.fill }
            GradientStop { position: 1; color: f.fill2 }
        }
        startX: f.cut; startY: 0.5
        PathLine { x: f.width - 0.5; y: 0.5 }
        PathLine { x: f.width - 0.5; y: f.height - f.cut }
        PathLine { x: f.width - f.cut; y: f.height - 0.5 }
        PathLine { x: 0.5; y: f.height - 0.5 }
        PathLine { x: 0.5; y: f.cut }
        PathLine { x: f.cut; y: 0.5 }
    }
    ShapePath {
        strokeColor: f.accentLength > 0 ? f.accent : "transparent"
        strokeWidth: 2
        fillColor: "transparent"
        capStyle: ShapePath.FlatCap
        joinStyle: ShapePath.MiterJoin
        startX: 1; startY: f.cut + f.accentLength
        PathLine { x: 1; y: f.cut }
        PathLine { x: f.cut; y: 1 }
        PathLine { x: f.cut + f.accentLength; y: 1 }
        PathMove { x: f.width - 1; y: f.height - f.cut - f.accentLength }
        PathLine { x: f.width - 1; y: f.height - f.cut }
        PathLine { x: f.width - f.cut; y: f.height - 1 }
        PathLine { x: f.width - f.cut - f.accentLength; y: f.height - 1 }
    }
    }
}
