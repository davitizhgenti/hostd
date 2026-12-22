pragma ComponentBehavior: Bound
import QtQuick

// The current item's banner (a game's) at the right of the screen, fading
// in from nothing towards the list: drawn as thin strips, each a little more
// opaque than the one before, so it melts into whatever background is set
// (no mask, so no extra module). Never brighter than `strongest`, so the
// clock and the hints over it stay readable.
Item {
    id: banner

    property string source: ""
    readonly property int strips: 48
    readonly property real strongest: 0.6
    readonly property bool ready: picture.status === Image.Ready

    objectName: "banner"
    visible: source !== ""
    opacity: ready ? 1 : 0
    Behavior on opacity { NumberAnimation { duration: Theme.motionBase } }

    Image {  // loads once; the strips draw its texture
        id: picture
        visible: false
        source: banner.source
        asynchronous: true
    }

    Repeater {
        model: banner.strips
        Item {
            required property int index
            readonly property real share: (index + 1) / banner.strips
            // Edge to edge on whole pixels: an overlap would show as a line.
            x: Math.round(banner.width * index / banner.strips)
            width: Math.round(banner.width * (index + 1) / banner.strips) - x
            height: banner.height
            clip: true
            opacity: banner.strongest * Math.min(1, share * 1.6) // full strength from 60 % of the way
            Image {
                x: -parent.x
                width: banner.width
                height: banner.height
                source: banner.ready ? banner.source : ""
                fillMode: Image.PreserveAspectCrop
                asynchronous: true
            }
        }
    }
}
