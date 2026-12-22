pragma ComponentBehavior: Bound
import QtQuick

// The wave behind the menu (the PSP's, made quiet): a ribbon and three lines
// of light in the wave tokens' hues, drifting sideways once in motionWave.
// Two copies side by side, each one screen wide, so it never shows a seam;
// still when Theme.animate is 0 (the tests).
Item {
    id: wave

    objectName: "wave"
    clip: true

    Row {
        id: strip
        Repeater {
            model: 2
            Image {
                width: wave.width
                height: wave.height
                sourceSize: Qt.size(Math.max(1, wave.width), Math.max(1, wave.height))
                source: "image://icons/wave/" + Theme.colorWaveA.toString().substring(1) + "/"
                        + Theme.colorWaveB.toString().substring(1)
                smooth: true
            }
        }

        NumberAnimation on x {
            from: 0
            to: -wave.width
            duration: Math.max(1, Theme.motionWave)
            loops: Animation.Infinite
            running: Theme.animate > 0 && wave.visible && wave.width > 0
        }
    }
}
