import QtQuick
import Hostd.Shell as Core
import org.kde.layershell 1.0 as LayerShell

// The menu: the whole screen on the compositor's overlay layer, over every
// window (a game in full screen too), with the keyboard while it is up. Not
// a window among the apps: an app opened from it maps and takes the focus
// under it, and has it back when it hides. Shown while the shell says so;
// keys, clicks and the wheel go to the shell, which decides what they do.
Window {
    id: window

    // The app's shell: the menu's state, the pointer, and the rest.
    required property Core.Shell shell

    title: "hostd"
    color: Theme.colorBg
    visible: window.shell.menu.visible
    onActiveChanged: window.shell.menu.setMenuActive(active)

    // org.kde.layershell ships no type information: qmllint cannot check these.
    // qmllint disable unresolved-type unqualified missing-property
    LayerShell.Window.layer: LayerShell.Window.LayerOverlay
    LayerShell.Window.anchors: LayerShell.Window.AnchorTop | LayerShell.Window.AnchorBottom
                             | LayerShell.Window.AnchorLeft | LayerShell.Window.AnchorRight
    LayerShell.Window.exclusionZone: -1
    LayerShell.Window.keyboardInteractivity: LayerShell.Window.KeyboardInteractivityExclusive
    LayerShell.Window.scope: "hostd-menu"
    // qmllint enable unresolved-type unqualified missing-property
    onClosing: (close) => { close.accepted = false; window.shell.menu.hideMenu() }

    Backdrop {
        look: window.shell.backdrop
        anchors.fill: parent
    }

    // The current item's banner (a game's), at the right, fading into the background.
    Banner {
        anchors.right: parent.right
        width: Theme.layoutBannerWidth
        height: parent.height
        source: window.shell.menu.focus.banner !== undefined ? window.shell.menu.focus.banner : ""
    }

    // A service page's picture (the remote's QR code), level with its lines:
    // whole and at full strength, so a camera reads it.
    Image {
        objectName: "picture"
        anchors.right: parent.right
        anchors.rightMargin: Theme.layoutSafeMargin
        y: Place.listTop
        z: 1 // over the wave
        width: Theme.layoutPicture
        height: Theme.layoutPicture
        sourceSize: Qt.size(width, height)
        fillMode: Image.PreserveAspectFit
        source: window.shell.menu.focus.picture !== undefined ? window.shell.menu.focus.picture : ""
        visible: source.toString() !== "" && window.shell.menu.panel === "" && window.shell.menu.question === ""
    }

    Wave {
        x: 0
        y: Theme.layoutWaveTop
        width: parent.width
        height: Theme.layoutWaveHeight
    }

    Item {
        id: scene
        anchors.fill: parent
        focus: true

        Keys.onPressed: (event) => {
            event.accepted = window.shell.menu.keyCode(event.key, event.text, (event.modifiers & Qt.ShiftModifier) !== 0)
        }

        Cross {
            menu: window.shell.menu
            pointers: window.shell.pointers
            anchors.fill: parent
        }

        StatusStrip {
            status: window.shell.strip
            menu: window.shell.menu
        }

        // Typing on Apps filters it.
        Row {
            objectName: "filter"
            x: Theme.layoutSafeMargin
            y: Theme.layoutSafeMargin
            spacing: Theme.spaceM
            visible: window.shell.menu.filter !== ""

            Txt { role: "label"; caps: true; muted: true; text: "Filter"; anchors.baseline: typed.baseline }
            Txt { id: typed; role: "title"; text: window.shell.menu.filter }
            Rectangle {
                width: Theme.lineFocus
                height: typed.height
                color: Theme.colorAccent
                SequentialAnimation on opacity {
                    loops: Animation.Infinite
                    NumberAnimation { to: 0; duration: Theme.motionBlink }
                    NumberAnimation { to: 1; duration: Theme.motionBlink }
                }
            }
        }

        Clock {
            ticker: window.shell.clock
            status: window.shell.strip
            menu: window.shell.menu
            anchors.right: parent.right
            anchors.top: parent.top
            anchors.margins: Theme.layoutSafeMargin
        }

        Txt {
            objectName: "message"
            anchors.left: parent.left
            anchors.bottom: parent.bottom
            anchors.margins: Theme.layoutSafeMargin
            width: hints.x - x - Theme.spaceXl  // up to the hints, cut there
            role: "label"
            text: window.shell.menu.message
            color: window.shell.menu.messageError ? Theme.colorDanger : Theme.colorTextMuted
        }

        // Over the menu: a dimmed screen under the panel and the question.
        Rectangle {
            anchors.fill: parent
            color: Theme.colorBg
            opacity: window.shell.menu.panel !== "" || window.shell.menu.question !== "" ? 0.6 : 0
            visible: opacity > 0
            Behavior on opacity { NumberAnimation { duration: Theme.motionBase } }

            MouseArea {  // a click outside the panel or the question closes it
                anchors.fill: parent
                enabled: parent.visible
                cursorShape: Qt.BlankCursor
                onClicked: window.shell.menu.dismiss()
            }
        }

        Panel { menu: window.shell.menu; pointers: window.shell.pointers }

        Dialog { menu: window.shell.menu }

        Hints {
            id: hints
            menu: window.shell.menu
            anchors.right: parent.right
            anchors.bottom: parent.bottom
            anchors.margins: Theme.layoutSafeMargin
        }

        Pointers { source: window.shell.pointers; z: 1000 }

        // The mouse, over everything but taking nothing: where it is, the wheel,
        // and the buttons that are on no row (the rows have their own).
        HoverHandler {
            objectName: "pointerTracker"
            cursorShape: Qt.BlankCursor
            // Only a mouse that is over the window: with none, Qt still reports (0, 0).
            onPointChanged: if (hovered) window.shell.pointers.mouseAt(point.position.x, point.position.y, window.width, window.height)
        }
        WheelHandler {
            onWheel: (event) => window.shell.menu.wheel(event.angleDelta.x, event.angleDelta.y)
        }
        TapHandler {
            acceptedButtons: Qt.RightButton | Qt.MiddleButton | Qt.BackButton | Qt.ForwardButton
            onTapped: (point, button) => window.shell.menu.mouseButton(
                button === Qt.RightButton ? "right" : button === Qt.MiddleButton ? "middle"
                : button === Qt.BackButton ? "back" : "forward")
        }
        TapHandler {
            acceptedButtons: Qt.LeftButton
            onPressedChanged: window.shell.pointers.mouseDown(pressed)
        }
    }
}
