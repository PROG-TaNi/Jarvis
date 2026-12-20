import QtQuick
import QtQuick.Shapes
import QtQuick.Window

// The golden orb as a desktop pet. Its bright core is its eye: it follows your mouse, and blinks now and then.
//   click: talk  ·  double-click: type  ·  right-click: menu  ·  drag: put it somewhere else  ·  wheel: bigger or smaller
//   drop a file on it: it asks what to do with it  ·  stroke it with the mouse: it likes that
Window {
    id: win
    width: Math.round(pet.size * 1.36); height: width
    visible: false
    color: "transparent"
    title: "Jarvis pet"
    flags: Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowDoesNotAcceptFocus | Qt.NoDropShadowWindowHint

    readonly property string mood: bridge.connected ? bridge.state : (bridge.waking ? "thinking" : "asleep")
    readonly property bool voiced: ["listening", "speaking", "asking", "dictating"].indexOf(mood) >= 0
    readonly property bool thinking: ["hearing", "thinking", "acting"].indexOf(mood) >= 0
    readonly property bool quiet: mood === "idle" || mood === "paused" || mood === "asleep"
    readonly property bool lively: !quiet || touch.containsMouse || drop.containsDrag || happy > 0.01
    property bool dozing: false          // nothing has happened for a while: it moves less, and costs less
    property real spin: 0
    property real glow: 0
    property real happy: 0               // 1 when you stroke it, then it fades
    property real blink: 1               // 1: its eye is open
    property point gaze: Qt.point(0, 0)  // where it looks, -1 to 1
    property real clock: 0

    onLivelyChanged: { dozing = false; if (lively) doze.stop(); else doze.restart() }
    Timer { id: doze; interval: 180000; running: true; onTriggered: win.dozing = win.quiet }

    // 30 pictures a second while something is going on, 14 when it's only there, 5 when it dozes
    Timer {
        id: frames
        property double last: 0
        interval: win.lively ? 33 : win.dozing || win.mood === "asleep" ? 200 : 70
        repeat: true
        running: win.visible
        onTriggered: {
            const now = Date.now(), dt = last > 0 ? Math.min((now - last) / 1000, 0.3) : 0.05
            last = now
            win.clock += dt
            win.spin += dt * (win.thinking ? 4.2 : win.voiced ? 1.8 : win.mood === "asleep" || win.mood === "paused" ? 0.25 : win.dozing ? 0.5 : 1)
            win.glow += ((win.voiced ? bridge.level : 0) - win.glow) * Math.min(1, dt * 9)
            win.happy = Math.max(0, win.happy - dt * 0.5)
            const p = pet.pointer(), dx = p.x - (win.x + win.width / 2), dy = p.y - (win.y + win.height / 2)
            const far = Math.max(1, Math.sqrt(dx * dx + dy * dy)), much = win.thinking || win.mood === "asleep" ? 0 : Math.min(1, far / 160), ease = Math.min(1, dt * 7)
            win.gaze = Qt.point(win.gaze.x + (dx / far * much - win.gaze.x) * ease, win.gaze.y + (dy / far * much - win.gaze.y) * ease)
        }
    }
    Timer {
        interval: 5200; repeat: true; running: win.visible && !win.dozing && win.mood !== "asleep"
        onTriggered: { blinking.restart(); interval = 3000 + Math.random() * 6000 }
    }
    SequentialAnimation {
        id: blinking
        NumberAnimation { target: win; property: "blink"; to: 0.12; duration: 80 }
        NumberAnimation { target: win; property: "blink"; to: 1; duration: 140 }
    }

    // --- how it reacts -----------------------------------------------------------------------------

    function react(how) {
        if (how === "done" || how === "hello") { hop.restart(); if (how === "done") sign.show(true) }
        else if (how === "sorry") { shake.restart(); sign.show(false) }
    }
    Connections { target: pet; function onReacted(how) { win.react(how) } function onTypingWanted() { box.open() } }
    Timer { interval: 2600; repeat: true; triggeredOnStart: true; running: !!bridge.question && bridge.connected; onTriggered: hop.restart() }   // it needs your yes

    SequentialAnimation {
        id: hop
        NumberAnimation { target: body; property: "squash"; to: 0.12; duration: 90; easing.type: Easing.OutQuad }
        ParallelAnimation {
            NumberAnimation { target: body; property: "lift"; to: 0.13; duration: 170; easing.type: Easing.OutQuad }
            NumberAnimation { target: body; property: "squash"; to: -0.08; duration: 170 }
        }
        NumberAnimation { target: body; property: "lift"; to: 0; duration: 170; easing.type: Easing.InQuad }
        NumberAnimation { target: body; property: "squash"; to: 0.1; duration: 70 }
        NumberAnimation { target: body; property: "squash"; to: 0; duration: 220; easing.type: Easing.OutBack }
    }
    SequentialAnimation {
        id: shake
        loops: 3
        NumberAnimation { target: body; property: "aside"; to: 0.05; duration: 55 }
        NumberAnimation { target: body; property: "aside"; to: -0.05; duration: 110 }
        NumberAnimation { target: body; property: "aside"; to: 0; duration: 55 }
    }
    SequentialAnimation {
        id: gulp   // it swallows a file
        NumberAnimation { target: body; property: "squash"; to: -0.14; duration: 110 }
        NumberAnimation { target: body; property: "squash"; to: 0.14; duration: 130 }
        NumberAnimation { target: body; property: "squash"; to: 0; duration: 260; easing.type: Easing.OutBack }
    }

    // --- the orb ---------------------------------------------------------------------------------------

    Item {
        id: body
        property real lift: 0      // all in parts of its size
        property real aside: 0
        property real squash: 0
        property real tilt: 0
        readonly property real s: pet.size
        width: s; height: s
        x: (win.width - s) / 2 + aside * s + (win.happy > 0 ? Math.sin(win.clock * 22) * 0.012 * s * win.happy : 0)
        y: (win.height - s) / 2 - lift * s + Math.sin(win.clock * (win.dozing ? 0.8 : 1.6)) * 0.018 * s
        rotation: tilt
        opacity: win.mood === "asleep" ? 0.45 : win.mood === "paused" ? 0.6 : win.dozing ? 0.8 : 1
        Behavior on opacity { NumberAnimation { duration: 600 } }
        Behavior on tilt { NumberAnimation { duration: 160 } }
        transform: Scale { origin.x: body.s / 2; origin.y: body.s; xScale: 1 + body.squash; yScale: 1 - body.squash }

        component Layer: Image {
            anchors.fill: parent
            smooth: true; mipmap: true
            sourceSize: Qt.size(Math.min(640, pet.size * 2), Math.min(640, pet.size * 2))
        }

        Item {
            id: sphere
            anchors.fill: parent
            scale: 1 + win.glow * 0.08 + (drop.containsDrag ? 0.09 : touch.containsMouse ? 0.03 : 0) + (win.mood === "listening" ? 0.04 : 0)
            Behavior on scale { NumberAnimation { duration: 120 } }
            Image {
                anchors.centerIn: parent
                width: parent.width * 1.17; height: width   // dark glass, so it's golden on a white page too, and a glow that fades out before the window ends
                source: Theme.asset("orb/body.png"); smooth: true
                opacity: 0.85 + win.glow * 0.15 + (touch.containsMouse ? 0.1 : 0)
            }
            Layer { source: Theme.asset("orb/shell.png"); rotation: win.spin * 5 }
            Layer { source: Theme.asset("orb/inner.png"); rotation: -win.spin * 8; opacity: 0.9 }
            Layer { source: Theme.asset("orb/arcs.png"); rotation: 40 + win.spin * 2.5 }
            Layer { source: Theme.asset("orb/swirl.png"); rotation: win.spin * 16 }
            Image {   // its eye
                width: parent.width * (0.48 + win.glow * 0.16 + win.happy * 0.06); height: width
                x: (parent.width - width) / 2 + win.gaze.x * parent.width * 0.11
                y: (parent.height - height) / 2 + win.gaze.y * parent.height * 0.11
                source: Theme.asset("orb/core.png"); smooth: true
                opacity: win.mood === "asleep" ? 0.25 : 0.85 + win.glow * 0.15
                transform: Scale { origin.y: body.s * 0.24; yScale: win.mood === "paused" ? 0.35 : win.blink }
            }
        }

        Item {   // the voice, as bars around it
            anchors.fill: parent
            visible: win.voiced
            Repeater {
                model: win.voiced ? 40 : 0
                Item {
                    required property int index
                    anchors.fill: parent
                    rotation: index * 9
                    Rectangle {
                        width: Math.max(1.5, body.s * 0.012); radius: width / 2
                        height: 1.5 + body.s * 0.1 * (bridge.levels[index] || 0)
                        x: (parent.width - width) / 2; y: body.s * 0.075 - height
                        color: Theme.moodColor(win.mood); opacity: 0.9
                    }
                }
            }
        }
        component Ring: Shape {
            property color tone: Theme.cyan
            property real from: 0
            property real sweep: 360
            property real thick: Math.max(1.5, body.s * 0.016)
            anchors.fill: parent
            preferredRendererType: Shape.CurveRenderer
            ShapePath {
                strokeColor: tone; strokeWidth: thick; fillColor: "transparent"; capStyle: ShapePath.RoundCap
                PathAngleArc { centerX: body.s / 2; centerY: body.s / 2; radiusX: body.s * 0.445; radiusY: radiusX; startAngle: from; sweepAngle: sweep }
            }
        }
        Ring { visible: win.thinking; tone: Theme.moodColor(win.mood); sweep: 80; rotation: win.spin * 55 }
        Ring { visible: win.thinking; tone: Theme.fade(Theme.moodColor(win.mood), 0.6); sweep: 40; from: 180; rotation: win.spin * 55 }
        Ring { visible: win.mood === "listening" || win.mood === "dictating"; tone: Theme.moodColor(win.mood); opacity: 0.55 + 0.35 * Math.sin(win.clock * 5) }
        Ring { visible: win.mood === "asking"; tone: Theme.gold; thick: Math.max(2, body.s * 0.024); opacity: 0.6 + 0.4 * Math.sin(win.clock * 8) }
        Ring { visible: pet.timerShare >= 0 && win.quiet; tone: Theme.cyan; from: -90; sweep: 360 * Math.max(0.01, pet.timerShare); opacity: 0.85 }   // what is left of a timer

        Rectangle {   // the microphone is off, or a question of a task went well or not
            id: sign
            property bool good: true
            property bool shown: false
            function show(well) { good = well; shown = true; away.restart() }
            readonly property bool muted: win.mood === "paused"
            visible: muted || shown
            width: Math.max(20, body.s * 0.22); height: width; radius: width / 2
            anchors { right: parent.right; bottom: parent.bottom; margins: body.s * 0.1 }
            color: "#F0061426"
            border { width: 1.5; color: shown ? (good ? Theme.good : Theme.bad) : Theme.textDim }
            Glyph { anchors.centerIn: parent; size: parent.width * 0.5; text: sign.shown ? (sign.good ? Theme.glyphs.check : Theme.glyphs.cancel) : Theme.glyphs.micOff; color: parent.border.color }
            Timer { id: away; interval: 2200; onTriggered: sign.shown = false }
        }
        Repeater {   // asleep: click it to wake Jarvis
            model: win.mood === "asleep" ? 3 : 0
            Text {
                required property int index
                readonly property real t: (win.clock * 0.35 + index / 3) % 1
                x: body.s * (0.66 + 0.16 * t); y: body.s * (0.3 - 0.3 * t)
                text: "z"; font.family: Theme.display; font.pixelSize: body.s * (0.09 + 0.07 * t)
                color: Theme.cyanHi; opacity: Math.sin(t * Math.PI)
            }
        }
    }

    // --- what you do with it -------------------------------------------------------------------------------

    MouseArea {
        id: touch
        anchors.fill: parent
        acceptedButtons: Qt.LeftButton | Qt.RightButton
        hoverEnabled: true
        cursorShape: dragging ? Qt.ClosedHandCursor : Qt.PointingHandCursor
        property point grip
        property bool dragging: false
        property real lastX: 0
        property int way: 0
        property int strokes: 0

        onPressed: m => { grip = Qt.point(m.x, m.y); dragging = false }
        onPositionChanged: m => {
            if (pressedButtons & Qt.LeftButton) {
                const dx = m.x - grip.x, dy = m.y - grip.y
                if (!dragging && Math.abs(dx) + Math.abs(dy) > 6) { dragging = true; once.stop() }
                if (dragging) { win.x += dx; win.y += dy; body.tilt = Math.max(-14, Math.min(14, dx * 1.6)) }
                return
            }
            const step = m.x - lastX   // to and fro over it, without pressing: you're stroking it
            if (Math.abs(step) > 2) {
                const now = step > 0 ? 1 : -1
                if (now !== way) { way = now; strokes++; calm.restart(); if (strokes >= 5) win.happy = 1 }
                lastX = m.x
            }
        }
        onReleased: m => {
            body.tilt = 0
            if (dragging) { dragging = false; hop.restart(); pet.moved(); return }
            if (m.button === Qt.RightButton) { pet.menu(); return }
            if (once.running) { once.stop(); box.open() } else once.restart()
        }
        onWheel: w => pet.grow(w.angleDelta.y > 0 ? 10 : -10)
        Timer { id: calm; interval: 900; onTriggered: touch.strokes = 0 }
        Timer { id: once; interval: 260; onTriggered: bridge.connected ? bridge.talk() : bridge.wake() }
    }
    DropArea {
        id: drop
        anchors.fill: parent
        onDropped: d => {
            if (d.hasUrls && d.urls.some(u => u.toString().startsWith("file:"))) { pet.take(d.urls); gulp.restart(); box.open() }
            else if (d.hasText) { gulp.restart(); box.open(d.text.trim().slice(0, 1500)) }
            d.accept(Qt.CopyAction)
        }
    }

    // --- next to it --------------------------------------------------------------------------------------------

    PetBubble { id: bubble; objectName: "bubble"; owner: win; hidden: box.visible }
    PetBox { id: box; objectName: "box"; owner: win }
}
