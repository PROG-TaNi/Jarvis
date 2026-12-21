import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts

// Your phones: add one with a QR code, see which are paired and online, and remove a lost one.
Item {
    id: page
    property var app
    readonly property var phone: bridge.phone || ({})
    readonly property var code: bridge.phoneCode || ({})
    readonly property var phones: (phone.devices || []).filter(d => d.kind === "iphone" || d.kind === "android")
    readonly property var shortcuts: (phone.devices || []).filter(d => d.kind === "siri")

    function ago(t) {
        if (!t) return "never"
        const s = Theme.now - t / 1000
        return s < 90 ? "just now" : s < 3600 ? Math.round(s / 60) + " min ago" : s < 86400 ? Math.round(s / 3600) + " h ago" : Math.round(s / 86400) + " days ago"
    }

    component Phone: Item {
        id: row
        property var item: ({})
        width: ListView.view ? ListView.view.width - 10 : 0
        height: 56
        Text {
            x: 12; y: 8
            text: (row.item.kind === "android" ? "Android" : row.item.kind === "siri" ? "Siri shortcut" : "iPhone") + "  ·  " + (row.item.name || "")
            font.family: Theme.hud; font.pixelSize: 14; color: Theme.gold
        }
        Text {
            x: 12; y: 30
            text: row.item.live ? "Online now" : "Last seen " + page.ago(row.item.seen)
            font.family: Theme.body; font.pixelSize: 12; color: row.item.live ? Theme.good : Theme.textDim
        }
        HudButton {
            anchors.right: parent.right; anchors.verticalCenter: parent.verticalCenter
            text: "Remove"; tone: Theme.warn; tip: "It can't reach your notebook or this laptop any more, and wipes its copy when it next goes online"
            onClicked: bridge.removePhone(row.item.id)
        }
        Rectangle { anchors { left: parent.left; right: parent.right; bottom: parent.bottom } height: 1; color: Theme.fade(Theme.cyan, 0.12) }
    }

    RowLayout {
        anchors.fill: parent
        spacing: 14

        HudPanel {
            title: "Add a phone"
            glyph: Theme.glyphs.phone
            accent: Theme.gold
            Layout.fillWidth: true; Layout.fillHeight: true; Layout.preferredWidth: 10

            ColumnLayout {
                anchors.fill: parent
                spacing: 10

                Text {
                    Layout.fillWidth: true
                    wrapMode: Text.Wrap
                    font.family: Theme.body; font.pixelSize: 13; color: Theme.textDim
                    text: !page.phone.ready ? "The phone apps aren't set up yet. The Guide (Phone) says how: it takes a few minutes, once."
                          : !page.phone.online ? "Waiting for the internet. Phones can only be added while this laptop is online."
                          : "Show a code, then scan it with the phone's camera. On an iPhone, add the page to the Home Screen first (Share, Add to Home Screen), open it from there and type the code."
                }
                HudButton {
                    objectName: "addPhone"
                    text: page.code.code ? "New code" : "Show a code"
                    glyph: Theme.glyphs.add; solid: true
                    enabled: !!page.phone.online
                    onClicked: bridge.addPhone()
                }
                Text {
                    visible: !!page.code.error
                    Layout.fillWidth: true; wrapMode: Text.Wrap
                    text: page.code.error || ""
                    font.family: Theme.body; font.pixelSize: 13; color: Theme.bad
                }
                Text {
                    visible: !!page.code.waiting
                    text: "One moment …"
                    font.family: Theme.body; font.pixelSize: 13; color: Theme.textDim
                }
                Item {
                    Layout.fillWidth: true; Layout.fillHeight: true
                    visible: !!page.code.code
                    Image {
                        id: qr
                        anchors.horizontalCenter: parent.horizontalCenter
                        width: Math.min(parent.width, parent.height - 70, 260); height: width
                        source: page.code.qr || ""
                        smooth: false
                        fillMode: Image.PreserveAspectFit
                    }
                    Text {
                        anchors.top: qr.bottom; anchors.topMargin: 10; anchors.horizontalCenter: parent.horizontalCenter
                        text: page.code.code || ""
                        font.family: Theme.hud; font.pixelSize: 26; font.letterSpacing: 4; color: Theme.cyan
                    }
                    Text {
                        anchors.top: qr.bottom; anchors.topMargin: 48; anchors.horizontalCenter: parent.horizontalCenter
                        text: "Works once, for ten minutes. Never send it to anyone."
                        font.family: Theme.body; font.pixelSize: 12; color: Theme.textFaint
                    }
                }
                Item { Layout.fillHeight: true; visible: !page.code.code }
            }
        }

        HudPanel {
            title: "Your phones"
            glyph: Theme.glyphs.shield
            Layout.fillWidth: true; Layout.fillHeight: true; Layout.preferredWidth: 10

            ColumnLayout {
                anchors.fill: parent
                spacing: 8
                Text {
                    text: page.phone.online ? "Linked: " + (page.phone.url || "").replace("https://", "") : page.phone.ready ? "Offline: your phones keep working with their own copy" : ""
                    font.family: Theme.body; font.pixelSize: 12; color: page.phone.online ? Theme.good : Theme.textDim
                }
                ListView {
                    Layout.fillWidth: true; Layout.fillHeight: true
                    model: page.phones.concat(page.shortcuts)
                    clip: true
                    boundsBehavior: Flickable.StopAtBounds
                    ScrollBar.vertical: HudScrollBar {}
                    delegate: Phone { required property var modelData; item: modelData }
                    Text {
                        anchors.centerIn: parent; width: parent.width - 40
                        visible: parent.count === 0
                        horizontalAlignment: Text.AlignHCenter; wrapMode: Text.Wrap
                        text: "No phone yet."
                        font.family: Theme.body; font.pixelSize: 13; color: Theme.textFaint
                    }
                }
                Text {
                    Layout.fillWidth: true; wrapMode: Text.Wrap
                    text: "Lost a phone? Remove it here: from then on it can't get in. Everything stays locked with a key that only your own devices have."
                    font.family: Theme.body; font.pixelSize: 12; color: Theme.textFaint
                }
            }
        }
    }
}
