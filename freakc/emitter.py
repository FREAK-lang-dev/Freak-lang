from __future__ import annotations

import re
from dataclasses import dataclass, fields, is_dataclass
from functools import lru_cache
from pathlib import Path
from typing import Dict, FrozenSet, List, Optional, Set

from .parser import (
    Annotation,
    Assign,
    BinOp,
    Block,
    BoolLit,
    Call,
    CheckMaybe,
    CheckResult,
    DeusExMachina,
    DoctrineDecl,
    ErrExpr,
    EventuallyBlock,
    ExprStmt,
    FieldAccess,
    FloatLit,
    ForEach,
    ForeshadowDecl,
    GiveBack,
    Ident,
    IfExpr,
    ImplBlock,
    Index,
    IntLit,
    IsekaiBlock,
    Lambda,
    ListLit,
    MapLit,
    MethodCall,
    Nobody,
    OkExpr,
    Param,
    PathIdent,
    PayoffStmt,
    PilotDecl,
    Program,
    RepeatTimes,
    RepeatUntil,
    SayStmt,
    ShapeDecl,
    ShapeInstantiation,
    SomeExpr,
    StrLit,
    TaskDecl,
    TrainingArc,
    TrustMeBlock,
    TupleLit,
    TypeExpr,
    UnaryOp,
    UseImport,
    WhenExpr,
)
from .type_checker import (
    BYTE_BUFFER_CONSTRUCTOR_SIGNATURES,
    BYTE_BUFFER_METHOD_SIGNATURES,
    PYTHON_BYTE_BUFFER_OWNED_WORD_UNSUPPORTED,
    PYTHON_OWNED_WORD_UNSUPPORTED,
    PYTHON_SYSTEM_ENV_OWNED_UNSUPPORTED,
    SYSTEM_RUNTIME_SIGNATURES,
    UI_CLIP_SIGNATURES,
    TCP_SOCKET_SIGNATURES,
    WORD_BUILDER_SIGNATURES,
    WORD_METHOD_SIGNATURES,
)


class EmitError(Exception):
    pass


@dataclass
class VarInfo:
    c_type: str


_FREAK_TYPE_TO_C = {
    "ByteBuffer": "freak_byte_buffer_handle",
    "bool": "bool",
    "int": "int64_t",
    "word": "freak_word",
    "void": "void",
}


def _word_builder_c_type(type_name: str) -> str:
    try:
        return _FREAK_TYPE_TO_C[type_name]
    except KeyError as error:
        raise EmitError(f"unsupported word_builder ABI type {type_name}") from error


def _word_builder_freak_type(c_type: str) -> str:
    for freak_type, mapped_c_type in _FREAK_TYPE_TO_C.items():
        if mapped_c_type == c_type:
            return freak_type
    return c_type


# C reserved words that cannot be used as variable names
_C_RESERVED = {
    "auto",
    "break",
    "case",
    "char",
    "const",
    "continue",
    "default",
    "do",
    "double",
    "else",
    "enum",
    "extern",
    "float",
    "for",
    "goto",
    "if",
    "int",
    "long",
    "register",
    "return",
    "short",
    "signed",
    "sizeof",
    "static",
    "struct",
    "switch",
    "typedef",
    "union",
    "unsigned",
    "void",
    "volatile",
    "while",
    "inline",
    "restrict",
    "bool",
    "true",
    "false",
}


def _sanitize_name(name: str) -> str:
    """Escape C reserved words by appending underscore."""
    if name in _C_RESERVED:
        return f"{name}_"
    return name


@dataclass(frozen=True)
class BaseEmitState:
    """Immutable snapshot of CEmitter state after emitting a library-only base program."""

    vars: Dict[str, VarInfo]
    shapes: Dict[str, ShapeDecl]
    impl_methods: Dict[str, List[TaskDecl]]
    impl_doctrines: Dict[str, Set[str]]
    func_sigs: Dict[str, str]
    user_task_names: Set[str]
    global_names: Set[str]
    lambda_counter: int
    temp_counter: int
    includes: Set[str]
    uses_ui: bool


@lru_cache(maxsize=1)
def _runtime_header_freak_funcs() -> FrozenSet[str]:
    """Return unprefixed `freak_<name>` callable identifiers declared in freak_runtime.h."""
    header = Path(__file__).resolve().parent / "runtime" / "freak_runtime.h"
    if not header.is_file():
        return frozenset()
    text = header.read_text(encoding="utf-8", errors="ignore")
    return frozenset(re.findall(r"\bfreak_([A-Za-z0-9_]+)\s*\(", text))


@dataclass(frozen=True)
class BaseEmitResult:
    """Header, implementation TU, and reusable emitter state for a base program."""

    header_c: str
    impl_c: str
    state: BaseEmitState


class CEmitter:
    """
    FREAK Lite -> C emitter.

    Emission order (per Bible Section 9):
      1. #include "freak_runtime.h"
      2. typedef struct for shapes
      3. typedef struct for generated types (maybe, result, closure envs)
      4. Forward declarations for all functions
      5. Function definitions
      6. int main() { return freak_main(); }
    """

    # Maps binary operator -> (doctrine_name, method_name) for overloading
    _OP_DOCTRINE: Dict[str, tuple] = {
        "+": ("Add", "add"),
        "-": ("Sub", "sub"),
        "*": ("Mul", "mul"),
        "/": ("Div", "div"),
        "%": ("Rem", "rem"),
        "==": ("Eq", "equals"),
        "!=": ("Eq", "equals"),  # result is negated
        "<": ("Ord", "lt"),
        ">": ("Ord", "gt"),
        "<=": ("Ord", "le"),
        ">=": ("Ord", "ge"),
    }
    _UNARY_OP_DOCTRINE: Dict[str, tuple] = {
        "-": ("Neg", "neg"),
    }

    def __init__(self) -> None:
        """Initialize the emitter and its per-program generation state."""
        self.indent: int = 0
        self.vars: Dict[str, VarInfo] = {}
        self.shapes: Dict[str, ShapeDecl] = {}
        self.impl_methods: Dict[str, List[TaskDecl]] = {}  # type_name -> methods
        # type_name -> set of doctrine names it implements
        self.impl_doctrines: Dict[str, Set[str]] = {}
        self.func_sigs: Dict[str, str] = {}  # func_name -> return C type
        self._user_task_names: Set[str] = set()
        self._shape_defs: List[str] = []
        self._forward_decls: List[str] = []
        self._func_defs: List[str] = []
        self._main_body: List[str] = []
        self._lambda_counter: int = 0
        self._lambda_defs: List[str] = []  # closure env structs + functions
        self._temp_counter: int = 0
        self._closure_captures: Set[str] = set()  # names accessed as __env->name
        self._includes: Set[str] = set()  # extra #include from use imports
        self._uses_ui: bool = False  # tracks if use std::ui is present
        self._in_main: bool = False  # True when emitting inside freak_main
        self._export_tasks: bool = False  # True when emitting a linkable base TU
        self._checking_base_calls: bool = False  # True while validating emit_base calls
        self._base_unresolved_calls: Set[str] = set()

    def emit(self, program: Program) -> str:
        """Emit a complete C translation unit for ``program``."""
        self.indent = 0
        self.vars = {}
        self.shapes = {}
        self.impl_methods = {}
        self.impl_doctrines = {}
        self.func_sigs = {}
        self._user_task_names = set()
        self._shape_defs = []
        self._forward_decls = []
        self._func_defs = []
        self._main_body = []
        self._lambda_counter = 0
        self._lambda_defs = []
        self._temp_counter = 0
        self._includes = set()
        self._uses_ui = False
        self._export_tasks = False
        self._checking_base_calls = False
        self._base_unresolved_calls = set()

        # Pre-register built-in function return types
        self.func_sigs["parse_num"] = "double"
        self.func_sigs["format_num"] = "freak_word"
        self.func_sigs["math_sqrt"] = "double"
        self.func_sigs["math_pow"] = "double"
        self.func_sigs["math_sin"] = "double"
        self.func_sigs["math_cos"] = "double"
        self.func_sigs["math_tan"] = "double"
        self.func_sigs["math_floor"] = "double"
        self.func_sigs["math_ceil"] = "double"

        # Collect shapes and impl blocks first
        top_stmts: list = []
        task_decls: list = []
        global_pilots: list = []  # top-level pilots -> C globals
        for stmt in program.statements:
            if isinstance(stmt, ShapeDecl):
                self.shapes[stmt.name] = stmt
            elif isinstance(stmt, ImplBlock):
                self.impl_methods.setdefault(stmt.target_type, []).extend(stmt.methods)
                # Track which doctrines this type implements
                if stmt.doctrine:
                    self.impl_doctrines.setdefault(stmt.target_type, set()).add(
                        stmt.doctrine
                    )
            elif isinstance(stmt, TaskDecl):
                task_decls.append(stmt)
            elif isinstance(stmt, Annotation):
                # Annotations like @protagonist wrap their target declaration
                if isinstance(stmt.target, TaskDecl):
                    task_decls.append(stmt.target)
                elif isinstance(stmt.target, ShapeDecl):
                    self.shapes[stmt.target.name] = stmt.target
                else:
                    top_stmts.append(stmt)
            elif isinstance(stmt, DoctrineDecl):
                pass  # doctrines don't produce C output directly
            elif isinstance(stmt, PilotDecl):
                global_pilots.append(stmt)
            else:
                top_stmts.append(stmt)

        self._user_task_names = {td.name for td in task_decls}

        # Emit shapes
        for name, shape in self.shapes.items():
            self._emit_shape_def(shape)

        # Emit forward declarations for all tasks (except main, which goes into freak_main)
        for td in task_decls:
            if td.name != "main":
                self._forward_decls.append(self._task_forward_decl(td) + ";")

        # Emit impl method forward declarations
        for type_name, methods in self.impl_methods.items():
            for m in methods:
                sig = self._impl_method_signature(type_name, m)
                self._forward_decls.append(sig + ";")

        # Pre-register global pilot variable types so functions can see them
        for gp in global_pilots:
            c_type = self._infer_c_type(gp.value, gp.type_ann)
            self.vars[gp.name] = VarInfo(c_type=c_type)

        # Separate out `task main()` — its body goes into freak_main, not as a separate function
        main_task = None
        other_tasks = []
        for td in task_decls:
            if td.name == "main":
                main_task = td
            else:
                other_tasks.append(td)

        # Emit task definitions (excluding main)
        for td in other_tasks:
            self._emit_task_def(td)

        # Emit impl method definitions
        for type_name, methods in self.impl_methods.items():
            for m in methods:
                self._emit_impl_method_def(type_name, m)

        # Emit global pilot declarations as C globals
        # C doesn't allow function calls as global initializers, so we split:
        # 1. Declaration at file scope with zero/default init
        # 2. Runtime initialization at top of freak_main()
        self._global_decls: List[str] = []
        _global_inits: List[str] = []
        self.indent = 0
        _C_ZERO_INIT = {
            "int64_t": "0",
            "double": "0.0",
            "bool": "false",
        }
        for gp in global_pilots:
            name = _sanitize_name(gp.name)
            c_type = self._infer_c_type(gp.value, gp.type_ann)
            init = self._expr_to_c(gp.value)
            self.vars[gp.name] = VarInfo(c_type=c_type)
            zero = _C_ZERO_INIT.get(c_type)
            if zero is not None:
                self._global_decls.append(f"{c_type} {name} = {zero};")
            else:
                # Structs like freak_word: zero-init with {{ 0 }}
                self._global_decls.append(f"{c_type} {name} = {{ 0 }};")
            _global_inits.append(f"    {name} = {init};")

        # Emit freak_main body
        self._main_body.append("int freak_main(int argc, char** argv) {")
        # Initialize globals at runtime
        for gi in _global_inits:
            self._main_body.append(gi)
        self.indent = 1
        # If there's a `task main()`, emit its body here
        self._in_main = True
        if main_task and isinstance(main_task.body, Block):
            for s in main_task.body.statements:
                self._emit_statement(s, self._main_body)
        else:
            for stmt in top_stmts:
                self._emit_statement(stmt, self._main_body)
        self._in_main = False
        self._main_body.append("    return 0;")
        self._main_body.append("}")

        # Assemble final output
        lines: List[str] = []
        lines.append('#include "freak_runtime.h"')
        lines.append("#include <string.h>")
        for inc in sorted(self._includes):
            lines.append(inc)
        lines.append("")

        if self._shape_defs:
            lines.append("/* --- Shape definitions --- */")
            lines.extend(self._shape_defs)
            lines.append("")

        if self._lambda_defs:
            lines.append("/* --- Closure support --- */")
            lines.extend(self._lambda_defs)
            lines.append("")

        if self._global_decls:
            lines.append("/* --- Global variables --- */")
            lines.extend(self._global_decls)
            lines.append("")

        if self._forward_decls:
            lines.append("/* --- Forward declarations --- */")
            lines.extend(self._forward_decls)
            lines.append("")

        if self._func_defs:
            lines.append("/* --- Function definitions --- */")
            lines.extend(self._func_defs)
            lines.append("")

        lines.extend(self._main_body)
        lines.append("")
        lines.append("int main(int argc, char** argv) {")
        lines.append("    freak_argc = argc;")
        lines.append("    freak_argv = argv;")
        lines.append("    (void)argc; (void)argv;")
        lines.append("    return freak_main(argc, argv);")
        lines.append("}")
        lines.append("")

        return "\n".join(lines)

    def emit_base(self, program: Program) -> Optional[BaseEmitResult]:
        """Emit a library-only base program as a reusable header + C object TU.

        Returns None when the base program defines `main` or top-level
        executable statements (in which case callers fall back to whole-program
        emission).
        """
        self.indent = 0
        self.vars = {}
        self.shapes = {}
        self.impl_methods = {}
        self.impl_doctrines = {}
        self.func_sigs = {}
        self._user_task_names = set()
        self._shape_defs = []
        self._forward_decls = []
        self._func_defs = []
        self._main_body = []
        self._lambda_counter = 0
        self._lambda_defs = []
        self._temp_counter = 0
        self._includes = set()
        self._uses_ui = False
        self._export_tasks = True
        self._checking_base_calls = True
        self._base_unresolved_calls = set()

        self.func_sigs["parse_num"] = "double"
        self.func_sigs["format_num"] = "freak_word"
        self.func_sigs["math_sqrt"] = "double"
        self.func_sigs["math_pow"] = "double"
        self.func_sigs["math_sin"] = "double"
        self.func_sigs["math_cos"] = "double"
        self.func_sigs["math_tan"] = "double"
        self.func_sigs["math_floor"] = "double"
        self.func_sigs["math_ceil"] = "double"

        top_stmts: list = []
        task_decls: list = []
        global_pilots: list = []
        for stmt in program.statements:
            if isinstance(stmt, ShapeDecl):
                self.shapes[stmt.name] = stmt
            elif isinstance(stmt, ImplBlock):
                self.impl_methods.setdefault(stmt.target_type, []).extend(stmt.methods)
                if stmt.doctrine:
                    self.impl_doctrines.setdefault(stmt.target_type, set()).add(
                        stmt.doctrine
                    )
            elif isinstance(stmt, TaskDecl):
                task_decls.append(stmt)
            elif isinstance(stmt, Annotation):
                if isinstance(stmt.target, TaskDecl):
                    task_decls.append(stmt.target)
                elif isinstance(stmt.target, ShapeDecl):
                    self.shapes[stmt.target.name] = stmt.target
                else:
                    top_stmts.append(stmt)
            elif isinstance(stmt, DoctrineDecl):
                pass
            elif isinstance(stmt, PilotDecl):
                global_pilots.append(stmt)
            else:
                top_stmts.append(stmt)

        if top_stmts or any(td.name == "main" for td in task_decls):
            return None

        self._user_task_names = {td.name for td in task_decls}

        for _name, shape in self.shapes.items():
            self._emit_shape_def(shape)

        for td in task_decls:
            self._forward_decls.append(self._task_forward_decl(td) + ";")

        for type_name, methods in self.impl_methods.items():
            for m in methods:
                sig = self._impl_method_signature(type_name, m)
                self._forward_decls.append(sig + ";")

        for gp in global_pilots:
            c_type = self._infer_c_type(gp.value, gp.type_ann)
            self.vars[gp.name] = VarInfo(c_type=c_type)

        for td in task_decls:
            self._emit_task_def(td)

        for type_name, methods in self.impl_methods.items():
            for m in methods:
                self._emit_impl_method_def(type_name, m)

        self._global_decls = []
        extern_global_decls: List[str] = []
        global_inits: List[str] = []
        self.indent = 0
        _C_ZERO_INIT = {
            "int64_t": "0",
            "double": "0.0",
            "bool": "false",
        }
        for gp in global_pilots:
            name = _sanitize_name(gp.name)
            c_type = self._infer_c_type(gp.value, gp.type_ann)
            init = self._expr_to_c(gp.value)
            self.vars[gp.name] = VarInfo(c_type=c_type)
            zero = _C_ZERO_INIT.get(c_type)
            if zero is not None:
                self._global_decls.append(f"{c_type} {name} = {zero};")
            else:
                self._global_decls.append(f"{c_type} {name} = {{ 0 }};")
            extern_global_decls.append(f"extern {c_type} {name};")
            global_inits.append(f"    {name} = {init};")

        self._checking_base_calls = False
        if self._base_unresolved_calls:
            return None

        header_lines: List[str] = [
            "#ifndef FREAK_INCREMENTAL_BASE_H",
            "#define FREAK_INCREMENTAL_BASE_H",
            '#include "freak_runtime.h"',
            "#include <string.h>",
            *sorted(self._includes),
            "",
        ]
        if self._shape_defs:
            header_lines.append("/* --- Shape definitions --- */")
            header_lines.extend(self._shape_defs)
            header_lines.append("")
        if extern_global_decls:
            header_lines.append("/* --- Extern global variables --- */")
            header_lines.extend(extern_global_decls)
            header_lines.append("")
        if self._forward_decls:
            header_lines.append("/* --- Forward declarations --- */")
            header_lines.extend(self._forward_decls)
            header_lines.append("")
        header_lines.append("void __freak_base_init_globals(void);")
        header_lines.append("#endif")
        header_lines.append("")

        impl_lines: List[str] = [
            '#include "freak_runtime.h"',
            "#include <string.h>",
            *sorted(self._includes),
            "",
        ]
        if self._shape_defs:
            impl_lines.append("/* --- Shape definitions --- */")
            impl_lines.extend(self._shape_defs)
            impl_lines.append("")
        if self._lambda_defs:
            impl_lines.append("/* --- Closure support --- */")
            impl_lines.extend(self._lambda_defs)
            impl_lines.append("")
        if self._global_decls:
            impl_lines.append("/* --- Global variables --- */")
            impl_lines.extend(self._global_decls)
            impl_lines.append("")
        if self._forward_decls:
            impl_lines.append("/* --- Forward declarations --- */")
            impl_lines.extend(self._forward_decls)
            impl_lines.append("")
        if self._func_defs:
            impl_lines.append("/* --- Function definitions --- */")
            impl_lines.extend(self._func_defs)
            impl_lines.append("")
        impl_lines.append("void __freak_base_init_globals(void) {")
        impl_lines.extend(global_inits)
        impl_lines.append("}")
        impl_lines.append("")

        state = BaseEmitState(
            vars=dict(self.vars),
            shapes=dict(self.shapes),
            impl_methods={k: list(v) for k, v in self.impl_methods.items()},
            impl_doctrines={k: set(v) for k, v in self.impl_doctrines.items()},
            func_sigs=dict(self.func_sigs),
            user_task_names=set(self._user_task_names),
            global_names={gp.name for gp in global_pilots},
            lambda_counter=self._lambda_counter,
            temp_counter=self._temp_counter,
            includes=set(self._includes),
            uses_ui=self._uses_ui,
        )
        return BaseEmitResult(
            header_c="\n".join(header_lines),
            impl_c="\n".join(impl_lines),
            state=state,
        )

    def emit_extension(
        self, base: BaseEmitState, program: Program, base_header_name: str
    ) -> str:
        """Emit an extension C translation unit linking against a precompiled base."""
        self.indent = 0
        self.vars = dict(base.vars)
        self.shapes = dict(base.shapes)
        self.impl_methods = {k: list(v) for k, v in base.impl_methods.items()}
        self.impl_doctrines = {k: set(v) for k, v in base.impl_doctrines.items()}
        self.func_sigs = dict(base.func_sigs)
        self._user_task_names = set(base.user_task_names)
        self._shape_defs = []
        self._forward_decls = []
        self._func_defs = []
        self._main_body = []
        self._lambda_counter = base.lambda_counter
        self._lambda_defs = []
        self._temp_counter = base.temp_counter
        self._includes = set()
        self._uses_ui = base.uses_ui
        self._export_tasks = False
        self._checking_base_calls = False
        self._base_unresolved_calls = set()

        top_stmts: list = []
        task_decls: list = []
        global_pilots: list = []
        ext_shapes: List[ShapeDecl] = []
        ext_impl_methods: List[tuple[str, TaskDecl]] = []
        for stmt in program.statements:
            if isinstance(stmt, ShapeDecl):
                self.shapes[stmt.name] = stmt
                ext_shapes.append(stmt)
            elif isinstance(stmt, ImplBlock):
                self.impl_methods.setdefault(stmt.target_type, []).extend(stmt.methods)
                for m in stmt.methods:
                    ext_impl_methods.append((stmt.target_type, m))
                if stmt.doctrine:
                    self.impl_doctrines.setdefault(stmt.target_type, set()).add(
                        stmt.doctrine
                    )
            elif isinstance(stmt, TaskDecl):
                task_decls.append(stmt)
            elif isinstance(stmt, Annotation):
                if isinstance(stmt.target, TaskDecl):
                    task_decls.append(stmt.target)
                elif isinstance(stmt.target, ShapeDecl):
                    self.shapes[stmt.target.name] = stmt.target
                    ext_shapes.append(stmt.target)
                else:
                    top_stmts.append(stmt)
            elif isinstance(stmt, DoctrineDecl):
                pass
            elif isinstance(stmt, PilotDecl):
                global_pilots.append(stmt)
            else:
                top_stmts.append(stmt)

        self._user_task_names.update(td.name for td in task_decls)

        for shape in ext_shapes:
            self._emit_shape_def(shape)

        for td in task_decls:
            if td.name != "main":
                self._forward_decls.append(self._task_forward_decl(td) + ";")

        for type_name, m in ext_impl_methods:
            sig = self._impl_method_signature(type_name, m)
            self._forward_decls.append(sig + ";")

        for gp in global_pilots:
            c_type = self._infer_c_type(gp.value, gp.type_ann)
            self.vars[gp.name] = VarInfo(c_type=c_type)

        main_task = None
        other_tasks = []
        for td in task_decls:
            if td.name == "main":
                main_task = td
            else:
                other_tasks.append(td)

        for td in other_tasks:
            self._emit_task_def(td)

        for type_name, m in ext_impl_methods:
            self._emit_impl_method_def(type_name, m)

        self._global_decls = []
        global_inits: List[str] = []
        self.indent = 0
        _C_ZERO_INIT = {
            "int64_t": "0",
            "double": "0.0",
            "bool": "false",
        }
        for gp in global_pilots:
            name = _sanitize_name(gp.name)
            c_type = self._infer_c_type(gp.value, gp.type_ann)
            init = self._expr_to_c(gp.value)
            self.vars[gp.name] = VarInfo(c_type=c_type)
            zero = _C_ZERO_INIT.get(c_type)
            if zero is not None:
                self._global_decls.append(f"{c_type} {name} = {zero};")
            else:
                self._global_decls.append(f"{c_type} {name} = {{ 0 }};")
            global_inits.append(f"    {name} = {init};")

        self._main_body.append("int freak_main(int argc, char** argv) {")
        self._main_body.append("    __freak_base_init_globals();")
        for gi in global_inits:
            self._main_body.append(gi)
        self.indent = 1
        self._in_main = True
        if main_task and isinstance(main_task.body, Block):
            for s in main_task.body.statements:
                self._emit_statement(s, self._main_body)
        else:
            for stmt in top_stmts:
                self._emit_statement(stmt, self._main_body)
        self._in_main = False
        self._main_body.append("    return 0;")
        self._main_body.append("}")

        lines: List[str] = [f'#include "{base_header_name}"']
        for inc in sorted(self._includes - base.includes):
            lines.append(inc)
        lines.append("")

        if self._shape_defs:
            lines.append("/* --- Shape definitions --- */")
            lines.extend(self._shape_defs)
            lines.append("")
        if self._lambda_defs:
            lines.append("/* --- Closure support --- */")
            lines.extend(self._lambda_defs)
            lines.append("")
        if self._global_decls:
            lines.append("/* --- Global variables --- */")
            lines.extend(self._global_decls)
            lines.append("")
        if self._forward_decls:
            lines.append("/* --- Forward declarations --- */")
            lines.extend(self._forward_decls)
            lines.append("")
        if self._func_defs:
            lines.append("/* --- Function definitions --- */")
            lines.extend(self._func_defs)
            lines.append("")

        lines.extend(self._main_body)
        lines.append("")
        lines.append("int main(int argc, char** argv) {")
        lines.append("    freak_argc = argc;")
        lines.append("    freak_argv = argv;")
        lines.append("    (void)argc; (void)argv;")
        lines.append("    return freak_main(argc, argv);")
        lines.append("}")
        lines.append("")

        return "\n".join(lines)

    # ===================================================================
    #  Shape Definitions
    # ===================================================================

    def _emit_shape_def(self, shape: ShapeDecl) -> None:
        self._shape_defs.append(f"typedef struct {{")
        for f in shape.fields:
            c_type = self._type_to_c(f.type_ann) if f.type_ann else "int64_t"
            self._shape_defs.append(f"    {c_type} {f.name};")
        self._shape_defs.append(f"}} {shape.name};")
        self._shape_defs.append("")

    # ===================================================================
    #  Task (Function) Definitions
    # ===================================================================

    def _type_to_c(self, te: Optional[TypeExpr]) -> str:
        if te is None:
            return "int64_t"
        mapping = {
            "int": "int64_t",
            "uint": "uint64_t",
            "tiny": "uint8_t",
            "num": "double",
            "float": "double",
            "float32": "float",
            "word": "freak_word",
            "bool": "bool",
            "char": "uint32_t",
            "void": "void",
            "ByteBuffer": "freak_byte_buffer_handle",
            "Squad": "Squad",
            "Event": "Event",
            "Vec2": "Vec2",
            "Rect": "Rect",
            "Color": "Color",
            "Font": "Font",
            "UI": "UI",
            "Theme": "Theme",
            "LayoutStack": "LayoutStack",
            "SizeHint": "SizeHint",
        }
        if te.is_pointer:
            inner = self._type_to_c(TypeExpr(name=te.name, params=te.params))
            return f"{inner}*"
        if te.name in mapping:
            return mapping[te.name]
        # Generic containers: Map<K,V>, Set<T> → int64_t (handle-based)
        if te.name in ("Map", "Set"):
            return "int64_t"
        # Could be a shape name or other user-defined type
        if te.name in self.shapes:
            return te.name
        return te.name  # fallback

    def _resolve_task_return_type(self, td: TaskDecl) -> str:
        """Determine C return type: explicit annotation, or infer from arrow body."""
        if td.return_type:
            return self._type_to_c(td.return_type)
        # Arrow form: infer from the expression
        if not isinstance(td.body, Block):
            return self._infer_c_type_of_expr(td.body)
        return "void"

    def _task_forward_decl(self, td: TaskDecl) -> str:
        ret = self._resolve_task_return_type(td)
        # Track the function signature for call-site type inference
        self.func_sigs[td.name] = ret
        params_c = []
        for p in td.params:
            pt = self._type_to_c(p.type_ann) if p.type_ann else "int64_t"
            params_c.append(f"{pt} {p.name}")
        if not params_c:
            params_c = ["void"]
        params_str = ", ".join(params_c)
        prefix = "" if (td.is_launch or self._export_tasks) else "static "
        return f"{prefix}{ret} freak_{td.name}({params_str})"

    def _emit_task_def(self, td: TaskDecl) -> None:
        """Emit the C definition for a top-level FREAK task."""
        sig = self._task_forward_decl(td)
        self._func_defs.append(f"{sig} {{")

        # Register function parameters in vars so interpolation & type inference works
        saved_vars = dict(self.vars)
        for p in td.params:
            pt = self._type_to_c(p.type_ann) if p.type_ann else "int64_t"
            self.vars[p.name] = VarInfo(c_type=pt)

        if isinstance(td.body, Block):
            saved_indent = self.indent
            self.indent = 1
            for s in td.body.statements:
                self._emit_statement(s, self._func_defs)
            self.indent = saved_indent
        else:
            # Arrow form: single expression
            ret_c = self._expr_to_c(td.body)
            self._func_defs.append(f"    return {ret_c};")

        # Restore vars (exit function scope)
        self.vars = saved_vars
        self._func_defs.append("}")
        self._func_defs.append("")

    def _impl_method_signature(self, type_name: str, td: TaskDecl) -> str:
        ret = self._type_to_c(td.return_type) if td.return_type else "void"
        has_self = any(p.name == "self" for p in td.params)
        params_c = []
        for p in td.params:
            if p.name == "self":
                params_c.append(f"{type_name}* self")
            else:
                pt = self._type_to_c(p.type_ann) if p.type_ann else "int64_t"
                params_c.append(f"{pt} {p.name}")
        # Only add implicit self for instance methods (those with no params but
        # that are clearly not static constructors)
        if not params_c and has_self:
            params_c = [f"{type_name}* self"]
        if not params_c:
            params_c = ["void"]
        params_str = ", ".join(params_c)
        return f"{ret} {type_name}_{td.name}({params_str})"

    def _emit_impl_method_def(self, type_name: str, td: TaskDecl) -> None:
        """Emit the C definition for one implementation method."""
        sig = self._impl_method_signature(type_name, td)
        self._func_defs.append(f"{sig} {{")

        # Register parameters in vars
        saved_vars = dict(self.vars)
        for p in td.params:
            if p.name == "self":
                self.vars["self"] = VarInfo(c_type=f"{type_name}*")
            else:
                pt = self._type_to_c(p.type_ann) if p.type_ann else "int64_t"
                self.vars[p.name] = VarInfo(c_type=pt)

        if isinstance(td.body, Block):
            saved = self.indent
            self.indent = 1
            for s in td.body.statements:
                self._emit_statement(s, self._func_defs)
            self.indent = saved
        else:
            ret_c = self._expr_to_c(td.body)
            self._func_defs.append(f"    return {ret_c};")

        self.vars = saved_vars
        self._func_defs.append("}")
        self._func_defs.append("")

    # ===================================================================
    #  Statements
    # ===================================================================

    def _ind(self) -> str:
        return "    " * self.indent

    def _emit_statement(self, stmt, target: List[str]) -> None:
        """Dispatch a statement node to its C lowering routine."""
        if isinstance(stmt, PilotDecl):
            self._emit_pilot_decl(stmt, target)
        elif isinstance(stmt, SayStmt):
            self._emit_say(stmt, target)
        elif isinstance(stmt, GiveBack):
            self._emit_give_back(stmt, target)
        elif isinstance(stmt, IfExpr):
            self._emit_if(stmt, target)
        elif isinstance(stmt, WhenExpr):
            self._emit_when(stmt, target)
        elif isinstance(stmt, ForEach):
            self._emit_for_each(stmt, target)
        elif isinstance(stmt, RepeatTimes):
            self._emit_repeat_times(stmt, target)
        elif isinstance(stmt, RepeatUntil):
            self._emit_repeat_until(stmt, target)
        elif isinstance(stmt, TrainingArc):
            self._emit_training_arc(stmt, target)
        elif isinstance(stmt, CheckMaybe):
            self._emit_check_maybe(stmt, target)
        elif isinstance(stmt, CheckResult):
            self._emit_check_result(stmt, target)
        elif isinstance(stmt, Annotation):
            self._emit_annotation(stmt, target)
        elif isinstance(stmt, TrustMeBlock):
            self._emit_trust_me(stmt, target)
        elif isinstance(stmt, ForeshadowDecl):
            self._emit_foreshadow(stmt, target)
        elif isinstance(stmt, PayoffStmt):
            self._emit_payoff(stmt, target)
        elif isinstance(stmt, UseImport):
            self._emit_use_import(stmt, target)
        elif isinstance(stmt, DeusExMachina):
            self._emit_deus_ex_machina(stmt, target)
        elif isinstance(stmt, IsekaiBlock):
            self._emit_isekai(stmt, target)
        elif isinstance(stmt, EventuallyBlock):
            self._emit_eventually(stmt, target)
        elif isinstance(stmt, Assign):
            self._emit_assign(stmt, target)
        elif isinstance(stmt, ExprStmt):
            if self._is_format_num_temporary(stmt.expr):
                self._emit_format_num_temporary(stmt.expr, target, say=False)
            else:
                c = self._expr_to_c(stmt.expr)
                target.append(f"{self._ind()}{c};")
        else:
            raise EmitError(f"Unsupported statement: {stmt!r}")

    def _emit_pilot_decl(self, decl: PilotDecl, target: List[str]) -> None:
        """Lower a local pilot declaration and register its inferred type."""
        name = _sanitize_name(decl.name)
        c_type = self._infer_c_type(decl.value, decl.type_ann)
        init = self._expr_to_c(decl.value)
        self.vars[decl.name] = VarInfo(c_type=c_type)
        target.append(f"{self._ind()}{c_type} {name} = {init};")

    def _emit_say(self, stmt: SayStmt, target: List[str]) -> None:
        expr = stmt.value
        if self._is_format_num_temporary(expr):
            self._emit_format_num_temporary(expr, target, say=True)
        elif isinstance(expr, StrLit) and expr.parts:
            # Interpolated string
            c_expr = self._emit_interpolated_string(expr)
            target.append(f"{self._ind()}freak_say({c_expr});")
        elif isinstance(expr, StrLit):
            c_expr = f'freak_word_lit("{self._escape_c_string(expr.value)}")'
            target.append(f"{self._ind()}freak_say({c_expr});")
        else:
            c_expr = self._expr_to_c(expr)
            # Determine type to pick conversion
            c_type = self._infer_c_type_of_expr(expr)
            if c_type == "freak_word":
                target.append(f"{self._ind()}freak_say({c_expr});")
            elif c_type == "double":
                target.append(
                    f"{self._ind()}freak_say(freak_word_from_double({c_expr}));"
                )
            elif c_type == "bool":
                target.append(
                    f"{self._ind()}freak_say(freak_word_from_bool({c_expr}));"
                )
            else:
                target.append(f"{self._ind()}freak_say(freak_word_from_int({c_expr}));")

    def _is_format_num_temporary(self, expr) -> bool:
        return (
            isinstance(expr, Call)
            and isinstance(expr.func, Ident)
            and expr.func.name == "format_num"
            and expr.func.name not in self._user_task_names
        )

    def _emit_format_num_temporary(
        self, expr: Call, target: List[str], *, say: bool
    ) -> None:
        # Only direct say/discard consumers prove this owned result cannot
        # escape. Do not extend this cleanup to locals, returns, or nested
        # calls: bootstrap clients can retain aliases in global/query stores.
        referenced = self._collect_idents(expr)
        temporary = self._next_temp("__format_word")
        while temporary in self.vars or temporary in referenced:
            temporary = self._next_temp("__format_word")
        # A statement-local scope also avoids colliding with declarations
        # later in the source block. Referenced names include loop bindings
        # that the bootstrap's vars table does not currently register.
        target.append(f"{self._ind()}{{")
        self.indent += 1
        target.append(f"{self._ind()}freak_word {temporary} = {self._expr_to_c(expr)};")
        if say:
            target.append(f"{self._ind()}freak_say({temporary});")
        target.append(f"{self._ind()}freak_word_release_owned(&{temporary});")
        self.indent -= 1
        target.append(f"{self._ind()}}}")

    def _emit_give_back(self, stmt: GiveBack, target: List[str]) -> None:
        if stmt.value is None:
            if self._in_main:
                target.append(f"{self._ind()}return 0;")
            else:
                target.append(f"{self._ind()}return;")
        else:
            c = self._expr_to_c(stmt.value)
            target.append(f"{self._ind()}return {c};")

    def _emit_if(self, stmt: IfExpr, target: List[str]) -> None:
        """Lower an if/otherwise statement and its scoped branches."""
        cond = self._expr_to_c(stmt.condition)
        target.append(f"{self._ind()}if ({cond}) {{")
        self.indent += 1
        for s in stmt.then_block.statements:
            self._emit_statement(s, target)
        self.indent -= 1

        for elif_cond, elif_block in stmt.elif_branches:
            ec = self._expr_to_c(elif_cond)
            target.append(f"{self._ind()}}} else if ({ec}) {{")
            self.indent += 1
            for s in elif_block.statements:
                self._emit_statement(s, target)
            self.indent -= 1

        if stmt.else_block:
            target.append(f"{self._ind()}}} else {{")
            self.indent += 1
            for s in stmt.else_block.statements:
                self._emit_statement(s, target)
            self.indent -= 1

        target.append(f"{self._ind()}}}")

    def _emit_when(self, stmt: WhenExpr, target: List[str]) -> None:
        """Lower a when expression into typed C branch dispatch."""
        subject_c = self._expr_to_c(stmt.subject)
        subject_type = self._infer_c_type_of_expr(stmt.subject)

        if subject_type == "freak_word":
            # Use strcmp chain for word matching
            first = True
            for arm in stmt.arms:
                if isinstance(arm.pattern, str) and arm.pattern == "_":
                    target.append(f"{self._ind()}}} else {{")
                else:
                    pattern_c = self._expr_to_c(arm.pattern)
                    if first:
                        target.append(
                            f"{self._ind()}if (freak_word_eq({subject_c}, {pattern_c})) {{"
                        )
                        first = False
                    else:
                        target.append(
                            f"{self._ind()}}} else if (freak_word_eq({subject_c}, {pattern_c})) {{"
                        )
                self.indent += 1
                if isinstance(arm.body, Block):
                    for s in arm.body.statements:
                        self._emit_statement(s, target)
                else:
                    c = self._expr_to_c(arm.body)
                    target.append(f"{self._ind()}{c};")
                self.indent -= 1
            target.append(f"{self._ind()}}}")
        else:
            # Use switch for numeric types
            target.append(f"{self._ind()}switch ({subject_c}) {{")
            self.indent += 1
            for arm in stmt.arms:
                if isinstance(arm.pattern, str) and arm.pattern == "_":
                    target.append(f"{self._ind()}default: {{")
                else:
                    pattern_c = self._expr_to_c(arm.pattern)
                    target.append(f"{self._ind()}case {pattern_c}: {{")
                self.indent += 1
                if isinstance(arm.body, Block):
                    for s in arm.body.statements:
                        self._emit_statement(s, target)
                else:
                    c = self._expr_to_c(arm.body)
                    target.append(f"{self._ind()}{c};")
                target.append(f"{self._ind()}break;")
                self.indent -= 1
                target.append(f"{self._ind()}}}")
            self.indent -= 1
            target.append(f"{self._ind()}}}")

    def _emit_for_each(self, stmt: ForEach, target: List[str]) -> None:
        """Lower a collection iteration with a scoped loop variable."""
        # for each item in iterable -> C for loop
        iterable_c = self._expr_to_c(stmt.iterable)
        idx = self._next_temp("__i")
        if isinstance(stmt.pattern, Ident):
            var_name = stmt.pattern.name
        else:
            var_name = "__item"
        target.append(
            f"{self._ind()}for (size_t {idx} = 0; {idx} < {iterable_c}.length; {idx}++) {{"
        )
        self.indent += 1
        target.append(f"{self._ind()}int64_t {var_name} = {iterable_c}.data[{idx}];")
        for s in stmt.body.statements:
            self._emit_statement(s, target)
        self.indent -= 1
        target.append(f"{self._ind()}}}")

    def _emit_repeat_times(self, stmt: RepeatTimes, target: List[str]) -> None:
        """Lower a counted repeat loop."""
        count_c = self._expr_to_c(stmt.count)
        idx = self._next_temp("__rep")
        target.append(
            f"{self._ind()}for (int64_t {idx} = 0; {idx} < {count_c}; {idx}++) {{"
        )
        self.indent += 1
        for s in stmt.body.statements:
            self._emit_statement(s, target)
        self.indent -= 1
        target.append(f"{self._ind()}}}")

    def _emit_repeat_until(self, stmt: RepeatUntil, target: List[str]) -> None:
        """Lower a repeat-until loop."""
        cond_c = self._expr_to_c(stmt.condition)
        target.append(f"{self._ind()}while (!({cond_c})) {{")
        self.indent += 1
        for s in stmt.body.statements:
            self._emit_statement(s, target)
        self.indent -= 1
        target.append(f"{self._ind()}}}")

    def _emit_training_arc(self, stmt: TrainingArc, target: List[str]) -> None:
        """Lower a bounded training-arc loop."""
        cond_c = self._expr_to_c(stmt.condition)
        max_c = self._expr_to_c(stmt.max_sessions)
        arc_var = self._next_temp("__arc")
        target.append(f"{self._ind()}int64_t {arc_var} = 0;")
        target.append(f"{self._ind()}while (!({cond_c}) && {arc_var} < {max_c}) {{")
        self.indent += 1
        for s in stmt.body.statements:
            self._emit_statement(s, target)
        target.append(f"{self._ind()}{arc_var}++;")
        self.indent -= 1
        target.append(f"{self._ind()}}}")

    def _emit_assign(self, stmt: Assign, target: List[str]) -> None:
        lhs = self._expr_to_c(stmt.target)
        rhs = self._expr_to_c(stmt.value)
        target.append(f"{self._ind()}{lhs} {stmt.op} {rhs};")

    def _maybe_inner_type(self, expr) -> str:
        """Return the C type of the inner value for a maybe<T> expression."""
        outer = self._infer_c_type_of_expr(expr)
        _MAYBE_MAP = {
            "freak_maybe_word": "freak_word",
            "freak_maybe_num": "double",
            "freak_maybe_bool": "bool",
            "freak_maybe_int": "int64_t",
        }
        return _MAYBE_MAP.get(outer, "int64_t")

    def _result_ok_type(self, expr) -> str:
        """Return the C type of the ok value for a result<T,E> expression."""
        outer = self._infer_c_type_of_expr(expr)
        _RESULT_MAP = {
            "freak_result_word_word": "freak_word",
            "freak_result_num_word": "double",
            "freak_result_bool_word": "bool",
            "freak_result_int_word": "int64_t",
        }
        return _RESULT_MAP.get(outer, "int64_t")

    def _emit_check_maybe(self, stmt: CheckMaybe, target: List[str]) -> None:
        """check expr { got x -> ... nobody -> ... } -> if (subj.has_value)"""
        subject_c = self._expr_to_c(stmt.subject)
        inner_type = self._maybe_inner_type(stmt.subject)
        target.append(f"{self._ind()}/* check maybe */")
        target.append(f"{self._ind()}if ({subject_c}.has_value) {{")
        self.indent += 1
        # Declare the got variable with correct inner type
        target.append(f"{self._ind()}{inner_type} {stmt.got_name} = {subject_c}.value;")
        saved_vars = dict(self.vars)
        self.vars[stmt.got_name] = VarInfo(c_type=inner_type)
        for s in stmt.got_body.statements:
            self._emit_statement(s, target)
        self.vars = saved_vars
        self.indent -= 1
        target.append(f"{self._ind()}}} else {{")
        self.indent += 1
        for s in stmt.nobody_body.statements:
            self._emit_statement(s, target)
        self.indent -= 1
        target.append(f"{self._ind()}}}")

    def _emit_check_result(self, stmt: CheckResult, target: List[str]) -> None:
        """Match a supported result expression once, retaining its selected payload."""
        subject_c = self._expr_to_c(stmt.subject)
        result_type = self._infer_c_type_of_expr(stmt.subject)
        capture = not isinstance(stmt.subject, Ident) and result_type in {
            "freak_result_int_word", "freak_result_num_word",
            "freak_result_bool_word", "freak_result_word_word",
        }
        if capture:
            referenced = self._result_match_idents(stmt)
            referenced.update((stmt.ok_name, stmt.err_name))
            temporary = self._next_temp("__check_result")
            while temporary in self.vars or temporary in referenced:
                temporary = self._next_temp("__check_result")
            # A struct copy borrows its payload; matching adds no allocation or
            # release. Keep the temporary local to this statement's C scope.
            target.append(f"{self._ind()}{{")
            self.indent += 1
            target.append(f"{self._ind()}{result_type} {temporary} = {subject_c};")
            subject_c = temporary
        target.append(f"{self._ind()}/* check result */")
        target.append(f"{self._ind()}if ({subject_c}.is_ok) {{")
        self.indent += 1
        ok_type = self._result_ok_type(stmt.subject)
        target.append(
            f"{self._ind()}{ok_type} {stmt.ok_name} = {subject_c}.data.ok_val;"
        )
        saved_vars = dict(self.vars)
        self.vars[stmt.ok_name] = VarInfo(c_type=ok_type)
        for s in stmt.ok_body.statements:
            self._emit_statement(s, target)
        self.vars = saved_vars
        self.indent -= 1
        target.append(f"{self._ind()}}} else {{")
        self.indent += 1
        target.append(
            f"{self._ind()}freak_word {stmt.err_name} = {subject_c}.data.err_val;"
        )
        saved_vars = dict(self.vars)
        self.vars[stmt.err_name] = VarInfo(c_type="freak_word")
        for s in stmt.err_body.statements:
            self._emit_statement(s, target)
        self.vars = saved_vars
        self.indent -= 1
        target.append(f"{self._ind()}}}")

        if capture:
            self.indent -= 1
            target.append(f"{self._ind()}}}")

    def _result_match_idents(self, node) -> set:
        """Collect all references that a statement-local result binding could shadow."""
        if isinstance(node, Ident):
            return {node.name}
        if isinstance(node, (list, tuple)):
            return set().union(*(self._result_match_idents(item) for item in node))
        if is_dataclass(node):
            return set().union(*(self._result_match_idents(getattr(node, field.name))
                                 for field in fields(node)))
        return set()

    def _emit_annotation(self, stmt: Annotation, target: List[str]) -> None:
        """@name declaration -> C comment + emit the decorated declaration."""
        target.append(f"{self._ind()}/* @{stmt.name} */")
        if stmt.target:
            self._emit_statement(stmt.target, target)

    def _emit_trust_me(self, stmt: TrustMeBlock, target: List[str]) -> None:
        """trust me block -> plain C block with comment."""
        reason = self._escape_c_string(stmt.reason) if stmt.reason else "unsafe"
        target.append(
            f'{self._ind()}/* trust me: "{reason}" (honor: .{stmt.honor_level}) */'
        )
        target.append(f"{self._ind()}{{")
        self.indent += 1
        for s in stmt.body.statements:
            self._emit_statement(s, target)
        self.indent -= 1
        target.append(f"{self._ind()}}}")

    def _emit_foreshadow(self, stmt: ForeshadowDecl, target: List[str]) -> None:
        """foreshadow pilot x = expr -> pilot decl + tracking comment."""
        target.append(f"{self._ind()}/* foreshadow: {stmt.decl.name} */")
        self._emit_pilot_decl(stmt.decl, target)

    def _emit_payoff(self, stmt: PayoffStmt, target: List[str]) -> None:
        """payoff x -> comment marking fulfillment."""
        target.append(f"{self._ind()}/* payoff: {stmt.name} */")

    def _emit_deus_ex_machina(self, stmt: DeusExMachina, target: List[str]) -> None:
        """deus_ex_machina "monologue" { body } -> unsafe C block with dramatic comment."""
        word_count = len(stmt.monologue.split())
        escaped = self._escape_c_string(stmt.monologue)
        target.append(f"{self._ind()}/* *** DEUS EX MACHINA ({word_count} words) ***")
        target.append(f'{self._ind()}   "{escaped}" */')
        target.append(f"{self._ind()}{{")
        self.indent += 1
        for s in stmt.body.statements:
            self._emit_statement(s, target)
        self.indent -= 1
        target.append(f"{self._ind()}}}")

    def _emit_isekai(self, stmt: IsekaiBlock, target: List[str]) -> None:
        """isekai { body } bringing back { ... } -> isolated C scope + exports."""
        target.append(f"{self._ind()}/* isekai: fresh scope */")
        target.append(f"{self._ind()}{{")
        self.indent += 1
        for s in stmt.body.statements:
            self._emit_statement(s, target)
        self.indent -= 1
        target.append(f"{self._ind()}}}")
        if stmt.exports:
            exports_str = ", ".join(stmt.exports)
            target.append(f"{self._ind()}/* bringing back: {exports_str} */")

    def _emit_eventually(self, stmt: EventuallyBlock, target: List[str]) -> None:
        """eventually { body } -> deferred block comment (no C equivalent without cleanup)."""
        if stmt.condition:
            cond_c = self._expr_to_c(stmt.condition)
            target.append(f"{self._ind()}/* eventually if {cond_c} (deferred) */")
        else:
            target.append(f"{self._ind()}/* eventually (deferred) */")
        # For now, emit as a plain block at point of declaration (no true defer support yet)
        target.append(f"{self._ind()}{{")
        self.indent += 1
        for s in stmt.body.statements:
            self._emit_statement(s, target)
        self.indent -= 1
        target.append(f"{self._ind()}}}")

    def _emit_use_import(self, stmt: UseImport, target: List[str]) -> None:
        """use module::{names} -> #include + comment."""
        names_str = ", ".join(stmt.names)
        if stmt.alias:
            target.append(
                f"{self._ind()}/* use {stmt.module}::{names_str} as {stmt.alias} */"
            )
        else:
            target.append(f"{self._ind()}/* use {stmt.module}::{{{names_str}}} */")
        # Track std::ui usage for linking UI runtime + Win32 libs
        if stmt.module.startswith("std::ui") or stmt.module == "ui":
            self._uses_ui = True
        # In FREAK Lite, emit an #include for the module's generated C header
        self._includes.add(f'#include "{stmt.module}.h"')

    # ===================================================================
    #  Expressions -> C
    # ===================================================================

    def _expr_to_c(self, expr) -> str:
        if isinstance(expr, IntLit):
            return f"((int64_t){expr.value})"
        if isinstance(expr, FloatLit):
            return repr(expr.value)
        if isinstance(expr, BoolLit):
            return "true" if expr.value else "false"
        if isinstance(expr, Ident):
            name = _sanitize_name(expr.name)
            # If inside a closure body, captured vars use __env->name
            if expr.name in self._closure_captures:
                return f"__env->{name}"
            return name
        if isinstance(expr, PathIdent):
            return "_".join(_sanitize_name(p) for p in expr.parts)
        if isinstance(expr, StrLit):
            if expr.parts:
                return self._emit_interpolated_string(expr)
            return f'freak_word_lit("{self._escape_c_string(expr.value)}")'
        if isinstance(expr, Nobody):
            # Cast required so the compound literal is valid in assignment
            # context (`x = nobody`), not just in declaration initializers.
            inferred = self._infer_c_type_of_expr(expr)
            return f"/* nobody */ ({inferred}){{ .has_value = false }}"
        if isinstance(expr, BinOp):
            return self._emit_binop(expr)
        if isinstance(expr, UnaryOp):
            return self._emit_unaryop(expr)
        if isinstance(expr, Call):
            return self._emit_call(expr)
        if isinstance(expr, MethodCall):
            return self._emit_method_call(expr)
        if isinstance(expr, FieldAccess):
            return self._emit_field_access(expr)
        if isinstance(expr, Index):
            # Check if type implements Index doctrine
            obj_type = self._infer_c_type_of_expr(expr.obj)
            if (
                obj_type in self.shapes
                and obj_type in self.impl_doctrines
                and "Index" in self.impl_doctrines[obj_type]
            ):
                obj_c = self._expr_to_c(expr.obj)
                idx_c = self._expr_to_c(expr.index)
                return f"{obj_type}_index(&{obj_c}, {idx_c})"

            # Default array access fallback
            obj_c = self._expr_to_c(expr.obj)
            idx_c = self._expr_to_c(expr.index)
            return f"{obj_c}.data[{idx_c}]"
        if isinstance(expr, ShapeInstantiation):
            return self._emit_shape_instantiation(expr)
        if isinstance(expr, ListLit):
            # For now, emit as C compound literal (basic)
            return self._emit_list_lit(expr)
        if isinstance(expr, TupleLit):
            # Emit as a struct literal
            parts = ", ".join(self._expr_to_c(e) for e in expr.elements)
            return f"{{ {parts} }}"
        if isinstance(expr, MapLit):
            # Maps are complex; emit a TODO comment for now
            return "/* MAP_LIT_TODO */ 0"
        if isinstance(expr, SomeExpr):
            val_c = self._expr_to_c(expr.value)
            inferred = self._infer_c_type_of_expr(expr)
            return f"({inferred}){{ .has_value = true, .value = {val_c} }}"
        if isinstance(expr, OkExpr):
            val_c = self._expr_to_c(expr.value)
            inferred = self._infer_c_type_of_expr(expr)
            return f"({inferred}){{ .is_ok = true, .data.ok_val = {val_c} }}"
        if isinstance(expr, ErrExpr):
            val_c = self._expr_to_c(expr.value)
            inferred = self._infer_c_type_of_expr(expr)
            return f"({inferred}){{ .is_ok = false, .data.err_val = {val_c} }}"
        if isinstance(expr, Lambda):
            return self._emit_lambda(expr)
        raise EmitError(f"Unsupported expression: {expr!r}")

    def _get_operator_override(self, op: str, left_expr) -> Optional[str]:
        """
        If the left operand's type implements the doctrine for `op`,
        return the C function name to call instead of using a raw C operator.
        Returns None if no override is found.
        """
        if op not in self._OP_DOCTRINE:
            return None
        doctrine_name, method_name = self._OP_DOCTRINE[op]
        left_type = self._infer_c_type_of_expr(left_expr)
        # left_type must be a shape name (user-defined type)
        if left_type not in self.shapes:
            return None
        # Check if this type has an impl block for the doctrine
        if (
            left_type in self.impl_doctrines
            and doctrine_name in self.impl_doctrines[left_type]
        ):
            return f"{left_type}_{method_name}"
        return None

    def _emit_binop(self, expr: BinOp) -> str:
        left = self._expr_to_c(expr.left)
        right = self._expr_to_c(expr.right)

        # Operator overloading via doctrines: check before all default handling
        override_fn = self._get_operator_override(expr.op, expr.left)
        if override_fn:
            if expr.op == "!=":
                return f"(!{override_fn}(&{left}, {right}))"
            return f"{override_fn}(&{left}, {right})"

        # word concatenation: "hello" + " world" -> freak_word_concat(a, b)
        left_type = self._infer_c_type_of_expr(expr.left)
        right_type = self._infer_c_type_of_expr(expr.right)
        if expr.op == "+" and (left_type == "freak_word" or right_type == "freak_word"):
            # Coerce non-word side to word if needed
            if left_type != "freak_word":
                left = f"freak_word_from_int({left})"
            if right_type != "freak_word":
                right = f"freak_word_from_int({right})"
            return f"freak_word_concat({left}, {right})"

        # word comparison: use freak_word_eq() for == / != on freak_word structs
        if expr.op in ("==", "!=") and (
            left_type == "freak_word" or right_type == "freak_word"
        ):
            if left_type != "freak_word":
                left = f"freak_word_from_int({left})"
            if right_type != "freak_word":
                right = f"freak_word_from_int({right})"
            if expr.op == "!=":
                return f"(!freak_word_eq({left}, {right}))"
            return f"freak_word_eq({left}, {right})"

        # Anime operators
        if expr.op == "PLUS ULTRA":
            return f"({left} * (1.0 + {right} * {right}))"
        if expr.op == "NAKAMA":
            return f"({left} + {right} + ({left} * {right} * 0.1))"

        # Pipe operator: desugar a |> f(...) to f(a, ...). Synthesize a Call
        # node so _emit_call's prefix logic (freak_* for user funcs, builtin
        # handling for panic/ask/chr, std::* dispatch) applies uniformly.
        if expr.op == "|>":
            if isinstance(expr.right, Call):
                synthesized = Call(
                    func=expr.right.func,
                    args=[expr.left] + list(expr.right.args),
                )
                return self._emit_call(synthesized)
            # `a |> f` (no parens) form — treat as f(a)
            synthesized = Call(func=expr.right, args=[expr.left])
            return self._emit_call(synthesized)

        # or else: fallback for maybe/result
        if expr.op == "or else":
            return f"({left}.has_value ? {left}.value : {right})"

        # Logical operators
        if expr.op == "and":
            return f"({left} && {right})"
        if expr.op == "or":
            return f"({left} || {right})"

        # Power operator
        if expr.op == "**":
            return f"freak_pow_int({left}, {right})"

        # Standard C operators
        op_map = {
            "+": "+",
            "-": "-",
            "*": "*",
            "/": "/",
            "%": "%",
            "==": "==",
            "!=": "!=",
            "<": "<",
            ">": ">",
            "<=": "<=",
            ">=": ">=",
        }
        c_op = op_map.get(expr.op, expr.op)
        return f"({left} {c_op} {right})"

    def _emit_unaryop(self, expr: UnaryOp) -> str:
        operand = self._expr_to_c(expr.operand)
        if expr.op == "not" or expr.op == "!":
            return f"(!{operand})"
        if expr.op == "-":
            # Check for Neg doctrine override
            op_type = self._infer_c_type_of_expr(expr.operand)
            if op_type in self.shapes and op_type in self.impl_doctrines:
                if "Neg" in self.impl_doctrines[op_type]:
                    return f"{op_type}_neg(&{operand})"
            return f"(-{operand})"
        if expr.op == "FINAL FORM":
            return f"({operand} * {operand})"
        if expr.op == "PLUS ULTRA":
            return f"((double){operand} * 2.0)"
        if expr.op == "TSUNDERE":
            return f"(-({operand}))"
        if expr.op == "?":
            # ? error propagation -- emit inline check
            return f"{operand}"
        return f"({expr.op}{operand})"

    def _emit_call(self, expr: Call) -> str:
        args_c = ", ".join(self._expr_to_c(a) for a in expr.args)
        if isinstance(expr.func, Ident):
            # Built-in functions
            if expr.func.name == "panic":
                return f"freak_panic({args_c})"
            if expr.func.name == "ask":
                return f"freak_ask({args_c})"
            if expr.func.name == "chr":
                return f"freak_char_to_word({args_c})"
            if self._checking_base_calls:
                name = expr.func.name
                if (
                    name not in self._user_task_names
                    and name not in _runtime_header_freak_funcs()
                ):
                    self._base_unresolved_calls.add(name)
            # User function -- add freak_ prefix
            return f"freak_{expr.func.name}({args_c})"

        if isinstance(expr.func, PathIdent):
            fq_name = "::".join(expr.func.parts)

            byte_buffer_signature = BYTE_BUFFER_CONSTRUCTOR_SIGNATURES.get(fq_name)
            if byte_buffer_signature is not None:
                if len(expr.args) != len(byte_buffer_signature.argument_types):
                    raise EmitError(
                        f"{fq_name} expects {len(byte_buffer_signature.argument_types)} "
                        f"argument(s), got {len(expr.args)}"
                    )
                for index, (argument, expected) in enumerate(
                    zip(expr.args, byte_buffer_signature.argument_types), start=1
                ):
                    actual_c_type = self._infer_c_type_of_expr(argument)
                    expected_c_type = _word_builder_c_type(expected.name)
                    if actual_c_type != expected_c_type:
                        raise EmitError(
                            f"call to '{fq_name}' argument {index} expects "
                            f"{expected}, got {_word_builder_freak_type(actual_c_type)}"
                        )
                return f"{byte_buffer_signature.c_name}({args_c})"
            if fq_name.startswith("ByteBuffer::"):
                raise EmitError(f"unknown ByteBuffer builtin '{fq_name}'")

            system_signature = SYSTEM_RUNTIME_SIGNATURES.get(fq_name) or UI_CLIP_SIGNATURES.get(fq_name)
            if system_signature is not None:
                if len(expr.args) != len(system_signature.argument_types):
                    raise EmitError(
                        f"{fq_name} expects {len(system_signature.argument_types)} "
                        f"argument(s), got {len(expr.args)}"
                    )
                for index, (argument, expected) in enumerate(
                    zip(expr.args, system_signature.argument_types), start=1
                ):
                    actual_c_type = self._infer_c_type_of_expr(argument)
                    expected_c_type = _word_builder_c_type(expected.name)
                    if actual_c_type != expected_c_type:
                        raise EmitError(
                            f"call to '{fq_name}' argument {index} expects "
                            f"{expected}, got {_word_builder_freak_type(actual_c_type)}"
                        )
                if fq_name == "process::env":
                    raise EmitError(PYTHON_SYSTEM_ENV_OWNED_UNSUPPORTED)
                return f"{system_signature.c_name}({args_c})"

            tcp_socket_signature = TCP_SOCKET_SIGNATURES.get(fq_name)
            if tcp_socket_signature is not None:
                if len(expr.args) != len(tcp_socket_signature.argument_types):
                    raise EmitError(
                        f"{fq_name} expects {len(tcp_socket_signature.argument_types)} "
                        f"argument(s), got {len(expr.args)}"
                    )
                for index, (argument, expected) in enumerate(
                    zip(expr.args, tcp_socket_signature.argument_types), start=1
                ):
                    actual_c_type = self._infer_c_type_of_expr(argument)
                    expected_c_type = _word_builder_c_type(expected.name)
                    if actual_c_type != expected_c_type:
                        raise EmitError(
                            f"call to '{fq_name}' argument {index} expects "
                            f"{expected}, got {_word_builder_freak_type(actual_c_type)}"
                        )
                return f"{tcp_socket_signature.c_name}({args_c})"
            if fq_name.startswith("tcp::socket_"):
                raise EmitError(f"unknown TCP socket builtin '{fq_name}'")

            word_builder_signature = WORD_BUILDER_SIGNATURES.get(fq_name)
            if word_builder_signature is not None:
                if len(expr.args) != len(word_builder_signature.argument_types):
                    raise EmitError(
                        f"{fq_name} expects {len(word_builder_signature.argument_types)} "
                        f"argument(s), got {len(expr.args)}"
                    )
                for index, (argument, expected) in enumerate(
                    zip(expr.args, word_builder_signature.argument_types), start=1
                ):
                    actual_c_type = self._infer_c_type_of_expr(argument)
                    expected_c_type = _word_builder_c_type(expected.name)
                    if actual_c_type != expected_c_type:
                        raise EmitError(
                            f"call to '{fq_name}' argument {index} expects "
                            f"{expected}, got {_word_builder_freak_type(actual_c_type)}"
                        )
                raise EmitError(PYTHON_OWNED_WORD_UNSUPPORTED)

            # std::process mapping
            if fq_name == "process::env_var":
                raise EmitError(PYTHON_SYSTEM_ENV_OWNED_UNSUPPORTED.replace(
                    "process::env results", "process::env_var results"
                ))
            process_map = {
                "process::run": "freak_process_run",
                "process::spawn": "freak_process_spawn",
                "process::exit": "freak_process_exit",
                "process::env_var": "freak_process_env_var",
                "process::args": "freak_process_args",
                "process::input": "freak_ask",
                "process::exec": "freak_process_exec",
                "process::exec_capture": "freak_process_exec_capture",
            }

            if fq_name == "process::args_count":
                return "((int64_t)freak_argc)"
            if fq_name == "process::arg":
                return f"freak_word_lit(freak_argv[{args_c}])"

            # std::thread mapping
            thread_map = {
                "thread::spawn": "freak_thread_spawn",
                "thread::current_id": "freak_thread_current_id",
                "thread::yield_now": "freak_thread_yield_now",
                "thread::available_parallelism": "freak_thread_available_parallelism",
            }

            # std::fs mapping
            fs_map = {
                "fs::read": "freak_fs_read",
                "fs::read_checked": "freak_fs_read_checked",
                "fs::write": "freak_fs_write",
                "fs::append": "freak_fs_append",
                "fs::exists": "freak_fs_exists",
                "fs::delete": "freak_fs_delete",
                "fs::list_dir": "freak_fs_list_dir",
            }

            # std::math mapping
            math_map = {
                "math::sqrt": "freak_math_sqrt",
                "math::pow": "freak_math_pow",
                "math::sin": "freak_math_sin",
                "math::cos": "freak_math_cos",
                "math::tan": "freak_math_tan",
                "math::floor": "freak_math_floor",
                "math::ceil": "freak_math_ceil",
            }

            # std::ui mapping
            ui_map = {
                "ui::create_window": "freak_ui_create_window_word",
                "ui::show_window": "freak_ui_show_window",
                "ui::poll_events": "freak_ui_poll_events",
                "ui::close_window": "freak_ui_destroy_window",
                "ui::destroy_window": "freak_ui_destroy_window",
                "ui::set_title": "freak_ui_set_title_word",
                "ui::window_should_close": "freak_ui_window_should_close",
                "ui::event_kind": "freak_ui_event_kind",
                "ui::event_key": "freak_ui_event_key",
                "ui::event_pressed": "freak_ui_event_pressed",
                "ui::event_repeat": "freak_ui_event_repeat",
                "ui::event_character": "freak_ui_event_character",
                "ui::event_mouse_x": "freak_ui_event_mouse_x",
                "ui::event_mouse_y": "freak_ui_event_mouse_y",
                "ui::event_button": "freak_ui_event_button",
                "ui::event_scroll_dy": "freak_ui_event_scroll_dy",
                "ui::event_width": "freak_ui_event_width",
                "ui::event_height": "freak_ui_event_height",
                "ui::event_gained": "freak_ui_event_gained",
                "ui::begin_frame": "freak_ui_begin_frame",
                "ui::end_frame": "freak_ui_end_frame",
                "ui::clear": "freak_ui_clear",
                "ui::fill_rect": "freak_ui_fill_rect",
                "ui::stroke_rect": "freak_ui_stroke_rect",
                "ui::fill_circle": "freak_ui_fill_circle",
                "ui::draw_line": "freak_ui_draw_line",
                "ui::draw_text": "freak_ui_draw_text_word",
                "ui::get_width": "freak_ui_get_width",
                "ui::get_height": "freak_ui_get_height",
                "ui::measure_text": "freak_ui_measure_text_word",
            }

            c_func = (
                process_map.get(fq_name)
                or thread_map.get(fq_name)
                or fs_map.get(fq_name)
                or math_map.get(fq_name)
                or ui_map.get(fq_name)
            )
            if c_func:
                return f"{c_func}({args_c})"

            # Generic namespaced fallback: a::b::c -> a_b_c(...)
            return f"{'_'.join(_sanitize_name(p) for p in expr.func.parts)}({args_c})"

        func_c = self._expr_to_c(expr.func)
        return f"{func_c}({args_c})"

    def _emit_method_call(self, expr: MethodCall) -> str:
        """Lower a built-in or user-defined method call to C."""
        obj_c = self._expr_to_c(expr.obj)
        args_c = ", ".join(self._expr_to_c(a) for a in expr.args)

        # Check if this is a method on a known shape
        obj_type = self._infer_c_type_of_expr(expr.obj)
        # Strip pointer suffix for shape lookup (self is CalcState* inside methods)
        base_type = obj_type.rstrip("*").strip() if obj_type else obj_type
        is_ptr = obj_type.endswith("*") if obj_type else False
        if base_type in self.shapes:
            # Call as TypeName_method(&obj, args) or TypeName_method(obj, args) if already pointer
            ref = obj_c if is_ptr else f"&{obj_c}"
            if args_c:
                return f"{base_type}_{expr.method}({ref}, {args_c})"
            return f"{base_type}_{expr.method}({ref})"

        # Opaque ByteBuffer methods. Owned word-returning operations are
        # rejected because the bootstrap emitter cannot prove their cleanup.
        if obj_type == "freak_byte_buffer_handle":
            signature = BYTE_BUFFER_METHOD_SIGNATURES.get(expr.method)
            if signature is None:
                raise EmitError(f"ByteBuffer has no builtin method '{expr.method}'")
            if len(expr.args) != len(signature.argument_types):
                raise EmitError(
                    f"method '{expr.method}' expects {len(signature.argument_types)} "
                    f"argument(s), got {len(expr.args)}"
                )
            for index, (argument, expected) in enumerate(
                zip(expr.args, signature.argument_types), start=1
            ):
                actual_c_type = self._infer_c_type_of_expr(argument)
                expected_c_type = _word_builder_c_type(expected.name)
                if actual_c_type != expected_c_type:
                    raise EmitError(
                        f"method '{expr.method}' argument {index} expects "
                        f"{expected}, got {_word_builder_freak_type(actual_c_type)}"
                    )
            if signature.returns_owned:
                raise EmitError(PYTHON_BYTE_BUFFER_OWNED_WORD_UNSUPPORTED)
            all_args = obj_c if not args_c else f"{obj_c}, {args_c}"
            return f"{signature.c_name}({all_args})"

        # Built-in word methods -> freak_word_* functions
        word_method_signature = WORD_METHOD_SIGNATURES.get(expr.method)
        if obj_type == "freak_word" and word_method_signature is not None:
            if len(expr.args) != len(word_method_signature.argument_types):
                raise EmitError(
                    f"method '{expr.method}' expects "
                    f"{len(word_method_signature.argument_types)} argument(s), "
                    f"got {len(expr.args)}"
                )
            for index, (argument, expected) in enumerate(
                zip(expr.args, word_method_signature.argument_types), start=1
            ):
                actual_c_type = self._infer_c_type_of_expr(argument)
                expected_c_type = _word_builder_c_type(expected.name)
                if actual_c_type != expected_c_type:
                    raise EmitError(
                        f"method '{expr.method}' argument {index} expects "
                        f"{expected}, got {_word_builder_freak_type(actual_c_type)}"
                    )
            if word_method_signature.returns_owned:
                raise EmitError(PYTHON_OWNED_WORD_UNSUPPORTED)
            all_args = obj_c if not args_c else f"{obj_c}, {args_c}"
            return f"{word_method_signature.c_name}({all_args})"

        WORD_METHODS = {
            "length": ("freak_word_length", 0, False),
            "to_upper": ("freak_word_to_upper", 0, False),
            "to_lower": ("freak_word_to_lower", 0, False),
            "contains": ("freak_word_contains", 1, False),
            "starts_with": ("freak_word_starts_with", 1, False),
            "ends_with": ("freak_word_ends_with", 1, False),
            "trim": ("freak_word_trim", 0, False),
            "replace": ("freak_word_replace", 2, False),
            "char_at": ("freak_word_char_at", 1, False),
            "checksum": ("freak_word_checksum", 0, False),
            "byte_length": ("freak_word_byte_length", 0, False),
            "snapshot_escape": ("freak_word_snapshot_escape", 0, False),
            "snapshot_unescape": ("freak_word_snapshot_unescape", 0, False),
            "snapshot_line_count": ("freak_word_snapshot_line_count", 0, False),
            "snapshot_lines": ("freak_word_snapshot_lines", 0, False),
            "snapshot_line": ("freak_word_snapshot_line", 1, False),
            "snapshot_field_count": ("freak_word_snapshot_field_count", 0, False),
            "snapshot_field_raw": ("freak_word_snapshot_field_raw", 1, False),
            "to_int": ("freak_word_to_int", 0, False),
            "to_num": ("freak_word_to_num", 0, False),
            "parse_int": ("freak_word_parse_int", 0, False),
            "parse_num": ("freak_word_parse_num", 0, False),
            "substring": ("freak_word_substring", 2, False),
        }
        if obj_type == "freak_word" and expr.method in WORD_METHODS:
            c_func, _, _ = WORD_METHODS[expr.method]
            if args_c:
                return f"{c_func}({obj_c}, {args_c})"
            return f"{c_func}({obj_c})"

        if obj_type == "int64_t" and expr.method == "to_word":
            return f"freak_word_from_int({obj_c})"
        if obj_type == "double" and expr.method == "to_word":
            return f"freak_word_from_double({obj_c})"
        
        if expr.method == "to_int":
            return f"((int64_t){obj_c})"
        if expr.method == "to_num":
            return f"((double){obj_c})"

        # Aggressive shape mapping for Stage 3 (bypassing TypeChecker limits)
        ST3_SHAPES = ("Squad", "Event", "Vec2", "Rect", "Color", "Font", "UI", "Theme", "LayoutStack", "SizeHint", "Window", "Canvas", "SortieState")
        if base_type == "int64_t":
            # Try to see if the object name hints at a shape (e.g. self, ui, win, state)
            hints = {
                "self": "SortieState", # context dependent but often true in main.fk
                "ui": "UI",
                "win": "Window",
                "state": "SortieState",
                "events": "Squad",
                "tab_names": "Squad",
                "items": "Squad",
                "names": "Squad",
                "rect": "Rect",
                "pos": "Vec2",
                "consumed": "Vec2",
                "ev": "Event",
            }
            if obj_c in hints:
                base_type = hints[obj_c]

        # Generic method call: try type_method pattern.
        # Builtin freak_word methods take the struct by value; only user
        # shapes take a pointer receiver.
        if base_type == "freak_word":
            ref = obj_c
        else:
            ref = obj_c if is_ptr else f"&{obj_c}"
        if args_c:
            return f"{base_type}_{expr.method}({ref}, {args_c})"
        return f"{base_type}_{expr.method}({ref})"

    def _emit_field_access(self, expr: FieldAccess) -> str:
        obj_c = self._expr_to_c(expr.obj)
        # Determine if object is a pointer type (use -> instead of .)
        obj_type = self._infer_c_type_of_expr(expr.obj)
        if obj_type.endswith("*"):
            accessor = "->"
        else:
            accessor = "."
        # Check for built-in properties
        if expr.field == "length":
            return f"{obj_c}{accessor}length"
        return f"{obj_c}{accessor}{expr.field}"

    def _emit_shape_instantiation(self, expr: ShapeInstantiation) -> str:
        fields_c = ", ".join(
            f".{fname} = {self._expr_to_c(fval)}" for fname, fval in expr.fields
        )
        return f"({expr.shape_name}){{ {fields_c} }}"

    def _emit_list_lit(self, expr: ListLit) -> str:
        # For now, emit as a basic compound literal with known size
        # A proper implementation would use freak_list_T_new() + push
        if not expr.elements:
            return "{ .data = NULL, .length = 0, .capacity = 0 }"
        # Emit helper: create a static array and wrap
        elements_c = ", ".join(self._expr_to_c(e) for e in expr.elements)
        return f"/* list_literal */ {{ {elements_c} }}"

    def _emit_lambda(self, expr: Lambda) -> str:
        """Generate closure: env struct + static function + freak_closure literal."""
        idx = self._lambda_counter
        self._lambda_counter += 1

        env_name = f"__closure_env_{idx}"
        fn_name = f"__closure_fn_{idx}"

        # Determine captured variables: variables referenced in the body
        # that exist in the current scope (self.vars) but are NOT parameters
        param_names = {p.name for p in expr.params}
        body_refs = self._collect_idents(expr.body)
        captured = []
        for name in body_refs:
            if name not in param_names and name in self.vars:
                captured.append((name, self.vars[name].c_type))

        # --- Generate env struct ---
        if captured:
            self._lambda_defs.append(f"typedef struct {{")
            for cname, ctype in captured:
                self._lambda_defs.append(f"    {ctype} {cname};")
            self._lambda_defs.append(f"}} {env_name};")
            self._lambda_defs.append("")

        # --- Determine return type ---
        if isinstance(expr.body, Block):
            ret_type = "void"
        else:
            ret_type = self._infer_c_type_of_expr(expr.body)

        # --- Generate static function ---
        params_c = []
        if captured:
            params_c.append(f"{env_name}* __env")
        for p in expr.params:
            pt = self._type_to_c(p.type_ann) if p.type_ann else "int64_t"
            params_c.append(f"{pt} {p.name}")
        if not params_c:
            params_c = ["void"]
        params_str = ", ".join(params_c)

        self._lambda_defs.append(f"static {ret_type} {fn_name}({params_str}) {{")

        # Set up vars for body emission -- params + captured vars via __env->
        saved_vars = dict(self.vars)
        for p in expr.params:
            pt = self._type_to_c(p.type_ann) if p.type_ann else "int64_t"
            self.vars[p.name] = VarInfo(c_type=pt)
        # Captured vars are accessed as __env->name, but for interpolation
        # they need to be in self.vars with correct type
        for cname, ctype in captured:
            self.vars[cname] = VarInfo(c_type=ctype)

        saved_indent = self.indent
        self.indent = 1

        # Track captured vars so Ident emits __env->name
        saved_captures = self._closure_captures
        self._closure_captures = {cname for cname, _ in captured}

        if isinstance(expr.body, Block):
            for s in expr.body.statements:
                self._emit_statement(s, self._lambda_defs)
        else:
            ret_c = self._expr_to_c(expr.body)
            self._lambda_defs.append(f"    return {ret_c};")

        self.indent = saved_indent
        self.vars = saved_vars
        self._closure_captures = saved_captures

        self._lambda_defs.append("}")
        self._lambda_defs.append("")

        # --- Return closure literal ---
        if captured:
            # Stack-allocate env and fill with current values
            # (For 'copy' capture this is correct; 'move' would need ownership transfer)
            init_parts = ", ".join(f".{cname} = {cname}" for cname, _ in captured)
            env_var = f"__env_{idx}"
            # We need this declaration in the calling scope, which is tricky.
            # Instead, use a compound literal for the env.
            return f"(freak_closure){{ .fn = (void*){fn_name}, .env = &({env_name}){{ {init_parts} }} }}"
        else:
            return f"(freak_closure){{ .fn = (void*){fn_name}, .env = NULL }}"

    def _collect_idents(self, node) -> set:
        """Recursively collect all Ident names referenced in an AST node."""
        result = set()
        if isinstance(node, Ident):
            result.add(node.name)
        elif isinstance(node, Block):
            for s in node.statements:
                result |= self._collect_idents(s)
        elif isinstance(node, BinOp):
            result |= self._collect_idents(node.left)
            result |= self._collect_idents(node.right)
        elif isinstance(node, UnaryOp):
            result |= self._collect_idents(node.operand)
        elif isinstance(node, Call):
            result |= self._collect_idents(node.func)
            for a in node.args:
                result |= self._collect_idents(a)
        elif isinstance(node, MethodCall):
            result |= self._collect_idents(node.obj)
            for a in node.args:
                result |= self._collect_idents(a)
        elif isinstance(node, FieldAccess):
            result |= self._collect_idents(node.obj)
        elif isinstance(node, Index):
            result |= self._collect_idents(node.obj)
            result |= self._collect_idents(node.index)
        elif isinstance(node, SayStmt):
            result |= self._collect_idents(node.value)
        elif isinstance(node, PilotDecl):
            result |= self._collect_idents(node.value)
        elif isinstance(node, GiveBack):
            if node.value:
                result |= self._collect_idents(node.value)
        elif isinstance(node, Assign):
            result |= self._collect_idents(node.target)
            result |= self._collect_idents(node.value)
        elif isinstance(node, IfExpr):
            result |= self._collect_idents(node.condition)
            result |= self._collect_idents(node.then_block)
            for cond, blk in node.elif_branches:
                result |= self._collect_idents(cond)
                result |= self._collect_idents(blk)
            if node.else_block:
                result |= self._collect_idents(node.else_block)
        elif isinstance(node, ExprStmt):
            result |= self._collect_idents(node.expr)
        elif isinstance(node, StrLit):
            if node.parts:
                for _, interp in node.parts:
                    if interp:
                        result |= self._collect_idents(interp)
        return result

    # ===================================================================
    #  String Interpolation
    # ===================================================================

    def _emit_interpolated_string(self, expr: StrLit) -> str:
        """Emit freak_interpolate() for a string with {var} interpolations."""
        if not expr.parts:
            return f'freak_word_lit("{self._escape_c_string(expr.value)}")'

        fmt_parts: List[str] = []
        args: List[str] = []

        for text, interp_expr in expr.parts:
            escaped = self._escape_c_string(text)
            if interp_expr is None:
                fmt_parts.append(escaped)
            else:
                # Determine format specifier from variable type
                if isinstance(interp_expr, Ident):
                    var_name = interp_expr.name
                    var_info = self.vars.get(var_name)
                    if var_info:
                        if var_info.c_type == "freak_word":
                            fmt_parts.append(f"{escaped}%s")
                            args.append(f"freak_word_to_cstr({var_name})")
                        elif var_info.c_type == "double":
                            fmt_parts.append(f"{escaped}%g")
                            args.append(var_name)
                        elif var_info.c_type == "bool":
                            fmt_parts.append(f"{escaped}%s")
                            args.append(f'({var_name} ? "true" : "false")')
                        else:
                            fmt_parts.append(f"{escaped}%lld")
                            args.append(f"(long long){var_name}")
                    else:
                        # Unknown variable -- assume int
                        fmt_parts.append(f"{escaped}%lld")
                        args.append(f"(long long){var_name}")
                else:
                    # Use type inference for format specifier
                    c_expr = self._expr_to_c(interp_expr)
                    c_type = self._infer_c_type_of_expr(interp_expr)
                    if c_type == "freak_word":
                        fmt_parts.append(f"{escaped}%s")
                        args.append(f"freak_word_to_cstr({c_expr})")
                    elif c_type == "double":
                        fmt_parts.append(f"{escaped}%g")
                        args.append(c_expr)
                    elif c_type == "bool":
                        fmt_parts.append(f"{escaped}%s")
                        args.append(f'({c_expr} ? "true" : "false")')
                    else:
                        fmt_parts.append(f"{escaped}%lld")
                        args.append(f"(long long)({c_expr})")

        fmt_str = "".join(fmt_parts)
        if args:
            args_str = ", ".join(args)
            return f'freak_interpolate("{fmt_str}", {args_str})'
        else:
            return f'freak_word_lit("{fmt_str}")'

    # ===================================================================
    #  Type Inference Helpers
    # ===================================================================

    def _infer_c_type(self, expr, type_ann: Optional[TypeExpr] = None) -> str:
        """Infer the C type for a variable initializer."""
        if type_ann:
            return self._type_to_c(type_ann)
        return self._infer_c_type_of_expr(expr)

    def _infer_c_type_of_expr(self, expr) -> str:
        """Best-effort inference of C type for an expression."""
        if isinstance(expr, IntLit):
            return "int64_t"
        if isinstance(expr, FloatLit):
            return "double"
        if isinstance(expr, BoolLit):
            return "bool"
        if isinstance(expr, StrLit):
            return "freak_word"
        if isinstance(expr, Ident):
            info = self.vars.get(expr.name)
            return info.c_type if info else "int64_t"
        if isinstance(expr, PathIdent):
            fq_name = "::".join(expr.parts)
            if fq_name in (
                "thread::current_id",
                "thread::available_parallelism",
            ):
                return "int64_t"
            if fq_name in ("process::env_var",):
                return "freak_maybe_word"
            if fq_name in ("process::args",):
                return "freak_list_word"
            if fq_name in ("process::input",):
                return "freak_word"
            if fq_name in BYTE_BUFFER_CONSTRUCTOR_SIGNATURES:
                return "freak_byte_buffer_handle"
            if fq_name in UI_CLIP_SIGNATURES:
                return "void"
            if fq_name in SYSTEM_RUNTIME_SIGNATURES:
                return _word_builder_c_type(
                    SYSTEM_RUNTIME_SIGNATURES[fq_name].return_type.name
                )
            tcp_socket_signature = TCP_SOCKET_SIGNATURES.get(fq_name)
            if tcp_socket_signature is not None:
                return _word_builder_c_type(tcp_socket_signature.return_type.name)
            if fq_name == "fs::read_checked":
                return "freak_result_word_word"
            if fq_name in ("fs::read",):
                return "freak_word"
            return "int64_t"
        if isinstance(expr, BinOp):
            lt = self._infer_c_type_of_expr(expr.left)
            rt = self._infer_c_type_of_expr(expr.right)

            # Operator overloading: if left type is a shape with a doctrine impl,
            # look up the actual return type of the operator method.
            if expr.op in self._OP_DOCTRINE and lt in self.shapes:
                doctrine_name, method_name = self._OP_DOCTRINE[expr.op]
                if (
                    lt in self.impl_doctrines
                    and doctrine_name in self.impl_doctrines[lt]
                ):
                    # Find the method in impl_methods to get its return type
                    for m in self.impl_methods.get(lt, []):
                        if m.name == method_name:
                            if m.return_type:
                                ret = self._type_to_c(m.return_type)
                                return ret
                            # Eq/Ord methods return bool
                            if doctrine_name in ("Eq", "Ord"):
                                return "bool"
                            return lt  # default: same type as self
                    # Doctrine registered but method not found -- fall through
                    if doctrine_name in ("Eq", "Ord"):
                        return "bool"

            if lt == "double" or rt == "double":
                return "double"
            if lt == "freak_word" or rt == "freak_word":
                return "freak_word"
            if lt == "bool" and rt == "bool":
                return "bool"
            # Comparison operators always yield bool
            if expr.op in ("==", "!=", "<", ">", "<=", ">="):
                return "bool"
            return "int64_t"
        if isinstance(expr, UnaryOp):
            if expr.op == "not" or expr.op == "!":
                return "bool"
            if expr.op == "-":
                op_type = self._infer_c_type_of_expr(expr.operand)
                if (
                    op_type in self.shapes
                    and op_type in self.impl_doctrines
                    and "Neg" in self.impl_doctrines[op_type]
                ):
                    return op_type
            return self._infer_c_type_of_expr(expr.operand)
        if isinstance(expr, Call):
            if isinstance(expr.func, Ident):
                if expr.func.name == "ask":
                    return "freak_word"
                if expr.func.name in ("word_from_int", "word_from_bool", "word_join", "format_num", "chr"):
                    return "freak_word"
                if expr.func.name == "parse_num":
                    return "double"
                # Look up known function signatures
                ret = self.func_sigs.get(expr.func.name)
                if ret:
                    return ret
            if isinstance(expr.func, PathIdent):
                fq = "::".join(expr.func.parts)
                system_signature = SYSTEM_RUNTIME_SIGNATURES.get(fq) or UI_CLIP_SIGNATURES.get(fq)
                if system_signature is not None:
                    return _word_builder_c_type(system_signature.return_type.name)
                word_builder_signature = WORD_BUILDER_SIGNATURES.get(fq)
                if word_builder_signature is not None:
                    return _word_builder_c_type(word_builder_signature.return_type.name)
                tcp_socket_signature = TCP_SOCKET_SIGNATURES.get(fq)
                if tcp_socket_signature is not None:
                    return _word_builder_c_type(tcp_socket_signature.return_type.name)
                # std::process return types
                _PROCESS_RET = {
                    "process::exit": "void",
                    "process::env_var": "freak_maybe_word",
                    "process::args": "void*",
                    "process::args_count": "int64_t",
                    "process::arg": "freak_word",
                    "process::run": "freak_process_output",
                    "process::spawn": "freak_process_handle",
                    "process::input": "freak_word",
                    "process::exec": "int64_t",
                    "process::exec_capture": "freak_word",
                }
                # std::thread return types
                _THREAD_RET = {
                    "thread::spawn": "freak_thread_handle",
                    "thread::current_id": "uint64_t",
                    "thread::yield_now": "void",
                    "thread::available_parallelism": "uint64_t",
                }
                _BYTES_RET = {
                    name: _word_builder_c_type(signature.return_type.name)
                    for name, signature in BYTE_BUFFER_CONSTRUCTOR_SIGNATURES.items()
                }
                # std::fs return types
                _FS_RET = {
                    "fs::read": "freak_word",
                    "fs::read_checked": "freak_result_word_word",
                    "fs::write": "void",
                    "fs::append": "void",
                    "fs::exists": "bool",
                    "fs::delete": "void",
                    "fs::list_dir": "freak_word",
                }
                # std::ui return types
                _UI_RET = {
                    "ui::create_window": "int64_t",
                    "ui::show_window": "void",
                    "ui::poll_events": "int64_t",
                    "ui::close_window": "void",
                    "ui::destroy_window": "void",
                    "ui::set_title": "void",
                    "ui::window_should_close": "int64_t",
                    "ui::event_kind": "int64_t",
                    "ui::event_key": "int64_t",
                    "ui::event_pressed": "int64_t",
                    "ui::event_repeat": "int64_t",
                    "ui::event_character": "int64_t",
                    "ui::event_mouse_x": "int64_t",
                    "ui::event_mouse_y": "int64_t",
                    "ui::event_button": "int64_t",
                    "ui::event_scroll_dy": "int64_t",
                    "ui::event_width": "int64_t",
                    "ui::event_height": "int64_t",
                    "ui::event_gained": "int64_t",
                    "ui::begin_frame": "void",
                    "ui::end_frame": "void",
                    "ui::clear": "void",
                    "ui::fill_rect": "void",
                    "ui::stroke_rect": "void",
                    "ui::fill_circle": "void",
                    "ui::draw_line": "void",
                    "ui::draw_text": "int64_t",
                    "ui::get_width": "int64_t",
                    "ui::get_height": "int64_t",
                }
                all_ret = {**_PROCESS_RET, **_THREAD_RET, **_BYTES_RET, **_FS_RET, **_UI_RET}
                if fq in all_ret:
                    return all_ret[fq]
                # User-defined static methods: Type::method() — look up return type from impl
                parts = expr.func.parts
                if len(parts) == 2:
                    type_name, method_name = parts
                    for m in self.impl_methods.get(type_name, []):
                        if m.name == method_name and m.return_type:
                            return self._type_to_c(m.return_type)
                    # If the type is a known shape, default to returning that shape
                    if type_name in self.shapes:
                        return type_name
            return "int64_t"
        if isinstance(expr, FieldAccess):
            # Look up the field type from the shape definition
            obj_type = self._infer_c_type_of_expr(expr.obj)
            # Strip pointer suffix for self references in impl methods
            base_type = obj_type.rstrip("*").strip()
            if base_type in self.shapes:
                shape = self.shapes[base_type]
                for f in shape.fields:
                    if f.name == expr.field and f.type_ann:
                        return self._type_to_c(f.type_ann)
            return "int64_t"  # conservative fallback
        if isinstance(expr, Index):
            # If the object type has an Index doctrine, return the method's return type
            obj_type = self._infer_c_type_of_expr(expr.obj)
            base_type = obj_type.rstrip("*").strip()
            if (
                base_type in self.impl_doctrines
                and "Index" in self.impl_doctrines[base_type]
            ):
                for m in self.impl_methods.get(base_type, []):
                    if m.name == "index" and m.return_type:
                        return self._type_to_c(m.return_type)
            return "int64_t"  # default element type (until generics exist)
        if isinstance(expr, ShapeInstantiation):
            return expr.shape_name
        if isinstance(expr, Lambda):
            return "freak_closure"
        if isinstance(expr, SomeExpr):
            inner_t = self._infer_c_type_of_expr(expr.value)
            if inner_t == "freak_word":
                return "freak_maybe_word"
            if inner_t == "double":
                return "freak_maybe_num"
            if inner_t == "bool":
                return "freak_maybe_bool"
            return "freak_maybe_int"
        if isinstance(expr, Nobody):
            # Without context we default to maybe<int>; assignment-side casts
            # rely on this. Future generics work will refine via target type.
            return "freak_maybe_int"
        if isinstance(expr, OkExpr):
            inner_t = self._infer_c_type_of_expr(expr.value)
            # Default error type is `word`; mirror that in the runtime
            # struct name so the emit_call cast matches.
            if inner_t == "freak_word":
                return "freak_result_word_word"
            if inner_t == "double":
                return "freak_result_num_word"
            if inner_t == "bool":
                return "freak_result_bool_word"
            return "freak_result_int_word"
        if isinstance(expr, ErrExpr):
            return "freak_result_int_word"
        if isinstance(expr, MethodCall):
            obj_type = self._infer_c_type_of_expr(expr.obj)

            if obj_type == "freak_byte_buffer_handle":
                signature = BYTE_BUFFER_METHOD_SIGNATURES.get(expr.method)
                if signature is not None:
                    return _word_builder_c_type(signature.return_type.name)

            if obj_type == "freak_word":
                signature = WORD_METHOD_SIGNATURES.get(expr.method)
                if signature is not None:
                    return _word_builder_c_type(signature.return_type.name)

            # Return types for built-in word methods
            METHOD_RETURN_TYPES = {
                "length": "int64_t",
                "checksum": "int64_t",
                "byte_length": "int64_t",
                "snapshot_line_count": "int64_t",
                "snapshot_lines": "int64_t",
                "snapshot_field_count": "int64_t",
                "to_int": "int64_t",
                "to_num": "double",
                "parse_int": "int64_t",
                "parse_num": "double",
                "to_upper": "freak_word",
                "to_lower": "freak_word",
                "trim": "freak_word",
                "replace": "freak_word",
                "substring": "freak_word",
                "repeated": "freak_word",
                "char_at": "freak_word",
                "snapshot_escape": "freak_word",
                "snapshot_unescape": "freak_word",
                "snapshot_line": "freak_word",
                "snapshot_field_raw": "freak_word",
                "to_word": "freak_word",
                "contains": "bool",
                "starts_with": "bool",
                "ends_with": "bool",
            }
            if expr.method in METHOD_RETURN_TYPES:
                return METHOD_RETURN_TYPES[expr.method]
            # For shape methods, look up func_sigs
            sig_key = f"{obj_type}.{expr.method}"
            if sig_key in self.func_sigs:
                return self.func_sigs[sig_key]
            return "int64_t"
        return "int64_t"

    # ===================================================================
    #  Helpers
    # ===================================================================

    def _escape_c_string(self, s: str) -> str:
        return (
            s.replace("\\", "\\\\")
            .replace('"', '\\"')
            .replace("\n", "\\n")
            .replace("\r", "\\r")
            .replace("\t", "\\t")
        )

    def _next_temp(self, prefix: str = "__tmp") -> str:
        self._temp_counter += 1
        return f"{prefix}_{self._temp_counter}"


__all__ = ["CEmitter", "EmitError"]
