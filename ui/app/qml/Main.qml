import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import QtQuick.Window

ApplicationWindow {
    id: window
    width: Math.min(startWidth, Screen.desktopAvailableWidth - 24)
    height: Math.min(startHeight, Screen.desktopAvailableHeight - 24)
    minimumWidth: 1040
    minimumHeight: 660
    visible: true
    title: "Jarvis"
    color: "transparent"
    flags: previewMode ? (Qt.Tool | Qt.FramelessWindowHint) : (Qt.Window | Qt.FramelessWindowHint)
    font.family: Theme.body

    property int page: startPage
    property bool glass: false            // the blurred desktop shows through (set by ui/app/main.py)
    property var demo: null
    readonly property bool shown: visible && visibility !== Window.Minimized && visibility !== Window.Hidden
    readonly property bool maximized: visibility === Window.Maximized
    readonly property bool busy: ["listening", "hearing", "thinking", "acting", "speaking", "asking", "dictating"].indexOf(bridge.state) >= 0

    // One clock drives every animation: 30 frames a second while Jarvis is busy, 16 when it's quiet,
    // 10 when you're in another window, none when this one is minimised. That keeps the laptop cool.
    signal tick(real dt)
    Timer {
        id: frames
        interval: !window.active ? 100 : window.busy ? 33 : 60
        repeat: true
        running: window.shown
        property double last: 0
        onTriggered: {
            const now = Date.now()
            const dt = last > 0 ? Math.min((now - last) / 1000, 0.25) : interval / 1000
            last = now
            window.tick(dt)
        }
        onRunningChanged: last = 0
    }
    Binding { target: bridge; property: "watching"; value: window.shown }

    Component.onCompleted: {
        if (previewMode) {
            x = -6000; y = -6000
        } else {
            x = Screen.virtualX + Math.max(0, (Screen.desktopAvailableWidth - width) / 2)
            y = Screen.virtualY + Math.max(0, (Screen.desktopAvailableHeight - height) / 2)
        }
    }

    function tryOut(words) {
        page = 0
        home.fill(words)
    }
    function openGuide(section) {
        guide.show(section)
        page = 6
    }
    function write() {
        page = 2
        documents.focusTopic()
    }

    background: Item {
        Rectangle { anchors.fill: parent; color: Theme.ink; visible: !window.glass }
        Image { anchors.fill: parent; source: Theme.asset("hud/backdrop.png"); smooth: true }
        Image { anchors.fill: parent; source: Theme.asset("hud/grid.png"); fillMode: Image.Tile }
        HudFrame {
            anchors.fill: parent
            visible: !window.maximized
            cut: 22
            fill: "transparent"; fill2: "transparent"
            stroke: Theme.fade(Theme.cyan, 0.3)
            accent: Theme.fade(Theme.cyan, 0.9)
            accentLength: 70
        }
    }

    TopBar {
        id: top
        app: window
        anchors { left: parent.left; right: parent.right; top: parent.top }
    }

    // Jarvis itself runs on in the background, so a new key or feature needs a restart of Jarvis, not only of this window
    Item {
        id: renew
        objectName: "restartStrip"
        readonly property bool needed: bridge.outdated || bridge.restarting
        visible: needed
        anchors { left: parent.left; right: parent.right; top: top.bottom; leftMargin: 18; rightMargin: 18 }
        height: needed ? 44 : 0
        HudFrame {
            anchors { fill: parent; bottomMargin: 6 }
            cut: 8; accentLength: 0
            stroke: Theme.fade(Theme.gold, 0.6)
            fill: Theme.fade(Theme.gold, 0.12); fill2: Theme.fade(Theme.gold, 0.05)
        }
        RowLayout {
            anchors { fill: parent; leftMargin: 14; rightMargin: 8; bottomMargin: 6 }
            spacing: 10
            Glyph { text: Theme.glyphs.info; size: 14; color: Theme.gold }
            Text {
                Layout.fillWidth: true
                text: bridge.restarting ? "Jarvis is restarting…" : "Jarvis or its keys have changed since it started. Restart it to use what's new. This window stays open."
                elide: Text.ElideRight
                font.family: Theme.body; font.pointSize: 9.75
                color: Theme.text
            }
            HudButton { objectName: "restartButton"; visible: !bridge.restarting; compact: true; solid: true; tone: Theme.gold; text: "Restart Jarvis"; onClicked: bridge.restartJarvis() }
        }
    }

    RowLayout {
        anchors { left: parent.left; right: parent.right; top: renew.needed ? renew.bottom : top.bottom; bottom: dock.top; leftMargin: 18; rightMargin: 18; topMargin: 2; bottomMargin: 2 }
        spacing: 14
        SideColumn {
            app: window
            Layout.fillWidth: false
            Layout.preferredWidth: 286
            Layout.fillHeight: true
        }
        StackLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            currentIndex: window.page
            HomePage { id: home; app: window }
            TasksPage { app: window }
            DocumentsPage { id: documents; app: window }
            ActivityPage { app: window }
            CameraPage { app: window }
            SettingsPage { app: window }
            GuidePage { id: guide; app: window }
            NotebookPage { app: window }
            PhonePage { app: window }
        }
    }

    Dock {
        id: dock
        app: window
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.bottom: parent.bottom
    }

    Toast {
        id: toast
        anchors.horizontalCenter: parent.horizontalCenter
        anchors.bottom: dock.top
        anchors.bottomMargin: 8
    }

    ResizeEdges {
        anchors.fill: parent
        app: window
        visible: !window.maximized && !previewMode
    }

    Connections {
        target: bridge
        function onToast(text) { toast.show(text) }
    }

    Shortcut { sequence: "Ctrl+1"; onActivated: window.page = 0 }
    Shortcut { sequence: "Ctrl+2"; onActivated: window.page = 1 }
    Shortcut { sequence: "Ctrl+3"; onActivated: window.page = 2 }
    Shortcut { sequence: "Ctrl+4"; onActivated: window.page = 3 }
    Shortcut { sequence: "Ctrl+5"; onActivated: window.page = 4 }
    Shortcut { sequence: "Ctrl+6"; onActivated: window.page = 5 }
    Shortcut { sequence: "Ctrl+7"; onActivated: window.page = 6 }
    Shortcut { sequence: "Ctrl+8"; onActivated: window.page = 7 }
    Shortcut { sequence: "Ctrl+9"; onActivated: window.page = 8 }
    Shortcut { sequence: "F1"; onActivated: window.page = 6 }
}
