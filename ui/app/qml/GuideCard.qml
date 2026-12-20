import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

// One card of the Guide: what it is, the steps, and examples. Clicking an example puts it in the box on the Home page.
Item {
    id: card
    property var app
    property var item: ({ title: "", text: "", say: [], steps: [], link: [], key: "", chip: "", file: false })
    readonly property bool hasKey: item.key !== "" && !!(bridge.info.keys && bridge.info.keys[item.key])

    implicitHeight: column.implicitHeight + 24

    HudFrame {
        anchors.fill: parent
        cut: 10
        accentLength: 22
        stroke: Theme.fade(Theme.cyan, 0.26)
    }

    ColumnLayout {
        id: column
        anchors { left: parent.left; right: parent.right; top: parent.top; leftMargin: 14; rightMargin: 14; topMargin: 12 }
        spacing: 7

        RowLayout {
            Layout.fillWidth: true
            spacing: 8
            Text {
                Layout.fillWidth: true
                text: card.item.title
                textFormat: Text.PlainText
                wrapMode: Text.Wrap
                font.family: Theme.body; font.pointSize: 10.5; font.weight: Font.DemiBold
                color: Theme.text
            }
            Chip { visible: card.item.chip !== ""; text: card.item.chip }
            Chip {
                visible: card.item.key !== ""
                text: card.hasKey ? "Key is set" : "No key yet"
                tone: card.hasKey ? Theme.good : Theme.warn
            }
        }
        Text {
            visible: text !== ""
            Layout.fillWidth: true
            text: card.item.text
            textFormat: Text.PlainText
            wrapMode: Text.Wrap
            font.family: Theme.body; font.pointSize: 9.375
            color: Theme.textDim
            lineHeight: 1.12
        }
        Repeater {
            model: card.item.steps
            RowLayout {
                id: step
                required property string modelData
                required property int index
                Layout.fillWidth: true
                spacing: 9
                Text {
                    Layout.alignment: Qt.AlignTop
                    Layout.preferredWidth: 14
                    horizontalAlignment: Text.AlignRight
                    text: step.index + 1
                    font.family: Theme.hud; font.pixelSize: 13; font.weight: Font.DemiBold
                    color: Theme.gold
                }
                Text {
                    Layout.fillWidth: true
                    text: step.modelData
                    textFormat: Text.PlainText
                    wrapMode: Text.Wrap
                    font.family: Theme.body; font.pointSize: 9.375
                    color: Theme.text
                    lineHeight: 1.1
                }
            }
        }
        Flow {
            id: examples
            visible: card.item.say.length > 0
            Layout.fillWidth: true
            Layout.topMargin: 1
            spacing: 6
            Repeater {
                model: card.item.say
                AbstractButton {
                    id: example
                    required property string modelData
                    width: Math.min(examples.width, words.implicitWidth + 22)
                    height: Math.max(28, words.height + 10)
                    hoverEnabled: true
                    focusPolicy: Qt.TabFocus
                    ToolTip.visible: hovered
                    ToolTip.text: "Put this in the box on the Home page"
                    ToolTip.delay: 600
                    onClicked: card.app.tryOut(modelData)
                    background: Rectangle {
                        radius: 3
                        color: Theme.fade(Theme.cyan, example.down ? 0.26 : example.hovered || example.visualFocus ? 0.17 : 0.07)
                        border.color: Theme.fade(Theme.cyan, example.hovered || example.visualFocus ? 0.8 : 0.32)
                        border.width: 1
                    }
                    contentItem: Item {
                        Text {
                            id: words
                            x: 11; anchors.verticalCenter: parent.verticalCenter
                            anchors.verticalCenterOffset: /[\u0900-\u097F]/.test(example.modelData) ? 2 : 0   // this script sits higher in its line
                            width: Math.min(implicitWidth, examples.width - 22)
                            text: "“" + example.modelData + "”"
                            textFormat: Text.PlainText
                            wrapMode: Text.Wrap
                            font.family: Theme.body; font.pointSize: 9.375
                            color: Theme.cyanHi
                        }
                    }
                }
            }
        }
        RowLayout {
            visible: card.item.link.length > 0 || card.item.file
            Layout.topMargin: 2
            spacing: 8
            HudButton {
                visible: card.item.link.length > 0
                compact: true
                solid: !card.hasKey
                glyph: Theme.glyphs.globe
                text: card.item.link[0] || ""
                tip: card.item.link[1] || ""
                onClicked: bridge.openUrl(card.item.link[1])
            }
            HudButton {
                visible: card.item.file
                compact: true
                glyph: Theme.glyphs.key
                text: "Open the key file"
                onClicked: bridge.openKeys()
            }
        }
    }
}
