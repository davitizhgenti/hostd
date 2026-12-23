import QtQuick
import Hostd.Shell as Core

// The time, the date, the connection, and the category's summary,
// right-aligned at the top right. The time comes from the shell, so tests can set it.
Column {
    id: clock

    required property Core.Clock ticker
    required property Core.Menu menu
    required property Core.Strip status
    objectName: "clock"
    spacing: Theme.spaceXs

    Txt {
        anchors.right: parent.right
        role: "title"
        text: clock.ticker.time
    }

    Txt {
        anchors.right: parent.right
        role: "label"
        muted: true
        text: clock.ticker.date
    }

    // Cable or Wi-Fi, quiet while the internet answers; in the danger colour when it does not.
    Row {
        objectName: "connection"
        readonly property bool off: clock.status.connection.off === true
        anchors.right: parent.right
        spacing: Theme.spaceS
        visible: (clock.status.connection.text ?? "") !== ""

        Icon {
            anchors.verticalCenter: parent.verticalCenter
            size: connectionText.height
            name: clock.status.connection.icon ?? ""
            tint: parent.off ? Theme.colorDanger : Theme.colorTextMuted
        }
        Txt {
            id: connectionText
            objectName: "connectionText"
            role: "label"
            muted: !parent.off
            text: clock.status.connection.text ?? ""
        }
    }

    Txt {
        anchors.right: parent.right
        role: "label"
        muted: true
        text: clock.menu.summary
        visible: text !== ""
    }
}
