import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

// Everything Jarvis can do, with examples to click, the AI models and how to get keys. The text is in ui/app/guide.py.
Item {
    id: page
    property var app
    readonly property var sections: bridge.guide
    property int current: 0
    readonly property var section: sections[current] || ({ title: "", intro: "", cards: [] })

    function show(id) {
        for (let i = 0; i < sections.length; i++)
            if (sections[i].id === id) current = i
    }
    onCurrentChanged: scroller.contentY = 0
    Component.onCompleted: if (startSection !== "") show(startSection)

    RowLayout {
        anchors.fill: parent
        spacing: 14

        HudPanel {
            title: "Guide"
            glyph: Theme.glyphs.help
            Layout.fillWidth: false
            Layout.preferredWidth: 208
            Layout.fillHeight: true
            Flickable {
                anchors.fill: parent
                contentHeight: list.implicitHeight
                clip: true
                boundsBehavior: Flickable.StopAtBounds
                ScrollBar.vertical: HudScrollBar {}
                Column {
                    id: list
                    width: parent.width
                    spacing: 3
                    Repeater {
                        model: page.sections
                        AbstractButton {
                            id: entry
                            required property var modelData
                            required property int index
                            readonly property bool chosen: page.current === index
                            width: list.width
                            implicitHeight: 34
                            hoverEnabled: true
                            focusPolicy: Qt.TabFocus
                            onClicked: page.current = index
                            background: Rectangle {
                                color: Theme.fade(Theme.cyan, entry.chosen ? 0.18 : entry.hovered || entry.visualFocus ? 0.09 : 0)
                                Rectangle { width: 2; height: parent.height; color: Theme.cyan; visible: entry.chosen }
                            }
                            contentItem: Item {
                                Glyph {
                                    id: sign
                                    x: 12; anchors.verticalCenter: parent.verticalCenter
                                    text: Theme.glyph(entry.modelData.glyph); size: 13
                                    color: entry.chosen ? Theme.cyanHi : Theme.textDim
                                }
                                Text {
                                    x: 36; width: parent.width - 40
                                    anchors.verticalCenter: parent.verticalCenter
                                    text: entry.modelData.title
                                    elide: Text.ElideRight
                                    font.family: Theme.body; font.pointSize: 9.75
                                    color: entry.chosen ? Theme.text : Theme.textDim
                                }
                            }
                        }
                    }
                }
            }
        }

        Flickable {
            id: scroller
            Layout.fillWidth: true
            Layout.fillHeight: true
            contentWidth: width
            contentHeight: cards.implicitHeight + 8
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            ScrollBar.vertical: HudScrollBar {}

            ColumnLayout {
                id: cards
                width: scroller.width - 12
                spacing: 10
                Text {
                    Layout.fillWidth: true
                    Layout.topMargin: 2
                    text: page.section.title
                    font.family: Theme.hud; font.pixelSize: 21; font.letterSpacing: 1.6; font.weight: Font.DemiBold
                    color: Theme.cyanHi
                }
                Text {
                    Layout.fillWidth: true
                    Layout.bottomMargin: 2
                    text: page.section.intro
                    textFormat: Text.PlainText
                    wrapMode: Text.Wrap
                    font.family: Theme.body; font.pointSize: 10
                    color: Theme.text
                    lineHeight: 1.12
                }
                Repeater {
                    model: page.section.cards
                    GuideCard {
                        required property var modelData
                        Layout.fillWidth: true
                        item: modelData
                        app: page.app
                    }
                }
            }
        }
    }
}
