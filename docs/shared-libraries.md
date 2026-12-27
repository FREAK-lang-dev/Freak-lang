# Shared libraries: FREAK in Unity, C# and C

V4 can build a DLL on Windows and a `.so` on Linux:

```bash
freak build plugin.fk --shared
```

That writes `plugin.dll` on Windows and `libplugin.so` on Linux, next to the
source. `-o` picks another place, and `--opt=N`, `--lto` and `-g` work as they
do for programs. macOS `.dylib` files can't be built yet.

## What the library exports

Mark a task with `@extern_callback("C")` and `launch` it. It is then callable
from outside under its own name:

```fk
use std::ffi::{c_int}

@extern_callback("C")
launch task add(a: c_int, b: c_int) -> c_int { give back a + b }
```

Only the file you build exports tasks. Tasks in imported files stay inside
the library, so write a small launched task in the main file for each thing you
want to call. A task whose name the C library already uses (`open`, `close`,
`read`) is refused: give it a prefix.

A library doesn't need `task main`. If there is one, `freak run` still runs it,
which is handy for trying the tasks out.

## Types

| FREAK | C# | C |
|---|---|---|
| `c_int` | `int` | `int` |
| `c_uint` | `uint` | `unsigned int` |
| `c_isize` | `nint` (64 bits) | `intptr_t` |
| `c_float` | `float` | `float` |
| `c_double` | `double` | `double` |
| `c_uchar` | `byte` | `unsigned char` |
| `c_bool` | `bool` with `[MarshalAs(UnmanagedType.I1)]` | `bool` |
| `*mut c_float` | `float[]` | `float *` |
| `*const tiny` | `byte[]` | `const unsigned char *` |
| `extern [C] task(left: c_int) -> void` | a delegate | `void (*)(int)` |

Plain `int` and `num` are refused in an exported task, so spell the C type.
`word`, `List` and shapes can't cross by value. Send text as UTF-8 bytes with
their length, and a `Vector3` as three floats or a `float[]`.

A whole number that doesn't fit its C type isn't cut short: the check fails
and ends the process. Floats round and overflow to infinity, as in C.

## Unity

1. Build the library and put it in `Assets/Plugins/x86_64/`. Select it in Unity
   and check that the right platform is ticked.
2. Declare the tasks in a script. Leave out the `lib` prefix and the ending:

```csharp
using System.Runtime.InteropServices;
using UnityEngine;

public class FreakPlugin : MonoBehaviour
{
    [DllImport("plugin", CallingConvention = CallingConvention.Cdecl)]
    static extern int add(int a, int b);

    void Start() { Debug.Log(add(40, 2)); }
}
```

[`examples/shared_library`](../src/compiler/v4/examples/shared_library) has a
whole plugin and the C# that calls it: numbers, arrays, text both ways, and
FREAK calling a C# method.

Things to know:

- **A panic closes the editor or the game.** V4 has no way to catch one yet, so
  an index out of range in your plugin ends the whole process. Check what C#
  gives you before you use it.
- Unity keeps a plugin loaded until the editor closes. Close Unity before you
  rebuild the library, or give each build a new name.
- `say` writes to the process's standard output, which Unity's Console doesn't
  show. Pass a C# method in and call it instead, as `count_down` does in the
  example.
- Call the library from one thread at a time, such as Unity's main thread.
- Pointers from C# are only good during the call. Don't keep them.
