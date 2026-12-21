pragma Singleton
import QtQuick

// Colours, fonts and small helpers shared by every screen of the app.
QtObject {
    id: theme

    readonly property color ink: "#030B17"
    readonly property color panelTop: "#C40B2138"
    readonly property color panelBottom: "#B3061426"
    readonly property color line: "#5239D0FF"
    readonly property color cyan: "#39D0FF"
    readonly property color cyanHi: "#A9EEFF"
    readonly property color cyanDim: "#1C7EA6"
    readonly property color text: "#E3F6FF"
    readonly property color textDim: "#8DB4CC"
    readonly property color textFaint: "#5C8199"
    readonly property color gold: "#FFB938"
    readonly property color goldHi: "#FFDA8C"
    readonly property color amber: "#FF9622"
    readonly property color violet: "#A68DFF"
    readonly property color good: "#47F0B4"
    readonly property color bad: "#FF5A75"
    readonly property color warn: "#FFC550"

    readonly property string display: "Bahnschrift"
    readonly property string hud: "Bahnschrift SemiCondensed"
    readonly property string body: "Segoe UI Variable Text"
    readonly property string icons: "Segoe Fluent Icons"

    // Segoe Fluent Icons; the names match core/describe.py
    readonly property var glyphs: ({
        help: "\uE897", phone: "\uE8EA", eye: "\uE7B3", face: "\uE77B", hand: "\uE7C9",
        open: "", window: "", app: "", search: "", read: "", edit: "", doc: "",
        undo: "", note: "", keyboard: "", mic: "", micOff: "", mouse: "", clipboard: "",
        volume: "", brightness: "", media: "", wifi: "", health: "", camera: "", power: "",
        clock: "", timer: "", globe: "", weather: "", chat: "", stop: "", spark: "",
        home: "", tasks: "", activity: "", settings: "", send: "", minimize: "",
        maximize: "", restore: "", close: "", folder: "", add: "", trash: "", clear: "",
        check: "", cancel: "", error: "", warning: "", info: "", shield: "", lock: "",
        key: "", play: "", pause: "", refresh: "", more: "", battery: "", charging: "",
        cpu: "", memory: "", sliders: "", voice: "", library: "", next: ""
    })

    // the time, for "5 min ago"; moves on every 20 seconds
    property real now: Date.now() / 1000
    property Timer _clock: Timer {
        interval: 20000; running: true; repeat: true
        onTriggered: theme.now = Date.now() / 1000
    }

    function glyph(name) { return glyphs[name] || glyphs.spark }
    function fade(c, a) { return Qt.rgba(c.r, c.g, c.b, a) }
    function asset(name) { return Qt.resolvedUrl("../../assets/" + name) }

    function statusColor(s) {
        switch (s) {
        case "running": return theme.cyan
        case "waiting": return theme.gold
        case "done": return theme.good
        case "failed": case "refused": return theme.bad
        case "declined": return theme.warn
        default: return theme.textDim
        }
    }
    function statusWord(s) {
        return ({ running: "Working", waiting: "Needs your yes", done: "Done", failed: "Failed", refused: "Not allowed",
                  declined: "You said no", stopped: "Stopped" })[s] || s
    }
    function statusGlyph(s) {
        return ({ running: glyphs.refresh, waiting: glyphs.shield, done: glyphs.check, failed: glyphs.error, refused: glyphs.lock,
                  declined: glyphs.cancel, stopped: glyphs.stop })[s] || glyphs.spark
    }
    function moodColor(m) {
        switch (m) {
        case "listening": return theme.cyanHi
        case "hearing": case "thinking": return theme.violet
        case "acting": case "speaking": case "asking": return theme.gold
        case "dictating": return theme.good
        case "paused": return theme.textFaint
        case "asleep": return theme.bad
        default: return theme.cyan
        }
    }
    function ago(at) {
        if (!at) return ""
        const s = Math.max(0, theme.now - at)
        if (s < 50) return "just now"
        if (s < 3600) return Math.round(s / 60) + " min ago"
        if (s < 86400) return Math.round(s / 3600) + " h ago"
        if (s < 172800) return "yesterday"
        return Qt.formatDate(new Date(at * 1000), "d MMM")
    }
    function duration(seconds) {
        const t = Math.max(0, Math.round(seconds))
        const h = Math.floor(t / 3600), m = Math.floor(t % 3600 / 60), s = t % 60
        return (h ? h + ":" + String(m).padStart(2, "0") : String(m)) + ":" + String(s).padStart(2, "0")
    }
    function kindGlyph(kind) {
        return ({ docx: glyphs.doc, doc: glyphs.doc, md: glyphs.note, txt: glyphs.note, pdf: glyphs.read, xlsx: glyphs.library,
                  csv: glyphs.library })[kind] || glyphs.doc
    }
}
