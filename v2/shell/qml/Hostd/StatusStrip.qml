pragma ComponentBehavior: Bound
import QtQuick
import Hostd.Shell as Core

// The status strip at the top left, inside the safe margin and never wider
// than Place.stripWidth (so never over the clock): the services that are up,
// starting or failed, each a small square in its state's colour (the first
// that is not running also names itself). It holds at most Place.stripMax
// squares, then "+N": the full list is on the Services tab. Nothing here
// moves the cursor.
Column {
    id: strip
    objectName: "statusStrip"

    required property Core.Strip status
    required property Core.Menu menu

    x: Place.stripLeft
    y: Place.stripTop
    width: Place.stripWidth
    spacing: Theme.spaceS
    // The filter has this place while typing; an open panel or question owns the screen.
    visible: status.services.length > 0 && menu.filter === ""
             && menu.panel === "" && menu.question === ""

    readonly property int firstOff: {
        for (let i = 0; i < status.services.length; i++)
            if (status.services[i].state !== "running") return i
        return -1
    }

    Row {
        objectName: "serviceLine"
        visible: strip.status.services.length > 0
        spacing: Theme.spaceS
        height: Place.stripMark

        Repeater {
            model: strip.status.services

            Row {
                id: svc
                required property var modelData
                required property int index
                spacing: Theme.spaceS
                height: Place.stripMark

                Rectangle {
                    objectName: "serviceMark/" + svc.index
                    anchors.verticalCenter: parent.verticalCenter
                    width: Theme.spaceS
                    height: Theme.spaceS
                    color: svc.modelData.tone === "danger" ? Theme.colorDanger
                         : svc.modelData.tone === "warning" ? Theme.colorWarning
                         : Theme.colorPositive
                }
                Txt {
                    objectName: "serviceName/" + svc.index
                    anchors.verticalCenter: parent.verticalCenter
                    visible: svc.index === strip.firstOff
                    role: "label"
                    text: svc.modelData.name + " " + svc.modelData.state
                }
            }
        }
        Txt {
            objectName: "serviceMore"
            anchors.verticalCenter: parent.verticalCenter
            visible: strip.status.servicesMore > 0
            role: "label"
            muted: true
            text: "+" + strip.status.servicesMore
        }
    }
}
