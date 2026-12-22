pragma ComponentBehavior: Bound
import QtQuick
import Hostd.Shell as Core

// The cross: the categories on one row, the current one centred on the
// axis; under it, the current item's section, then its items in one column
// on the same axis, the current item at the top of the list. Passed items
// slide up and fade before the list's top: nothing enters the row band.
//
// Every place comes from Place and the shell's state, by arithmetic: the
// rows are plain positioners (not virtualizing views, which estimate and
// correct positions on their own), and moving is one animated x or y.
Item {
    id: cross

    required property Core.Menu menu
    required property Core.Pointers pointers

    readonly property int step: Theme.layoutCategoryStep

    // The category row.
    Item {
        objectName: "rowBand"
        anchors.left: parent.left
        anchors.right: parent.right
        y: Place.rowTop
        height: Place.rowBottom - Place.rowTop

        Row {
            id: categories
            // The category it is at, animated: a change of category slides
            // the row, a change of the window's size does not.
            property real at: cross.menu.category
            Behavior on at { NumberAnimation { duration: Theme.motionBase; easing.type: Easing.OutCubic } }
            x: Place.axis - cross.step / 2 - at * cross.step

            Repeater {
                model: cross.menu.categories

                Item {
                    id: category
                    required property var modelData
                    required property int index
                    readonly property bool isCurrent: index === cross.menu.category
                    // Where its icon would be on screen once the row has
                    // settled: a category that would cross the safe margin is
                    // not shown at all, never cut by the screen's edge.
                    readonly property real iconX: Place.axis + (index - cross.menu.category) * cross.step
                                                  - Theme.layoutIconCategory / 2
                    readonly property bool fits: iconX >= Theme.layoutSafeMargin
                                                 && iconX + Theme.layoutIconCategory <= cross.width - Theme.layoutSafeMargin

                    objectName: "category/" + index
                    width: cross.step
                    height: Place.rowBottom - Place.rowTop
                    opacity: isCurrent ? 1 : fits ? 0.45 : 0
                    Behavior on opacity { NumberAnimation { duration: Theme.motionBase } }

                    MouseArea {
                        objectName: "categoryHit/" + category.index
                        anchors.fill: parent
                        hoverEnabled: true
                        cursorShape: Qt.BlankCursor
                        onClicked: cross.menu.clickCategory(category.index)
                    }

                    // The current category: its icon on a lit square, with a soft
                    // halo in the wave's hue (one shape for "current", as the rows).
                    Rectangle {
                        anchors.centerIn: categoryIcon
                        width: Place.categoryTile + 2 * Theme.spaceS
                        height: width
                        radius: Theme.radiusCard
                        color: Theme.colorWaveA
                        opacity: category.isCurrent ? 0.25 : 0
                        Behavior on opacity { NumberAnimation { duration: Theme.motionBase } }
                    }
                    Rectangle {
                        objectName: "categoryTile/" + category.index
                        anchors.centerIn: categoryIcon
                        width: Place.categoryTile
                        height: width
                        radius: Theme.radiusCard
                        color: Theme.colorText
                        opacity: category.isCurrent ? 1 : 0
                        Behavior on opacity { NumberAnimation { duration: Theme.motionBase } }
                    }

                    Icon {
                        id: categoryIcon
                        objectName: "categoryIcon/" + category.index
                        anchors.horizontalCenter: parent.horizontalCenter
                        y: (Place.categoryTile - size) / 2
                        name: category.modelData.icon
                        size: Theme.layoutIconCategory
                        tint: category.isCurrent ? Theme.colorBg : Theme.colorText
                    }

                    // Its space is always there; it shows on the current one only.
                    Txt {
                        objectName: "categoryName/" + category.index
                        anchors.horizontalCenter: categoryIcon.horizontalCenter
                        y: Place.categoryTile + Theme.spaceS
                        width: parent.width
                        height: Place.nameHeight
                        horizontalAlignment: Text.AlignHCenter
                        role: "title"
                        text: category.modelData.name
                        opacity: category.isCurrent ? 1 : 0
                        Behavior on opacity { NumberAnimation { duration: Theme.motionBase } }
                    }
                }
            }
        }
    }

    // The current item's section.
    Txt {
        objectName: "section"
        x: Place.text
        y: Place.sectionTop
        width: Place.columnWidth - (Place.text - Place.rowLeft)
        height: Theme.layoutSection
        role: "label"
        caps: true
        muted: true
        text: cross.menu.section
    }

    // A tab of tiles, in place of the list.
    Tiles {
        menu: cross.menu
        pointers: cross.pointers
        visible: cross.menu.view === "tiles"
        height: parent.height - Place.listTop - Place.bottomReserve
    }

    // The list: the current item at its top.
    // Its clip is wider than the block by the current row's fill, which
    // reaches past the block on both sides.
    Item {
        id: clipper
        readonly property int bleed: Theme.spaceL
        visible: cross.menu.view !== "tiles"
        x: Place.rowLeft - bleed
        y: Place.listTop
        width: Place.columnWidth + 2 * bleed
        height: parent.height - Place.listTop - Place.bottomReserve
        clip: true

        Item {
            id: list
            objectName: "listArea"
            x: clipper.bleed
            width: Place.columnWidth
            height: parent.height

            // A new category's items appear in place, fading in; within one
            // category they slide.
            property int shown: cross.menu.category
            property bool sliding: true
            onShownChanged: { sliding = false; enter.restart(); Qt.callLater(() => { list.sliding = true }) }
            NumberAnimation { id: enter; target: rowsColumn; property: "opacity"; from: 0; to: 1; duration: Theme.motionBase }

            Column {
                id: rowsColumn
                x: 0
                width: Place.columnWidth
                y: -(cross.menu.headersBefore * Theme.layoutSection + cross.menu.rowsBefore * Theme.layoutItemHeight)
                Behavior on y {
                    enabled: list.sliding && cross.menu.moving  // rows that arrive do not slide it
                    NumberAnimation { duration: Theme.motionBase; easing.type: Easing.OutCubic }
                }

                Repeater {
                    model: cross.menu.pageModels[cross.menu.category]

                    ListRow {
                        id: item
                        required index
                        required title
                        required subtitle
                        required value
                        required badge
                        required tone
                        required mark
                        required kind
                        required icon
                        required appIcon
                        required app
                        required level
                        required mono

                        // How far above the list's top it is: passed items fade as they go.
                        readonly property real above: -(rowsColumn.y + y)

                        width: rowsColumn.width
                        pointing: cross.pointers.pointer.visible
                        pointedBy: cross.pointers.hovers.filter(h => h.row === item.index).map(h => h.colour)
                        onActivated: cross.menu.clickItem(item.index, "left")
                        onEntered: cross.pointers.hover(item.index)
                        onExited: cross.pointers.hover(-1)
                        current: index === cross.menu.current
                        opacity: (current ? 1 : 0.6) * Math.max(0, Math.min(1, 1 - above / Theme.layoutItemHeight))
                    }
                }
            }
        }
    }
}
