pragma ComponentBehavior: Bound
import QtQuick
import Hostd.Shell as Core

// What the buttons do now, named for the input used last.
Row {
    id: hints

    required property Core.Menu menu
    objectName: "hints"
    spacing: Theme.spaceXl

    Repeater {
        model: hints.menu.hintList

        Row {
            id: hint
            required property var modelData
            spacing: Theme.spaceS

            // The button as a square cap: a key's is a hairline box; a pad's A
            // and Y are filled in their usual hues (choose, options), B is an edge.
            Item {
                readonly property color fill: hint.modelData.button === "A" ? Theme.colorPositive
                                            : hint.modelData.button === "Y" ? Theme.colorWarning
                                            : "transparent"
                width: Math.max(height, cap.implicitWidth + 2 * Theme.spaceS)
                height: cap.implicitHeight + Theme.spaceXs
                anchors.verticalCenter: what.verticalCenter
                Rectangle {
                    anchors.fill: parent
                    radius: Theme.radiusCard
                    color: parent.fill
                    border.width: parent.fill === Qt.color("transparent") ? Theme.lineHair : 0
                    border.color: Theme.colorTextMuted
                }
                Txt {
                    id: cap
                    anchors.centerIn: parent
                    role: "label"
                    text: hint.modelData.button
                    color: parent.fill === Qt.color("transparent") ? Theme.colorText : Theme.colorBg
                }
            }
            Txt { id: what; role: "label"; muted: true; text: hint.modelData.what }
        }
    }
}
