import QtQuick

// Thin strips along the window's edges, for resizing it (it has no Windows frame).
Item {
    id: edges
    property var app
    readonly property int w: 6

    component Edge: MouseArea {
        property int sides: 0
        onPressed: edges.app.startSystemResize(sides)
    }

    Edge { sides: Qt.LeftEdge; cursorShape: Qt.SizeHorCursor; x: 0; y: edges.w; width: edges.w; height: parent.height - 2 * edges.w }
    Edge { sides: Qt.RightEdge; cursorShape: Qt.SizeHorCursor; x: parent.width - edges.w; y: edges.w; width: edges.w; height: parent.height - 2 * edges.w }
    Edge { sides: Qt.TopEdge; cursorShape: Qt.SizeVerCursor; x: edges.w; y: 0; width: parent.width - 2 * edges.w; height: edges.w }
    Edge { sides: Qt.BottomEdge; cursorShape: Qt.SizeVerCursor; x: edges.w; y: parent.height - edges.w; width: parent.width - 2 * edges.w; height: edges.w }
    Edge { sides: Qt.LeftEdge | Qt.TopEdge; cursorShape: Qt.SizeFDiagCursor; x: 0; y: 0; width: edges.w * 2; height: edges.w * 2 }
    Edge { sides: Qt.RightEdge | Qt.BottomEdge; cursorShape: Qt.SizeFDiagCursor; x: parent.width - edges.w * 2; y: parent.height - edges.w * 2; width: edges.w * 2; height: edges.w * 2 }
    Edge { sides: Qt.RightEdge | Qt.TopEdge; cursorShape: Qt.SizeBDiagCursor; x: parent.width - edges.w * 2; y: 0; width: edges.w * 2; height: edges.w * 2 }
    Edge { sides: Qt.LeftEdge | Qt.BottomEdge; cursorShape: Qt.SizeBDiagCursor; x: 0; y: parent.height - edges.w * 2; width: edges.w * 2; height: edges.w * 2 }
}
