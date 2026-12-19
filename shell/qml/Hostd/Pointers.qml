import QtQuick
import Hostd.Shell as Core

// The mouse's pointer, over everything (named "pointer": the tests' and the layout's).
Pointer {
    required property Core.Pointers source
    now: source.pointer
    first: true
}
