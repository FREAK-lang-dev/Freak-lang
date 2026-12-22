# Calling C libraries from FREAK

FREAK can call functions in prebuilt C shared libraries (`.so` on Linux,
`.dylib` on macOS, `.dll` on Windows) directly. Neither side has to go
through LLVM IR. This works on both backends (`--llvm`, the default, and
`--c`) from FREAK 0.16.0. The contract lives in the bible, §16.2 and §16.7.

## Link at build time: `link=`

```fk
use std::ffi

extern [C, link="greet"] {
    task greet_add(a: c_int, b: c_int) -> c_int
    task greet_hello() -> *const c_char

    @link_name("greet_add")
    task plus(a: c_int, b: c_int) -> c_int
}

task main() -> void {
    say word_from_int(greet_add(40, 2))          -- 42
    say ffi::from_cstring(greet_hello())
}
```

```
freak build app.fk                 # links -lgreet, searches app.fk's folder
freak run app.fk --lib-dir=vendor  # also search ./vendor
freak build app.fk --link=sqlite3  # link a library the source doesn't name
```

- `link="greet"` becomes `-lgreet`. A value with a path separator or a
  library suffix (`link="./vendor/libgreet.so"`) is used as a file, relative
  to the source file.
- The source file's folder is always searched. `--lib-dir=DIR` adds more
  folders, and `--link=NAME` adds libraries. Both flags can be repeated.
- On Linux and macOS the binary gets an rpath for its own folder and for
  every `--lib-dir`, so a library sitting next to the executable is found at
  run time. A macOS dylib should use an `@rpath/...` install name
  (`clang -dynamiclib -install_name @rpath/libgreet.dylib`).
- On Windows the linker needs the DLL's import library (`greet.lib` or
  `libgreet.dll.a`), and at run time the DLL must sit next to the `.exe` or
  on `PATH`. If you only have the DLL, use `load=` instead.

## Load at run time: `load=`

```fk
extern [C, load="greet"] {
    task greet_add(a: c_int, b: c_int) -> c_int
}
```

The program doesn't link against the library at all. Each task is resolved
the first time it is called (`dlopen` / `LoadLibrary`). The loader looks next
to the executable first, then on the platform's normal search path. A bare
name becomes `libgreet.so`, `libgreet.dylib` or `greet.dll`, and a value
with a path or suffix is used as written. If the library or a symbol is
missing, the program stops with a message that names it:

```
FFI: could not load library 'greet': libgreet.so: cannot open shared object file
```

An extern block takes one `link=` or one `load=`, not both.

## Types at the boundary

Use the `std::ffi` C aliases in extern signatures. They're declared at their
real C width, and inside FREAK they behave as ordinary values:

| In the extern signature | C type | In FREAK |
|---|---|---|
| `c_int`, `c_uint`, `c_short`, `c_ushort`, `c_char`, `c_uchar` | `int`, `unsigned`, `short`, ... | `int` |
| `c_long`, `c_ulong` | `long` (32-bit on Windows) | `int` |
| `usize`, `c_size`, `isize`, `c_isize` | `size_t`, `ptrdiff_t` | `int` |
| `c_double`, `c_float` | `double`, `float` | `num` |
| `c_bool` | `_Bool` | `bool` |
| `*T`, `*const T`, `*mut T` | any pointer | `int` (an address) |
| `-> void` / `-> c_void` / no arrow | `void` | — |

FREAK's own `int`, `num`, `bool` and `word` aren't allowed in extern
signatures, because they make no promise about C's layout. A `word` isn't a
`char*`, so convert it explicitly:

```fk
pilot text = ffi::cstring("freak")   -- malloc'd, NUL-terminated copy
greet_shout(text)                    -- C writes into it
say ffi::from_cstring(text)          -- copy back into a word
ffi::free(text)
```

## Callbacks: C calls FREAK

Mark a task with `@extern_callback("C")` (or `"system"` for Win32) and its
bare name becomes a C function pointer (0.16.2 and later):

```fk
use std::ffi

extern [C] {
    task qsort(base: *mut c_void, count: usize, size: usize,
        compare: extern [C] task(*const c_void, *const c_void) -> c_int) -> void
}

@extern_callback("C")
task compare_ints(left: *const c_void, right: *const c_void) -> c_int {
    give back ffi::read_i32(left) - ffi::read_i32(right)
}

task main() -> void {
    pilot numbers = ffi::alloc(4 * 3)
    ffi::write_i32(numbers, 9)
    ffi::write_i32(numbers + 4, 2)
    ffi::write_i32(numbers + 8, 5)
    qsort(numbers, 3, 4, compare_ints)
    say word_from_int(ffi::read_i32(numbers))    -- 2
    ffi::free(numbers)
}
```

- The signature uses the same `std::ffi` types as an extern block, and
  `-> void` has to be written out. Inside the task the values are ordinary
  `int`, `num` and `bool`. The task can still be called from FREAK by name.
- `extern [C] task(c_int) -> c_int` is a type. A binding, a parameter, a
  result or a shape field can hold such a value, and calling the binding
  calls the C function: `pilot f = greet_handler()` then `f(3)`. Parameter
  names inside the type are optional.
- Only values with exactly the same ABI and types fit a slot. A plain task,
  or `"system"` where `[C]` is expected, is refused by name.
- Values from inside a shape are called through a binding:
  `pilot run = handler.run` then `run(1)`.

C structs that hold function pointers (`WNDCLASSEXW`, vtables) are written as
memory, so two helpers convert between a value and its address:

| Helper | What it does |
|---|---|
| `ffi::address(f) -> int` | The address of an extern task value, for `ffi::write_i64` or a pointer parameter |
| `ffi::extern_task(p)` | An address (`ffi::symbol`, a struct field) as an extern task value; the binding declares the type |

```fk
ffi::write_i64(window_class + 8, ffi::address(on_message))
pilot create: extern [C] task(c_int) -> c_int = ffi::extern_task(ffi::symbol(lib, "create"))
```

`ffi::extern_task` trusts the address and the type you declare. Check for 0
before you convert.

Limits to know about:

- C must call back on the thread that runs FREAK. The V3.5 runtime is not
  thread-safe, so a callback from a C worker thread (some audio APIs) is not
  supported.
- FREAK does not unwind through C. A callback that fails (division by zero, a
  list index out of range) prints its error and ends the program.
- Callbacks have no captures. State goes in a module binding, or through the
  `void *user` pointer most C APIs hand back.
- `"stdcall"`, `"fastcall"` and friends are V4. On 64-bit Windows `"system"`
  is the C convention; on 32-bit x86 Windows it is stdcall and is refused.

## std::ffi helpers

| Helper | What it does |
|---|---|
| `ffi::cstring(w) -> int` | Copy a word into new C memory (free it with `ffi::free`) |
| `ffi::from_cstring(p) -> word` | Copy a NUL-terminated C string (null reads as `""`) |
| `ffi::alloc(size) -> int` / `ffi::free(p)` | Zeroed C memory |
| `ffi::read_i8/u8/i16/u16/i32/u32/i64/f32/f64(p)` | Read a value at an address |
| `ffi::write_i8/.../f64(p, value)` | Write a value at an address |
| `ffi::open(name) -> int` | Load a library (0 on failure) |
| `ffi::symbol(lib, name) -> int` | Address of a symbol (0 if missing) |
| `ffi::close(lib)` / `ffi::last_error() -> word` | Unload, and explain the last failure |

Pointers are plain integers, so pointer arithmetic is addition:
`ffi::read_i32(array + 4 * i)`.

## Platform-specific blocks

```fk
extern [system, link="user32", if target_os = "windows"] {
    task MessageBeep(kind: c_uint) -> c_int   -- Win32 BOOL is an int: nonzero means success
}
extern [C, link="m", if target_os = "linux"] {
    @link_name("cbrt")
    task cube_root(x: c_double) -> c_double
}
```

A block whose condition doesn't match the build target (including
`--target=` cross builds) is skipped. `target_arch = "x86_64"` /
`"aarch64"` works the same way.

## In a Hangar project

A project's own entry and modules may declare extern blocks, so an app built
inside a project (`freak build src/main.fk` next to `hangar.toml`) can call C.

A package used as a dependency may declare extern blocks too, once its
`hangar.toml` names every native library they bind in a `[native]` table,
with the same mode as the blocks:

```toml
[native]
sqlite3 = "link"   # extern [C, link="sqlite3"] { ... }
greet = "load"     # extern [C, load="greet"] { ... }
```

The build refuses a package extern block whose library is missing from
`[native]` or declared with the other mode, so a package's manifest always
shows which native libraries it uses. A library project's own `freak test`
follows the same rule, so you see the error before you publish.
`extern [C]` blocks with neither `link=` nor `load=` bind the C library every
program already links and need no entry.

Rules for packages:

- Libraries are named, never vendored: `link="native/libfoo.a"` and other
  paths or file names are refused. The library comes from the system (or
  from `--lib-dir=` / the app's source folder, like any `link=` library).
- Only typed `extern [C, ...]` blocks; the bootstrap `extern task` form is
  refused.
- Extern members stay private to the package: export a FREAK task that
  wraps the call. Each package's members get their own names, so two
  packages (and the app) can bind the same C symbol without clashing.

## Not yet (V4)

Variadic functions (`printf`), `@layout(C)` shapes passed by value, calling conventions other than the platform C one,
`trust me` gating of pointer helpers, and checked narrowing of out-of-range
integers arrive with the V4 compiler. Vendored library files inside Hangar
packages are not supported yet.
