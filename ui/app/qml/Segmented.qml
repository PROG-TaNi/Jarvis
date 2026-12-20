import QtQuick

// Pick one of a few: [{value, label}, ...]
Row {
    id: seg
    property var options: []
    property var current: options.length ? options[0].value : ""
    spacing: 4

    Repeater {
        model: seg.options
        HudButton {
            required property var modelData
            compact: true
            text: modelData.label
            tone: seg.current === modelData.value ? Theme.gold : Theme.cyan
            solid: seg.current === modelData.value
            onClicked: seg.current = modelData.value
        }
    }
}
