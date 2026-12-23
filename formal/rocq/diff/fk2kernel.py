"""Translate a FREAK program into Kernel FREAK, or say why it is out of reach.

Kernel FREAK is the language that formal/rocq proves sound. This module
reads the part of V4 FREAK that maps onto it and prints the s-expression
form that formal/rocq/extract/kcheck reads. Anything else raises
OutOfFragment with a short reason, so the diff report can count what the
kernel does not cover yet.

What maps, and how:

  int, bool           Copy types, as in the kernel
  word                the kernel's Move type
  shape S { ... }     an opaque Move value (kernel type word). Building one
                      is a call to a synthetic task $mk.S that takes every
                      field by value, so moving a word into a field moves it
                      in the kernel too. A Copy field read p.f is a call to
                      $get.S.f(lend p); a field write p.f = e is a call to
                      $set.S.f(lend mut p, e), which needs p live, writable
                      and not lent elsewhere, as a field write does in V4.
  x.clone()           $clone_T(lend x): reads x, returns a fresh value
  x.length()          the kernel's ELen x (a word read that does not move)
  a + b (words)       $concat(lend a, lend b): Meiya reads both operands of a
                      word concatenation and moves neither (checked on V4)
  say e               a read: ELen for a word name, the expression itself
                      for int/bool, one read per {name} in a string
  repeat N times {b}  a while loop over a fresh int counter
  process::args_count()
                      the int literal 1. Its value does not matter to the
                      checker, which treats both if arms as reachable.
  give back e         only as the last statement of a task (the kernel's
                      return expression); a task with no return type gives
                      back int 0
  pilot r = lend x    a loan local (the kernel's letref); also lend mut,
                      `pilot q = r` (copies a shared loan, moves a lend mut
                      one) and `r = lend y` (setref). Using r: r.length(),
                      r.clone(), r.f, r.f = e, say r, and passing r to a
                      lend / lend mut parameter, all through the loan.
                      Passing a lend mut loan local to a task moves it, as
                      in Meiya: an (end r) follows the statement, so a
                      name read later in that statement is refused.
                      A loan ends at its last use (NLL): a liveness pass
                      (nll below) puts an (end r) right after each point
                      where r stops being live, inside if arms too, and
                      after a loop for a loan the loop keeps alive.
  shadowing           a binding that reuses a visible name gets a fresh
                      kernel name (name$N); the kernel forbids shadowing.
                      A loan local and a plain binding never share a kernel
                      name within a task, so the liveness pass can tell
                      them apart.

Not translated (OutOfFragment): routes, when/check, maybe/result, lists,
maps, arrays, tuples, closures, methods, impls, doctrines, generics,
lifetimes, loans of fields or elements, reborrows through a loan local,
value uses of a loan local, returned loans, break/continue, early returns,
uninitialized locals, partial moves out of fields, and every std call
except process::args_count. Those are later slices of the plan in
formal/rocq/README.md.
"""
from __future__ import annotations

import dataclasses
import re


class OutOfFragment(Exception):
    """The program uses something Kernel FREAK does not model yet."""


TOKEN_RE = re.compile(r"""
    (?P<ws>[ \t\r\n]+)
  | (?P<comment>--[^\n]*)
  | (?P<string>"(?:[^"\\]|\\.)*")
  | (?P<number>[0-9][0-9_]*)
  | (?P<name>[A-Za-z_][A-Za-z0-9_]*)
  | (?P<op>->|::|\+=|-=|\*=|/=|==|!=|<=|>=|\|\||&&|[-+*/%<>=(){}\[\],:.;@?|&!'#$^~])
""", re.VERBOSE)


@dataclasses.dataclass
class Tok:
    kind: str
    text: str


def tokenize(source: str) -> list[Tok]:
    out: list[Tok] = []
    pos = 0
    while pos < len(source):
        match = TOKEN_RE.match(source, pos)
        if not match:
            raise OutOfFragment(f"unlexable character {source[pos]!r}")
        pos = match.end()
        kind = match.lastgroup
        if kind in ("ws", "comment"):
            continue
        out.append(Tok(kind, match.group()))
    out.append(Tok("eof", ""))
    return out


KERNEL_TYPES = {"int": "int", "bool": "bool", "word": "word"}
# Prefix of every name the translator makes up (helper tasks, loop
# counters). FREAK identifiers cannot contain `$`, so a source task or
# binding can never collide with one; kcheck's reader accepts it in names.
GEN = "$"
BOOL_WORDS = {"true": "true", "yes": "true", "hai": "true",
              "false": "false", "no": "false", "iie": "false"}
STMT_KEYWORDS = {"pilot", "fixed", "if", "else", "while", "repeat", "say", "give",
                 "for", "loop", "when", "check", "break", "continue", "eventually",
                 "isekai", "trust", "training", "foreshadow", "payoff"}


def interpolation_holes(raw: str) -> list[str] | None:
    r"""The {..} hole bodies of a word literal's raw text, scanned like V4's HIR
    (freak_hir v4_hir_word_plan): a backslash always skips the next character,
    so `\\{w}` is an escaped backslash then a hole, and `\{w}` is literal.
    None when a `{` is never closed."""
    holes: list[str] = []
    index = 0
    while index < len(raw):
        if raw[index] == "\\":
            index += 2
        elif raw[index] == "{":
            close = raw.find("}", index + 1)
            if close < 0:
                return None
            holes.append(raw[index + 1:close])
            index = close + 1
        else:
            index += 1
    return holes


# A kernel name as it appears in an s-expression (translator names add `$`).
KNAME = r"[A-Za-z_$][A-Za-z0-9_$.]*"
VAR_RE = re.compile(rf"\(var ({KNAME})\)")
STRING_RE = re.compile(r'"(?:[^"\\]|\\.)*"')
# Tokens after a name that make it part of a larger expression.
CONTINUES = {".", "(", "[", "+", "-", "<", ">", "==", "<=", ">=", "!=", "*", "/", "%", "::"}


def is_loan(ty: str) -> bool:
    return ty.startswith("&")


def loan_target(ty: str) -> str:
    return ty.removeprefix("&mut ").removeprefix("&")


def loan_mut(ty: str) -> bool:
    return ty.startswith("&mut ")


class Scope(dict):
    """Source name -> FREAK type (`&T` / `&mut T` for a loan local), plus the
    kernel name of each source name. A binding that reuses a visible name gets
    a fresh kernel name, since the kernel forbids shadowing; `copy` keeps both
    maps for a nested block, so the outer name comes back after it."""

    def __init__(self, types=(), ren: dict[str, str] | None = None):
        super().__init__(types)
        self.ren = dict(ren or {})

    def copy(self) -> "Scope":
        return Scope(self, self.ren)

    def __eq__(self, other):
        if not isinstance(other, Scope):
            return NotImplemented
        return dict.__eq__(self, other) and self.ren == other.ren

    __hash__ = None

    def k(self, name: str) -> str:
        return self.ren.get(name, name)


def sexp_str(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


@dataclasses.dataclass
class Shape:
    name: str
    fields: list[tuple[str, str]]  # (field, FREAK type)

    def field_type(self, field: str) -> str:
        for name, ty in self.fields:
            if name == field:
                return ty
        raise OutOfFragment(f"unknown field {self.name}.{field}")


@dataclasses.dataclass
class TaskSig:
    name: str
    params: list[tuple[str, str, str]]  # (mode, name, FREAK type)
    ret: str | None                      # FREAK type, None for void


class Translator:
    def __init__(self, source: str):
        self.toks = tokenize(source)
        self.i = 0
        self.shapes: dict[str, Shape] = {}
        self.sigs: dict[str, TaskSig] = {}
        self.synthetic: dict[str, str] = {}
        self.counter = 0
        self.kinds: dict[str, str] = {}  # kernel name -> "loan" / "plain", per task
        self.moved: list[str] = []       # lend mut loan locals the statement passed on
        self.passed_on = False           # a call in this statement already moved one

    # ---- token helpers -------------------------------------------------
    def peek(self, k: int = 0) -> Tok:
        return self.toks[min(self.i + k, len(self.toks) - 1)]

    def at(self, text: str, k: int = 0) -> bool:
        tok = self.peek(k)
        return tok.kind in ("name", "op") and tok.text == text

    def take(self) -> Tok:
        tok = self.peek()
        self.i += 1
        return tok

    def expect(self, text: str) -> None:
        tok = self.take()
        if tok.text != text:
            raise OutOfFragment(f"expected {text!r}, found {tok.text!r}")

    def name(self) -> str:
        tok = self.take()
        if tok.kind != "name":
            raise OutOfFragment(f"expected a name, found {tok.text!r}")
        return tok.text

    # ---- types ---------------------------------------------------------
    def parse_type(self) -> str:
        name = self.name()
        if self.at("<") or self.at("[") or self.at("::"):
            raise OutOfFragment(f"type {name}<...> / path types")
        if name in KERNEL_TYPES or name in self.shapes:
            return name
        if name == "void":
            return "void"
        raise OutOfFragment(f"type {name}")

    def kernel_type(self, ty: str) -> str:
        if is_loan(ty):
            return f"(ref {'mut' if loan_mut(ty) else 'shared'} {self.kernel_type(loan_target(ty))})"
        if ty in KERNEL_TYPES:
            return KERNEL_TYPES[ty]
        if ty in self.shapes:
            return "word"
        raise OutOfFragment(f"type {ty}")

    # ---- top level -----------------------------------------------------
    def translate(self) -> str:
        # Pass 1: shapes and task signatures, so bodies can see all of them.
        bodies: list[tuple[TaskSig, int]] = []
        while self.peek().kind != "eof":
            if self.at("shape"):
                self.parse_shape()
            elif self.at("task"):
                sig, start = self.parse_task_head()
                bodies.append((sig, start))
                self.skip_block()
            else:
                raise OutOfFragment(f"top-level {self.peek().text!r}")
        if "main" not in self.sigs:
            raise OutOfFragment("no main task")
        main = self.sigs["main"]
        if main.params or main.ret not in ("int", None):
            raise OutOfFragment("main with parameters or a non-int return")
        tasks = []
        for sig, start in bodies:
            self.i = start
            tasks.append(self.parse_task_body(sig))
        tasks.extend(self.synthetic.values())
        return "(program\n " + "\n ".join(tasks) + ")\n"

    def parse_shape(self) -> None:
        self.expect("shape")
        name = self.name()
        if self.at("<"):
            raise OutOfFragment("generic or lifetime shape")
        self.expect("{")
        fields = []
        while not self.at("}"):
            fname = self.name()
            self.expect(":")
            fields.append((fname, self.peek().text))
            self.take()
            if self.at("<") or self.at("["):
                raise OutOfFragment("shape field of a composite type")
            if self.at(","):
                self.take()
        self.expect("}")
        if name in self.shapes:
            raise OutOfFragment(f"shape {name} declared twice")
        self.shapes[name] = Shape(name, fields)

    def parse_task_head(self) -> tuple[TaskSig, int]:
        self.expect("task")
        name = self.name()
        if self.at("<"):
            raise OutOfFragment("generic task")
        self.expect("(")
        params = []
        while not self.at(")"):
            mode = "val"
            if self.at("lend"):
                self.take()
                mode = "lend"
                if self.at("mut"):
                    self.take()
                    mode = "lendmut"
            pname = self.name()
            self.expect(":")
            params.append((mode, pname, self.parse_type()))
            if self.at(","):
                self.take()
        self.expect(")")
        ret = None
        if self.at("->"):
            self.take()
            ret = self.parse_type()
            if ret == "void":
                ret = None
        if not self.at("{"):
            raise OutOfFragment(f"task {name} has no body block")
        if name in self.sigs:
            raise OutOfFragment(f"task {name} declared twice")
        sig = TaskSig(name, params, ret)
        self.sigs[name] = sig
        return sig, self.i

    def skip_block(self) -> None:
        self.expect("{")
        depth = 1
        while depth:
            tok = self.take()
            if tok.kind == "eof":
                raise OutOfFragment("unclosed block")
            if tok.text == "{":
                depth += 1
            elif tok.text == "}":
                depth -= 1

    def parse_task_body(self, sig: TaskSig) -> str:
        # A give back is parsed at task level, outside the per-statement
        # reset, so start each task with no moves on record.
        self.moved, self.passed_on = [], False
        for mode, pname, ty in sig.params:
            if ty == "void":
                raise OutOfFragment("void parameter")
        scope = Scope({pname: ty for _, pname, ty in sig.params})
        if len(scope) != len(sig.params):
            raise OutOfFragment("duplicate parameter names")
        self.kinds = {pname: "plain" for _, pname, _ in sig.params}
        self.expect("{")
        stmts, ret = self.parse_block_body(scope, outermost=True, sig=sig)
        if ret is None:
            if sig.ret is not None:
                raise OutOfFragment(f"task {sig.name} does not end in give back")
            ret = "(int 0)"
        loans = {k for k, kind in self.kinds.items() if kind == "loan"}
        if loans:
            body, _ = nll(parse_sexp(stmts), loans, uses(parse_sexp(ret), loans))
            stmts = render_sexp(body)
        params = " ".join(f"({m} {p} {self.kernel_type(t)})" for m, p, t in sig.params)
        ret_ty = self.kernel_type(sig.ret) if sig.ret else "int"
        return f"(task {sig.name} ({params}) {stmts} {ret} {ret_ty})"

    # ---- statements ----------------------------------------------------
    def parse_block_body(self, scope: Scope, outermost: bool = False,
                         sig: TaskSig | None = None) -> tuple[str, str | None]:
        """Statements up to the closing brace. Returns (seq, give-back expr)."""
        stmts = []
        ret = None
        while not self.at("}"):
            if self.peek().kind == "eof":
                raise OutOfFragment("unclosed block")
            if ret is not None:
                raise OutOfFragment("statement after give back")
            if self.at("give") and self.at("back", 1):
                if not outermost:
                    raise OutOfFragment("early give back")
                self.take()
                self.take()
                expr, ty = self.parse_expr(scope)
                want = sig.ret if sig else None
                if want is None or self.kernel_type(ty) != self.kernel_type(want):
                    raise OutOfFragment("give back type does not match the task")
                ret = expr
                continue
            outer, self.moved = self.moved, []
            outer_passed, self.passed_on = self.passed_on, False
            stmts.extend(self.parse_stmt(scope))
            stmts.extend(f"(end {kname})" for kname in dict.fromkeys(self.moved))
            self.moved, self.passed_on = outer, outer_passed
        self.expect("}")
        return "(seq " + " ".join(stmts) + ")" if stmts else "(skip)", ret

    def nested_block(self, scope: Scope) -> str:
        self.expect("{")
        body, _ = self.parse_block_body(scope.copy())
        return body

    def fresh(self, stem: str) -> str:
        self.counter += 1
        return f"{GEN}{stem}{self.counter}"

    def bind(self, scope: Scope, name: str, ty: str) -> str:
        """Declare a source name; returns its kernel name. The name is fresh
        if it would shadow a visible binding, or if this task already used it
        for the other kind of binding (loan local vs plain)."""
        kind = "loan" if is_loan(ty) else "plain"
        kname = name
        if name in scope or self.kinds.get(name, kind) != kind:
            self.counter += 1
            kname = f"{name}{GEN}{self.counter}"
        self.kinds[kname] = kind
        scope[name] = ty
        scope.ren[name] = kname
        return kname

    def loan_local(self, scope: Scope) -> str | None:
        """The source name at the cursor if it is a bare loan local (not the
        start of a larger expression)."""
        tok = self.peek()
        if tok.kind == "name" and is_loan(scope.get(tok.text, "")) \
                and self.peek(1).text not in CONTINUES:
            return tok.text
        return None

    def parse_loan(self, scope: Scope) -> tuple[str, str]:
        """The right-hand side of a loan: `lend [mut] x` or a loan local.
        Returns (kernel rexpr, FREAK loan type)."""
        if self.at("lend"):
            self.take()
            mut = False
            if self.at("mut"):
                self.take()
                mut = True
            target = self.name()
            if target not in scope or self.peek().text in CONTINUES:
                raise OutOfFragment("lend of a non-local place")
            tty = scope[target]
            if is_loan(tty):
                raise OutOfFragment("reborrow through a loan local")
            kind = "lendmut" if mut else "lend"
            return f"({kind} {scope.k(target)})", ("&mut " if mut else "&") + tty
        source = self.loan_local(scope)
        if source is None:
            raise OutOfFragment("expected a loan")
        self.take()
        return f"(var {scope.k(source)})", scope[source]

    def parse_stmt(self, scope: Scope) -> list[str]:
        tok = self.peek()
        if self.at("pilot") or (self.at("fixed") and self.at("pilot", 1)):
            mut = "mut"
            if self.at("fixed"):
                self.take()
                mut = "fixed"
            self.expect("pilot")
            if self.at("mut"):
                self.take()
            name = self.name()
            ann = None
            if self.at(":"):
                self.take()
                ann = self.parse_type()
            if not self.at("="):
                raise OutOfFragment("uninitialized local")
            self.take()
            if self.at("lend") or self.loan_local(scope):
                if ann is not None:
                    raise OutOfFragment("annotated loan local")
                rexpr, lty = self.parse_loan(scope)
                kname = self.bind(scope, name, lty)
                return [f"(letref {mut} {kname} {rexpr})"]
            expr, ty = self.parse_expr(scope)
            if ann is not None and self.kernel_type(ann) != self.kernel_type(ty):
                raise OutOfFragment("annotation does not match the initializer")
            kname = self.bind(scope, name, ann or ty)
            return [f"(let {mut} {kname} {expr})"]
        if self.at("if"):
            return [self.parse_if(scope)]
        if self.at("while"):
            self.take()
            cond, ty = self.condition(scope)
            if ty != "bool":
                raise OutOfFragment("non-bool while condition")
            return [f"(while {cond} {self.nested_block(scope)})"]
        if self.at("repeat"):
            self.take()
            count, ty = self.condition(scope)
            if ty != "int":
                raise OutOfFragment("repeat count is not an int")
            self.expect("times")
            # V4 evaluates the count once, before the first pass.
            counter = self.fresh("rep")
            limit = self.fresh("count")
            body = self.nested_block(scope)
            step = f"(assign {counter} (add (var {counter}) (int 1)))"
            return [f"(let fixed {limit} {count})",
                    f"(let mut {counter} (int 0))",
                    f"(while (lt (var {counter}) (var {limit})) (seq {body} {step}))"]
        if self.at("say"):
            self.take()
            return self.parse_say(scope)
        if tok.kind == "name" and tok.text in STMT_KEYWORDS:
            raise OutOfFragment(f"statement {tok.text!r}")
        # assignment forms
        if tok.kind == "name" and self.peek(1).text in ("=", "+=", "-="):
            name = self.name()
            op = self.take().text
            if name not in scope:
                raise OutOfFragment(f"assignment to unknown {name}")
            kname = scope.k(name)
            if is_loan(scope[name]):
                if op != "=":
                    raise OutOfFragment(f"{op} on a loan local")
                rexpr, lty = self.parse_loan(scope)
                # Exact FREAK types: every shape is a `word` in the kernel.
                if lty != scope[name]:
                    raise OutOfFragment("rebinding a loan local to another type of loan")
                return [f"(setref {kname} {rexpr})"]
            if self.at("lend"):
                raise OutOfFragment("assigning a loan to a plain local")
            expr, ty = self.parse_expr(scope)
            if self.kernel_type(ty) != self.kernel_type(scope[name]):
                raise OutOfFragment("assignment type mismatch")
            if op != "=" and scope[name] == "word":
                if op == "-=" or ty != "word":
                    raise OutOfFragment(f"word {op}")
                # As for word `+`: both sides are read, neither is moved.
                right = self.read_arg(expr)
                expr = f"(call {self.concat('(lend x)', right)} (lend {kname}) {right})"
            elif op == "+=":
                if scope[name] != "int":
                    raise OutOfFragment(f"+= on {scope[name]}")
                expr = f"(add (var {kname}) {expr})"
            elif op == "-=":
                if scope[name] != "int":
                    raise OutOfFragment(f"-= on {scope[name]}")
                expr = f"(sub (var {kname}) {expr})"
            return [f"(assign {kname} {expr})"]
        if tok.kind == "name" and self.at(".", 1) and self.peek(2).kind == "name" \
                and self.peek(3).text in ("=", "+=", "-="):
            name = self.name()
            self.take()
            field = self.name()
            op = self.take().text
            shape = self.shape_of(name, scope)
            fty = shape.field_type(field)
            if fty not in KERNEL_TYPES and fty not in self.shapes:
                raise OutOfFragment(f"field type {fty}")
            expr, ty = self.parse_expr(scope)
            if self.kernel_type(ty) != self.kernel_type(fty):
                raise OutOfFragment("field assignment type mismatch")
            if op != "=":
                if fty != "int":
                    raise OutOfFragment("compound field assignment on non-int")
                getter = self.getter(shape, field)
                kop = "add" if op == "+=" else "sub"
                expr = f"({kop} (call {getter} (lend {scope.k(name)})) {expr})"
            setter = self.setter(shape, field)
            return [f"(expr (call {setter} (lendmut {scope.k(name)}) (val {expr})))"]
        expr, _ = self.parse_expr(scope)
        return [f"(expr {expr})"]

    def condition(self, scope: Scope) -> tuple[str, str]:
        """An if/while condition or repeat count. Passing a lend mut loan local
        on there would move it before the block, where the (end r) after the
        statement comes too late."""
        before = len(self.moved)
        cond = self.parse_expr(scope)
        if len(self.moved) != before:
            raise OutOfFragment("lend mut loan local passed on in a condition")
        return cond

    def parse_if(self, scope: Scope) -> str:
        self.expect("if")
        cond, ty = self.condition(scope)
        if ty != "bool":
            raise OutOfFragment("non-bool if condition")
        then = self.nested_block(scope)
        other = "(skip)"
        if self.at("else"):
            self.take()
            other = self.parse_if(scope.copy()) if self.at("if") else self.nested_block(scope)
        return f"(if {cond} {then} {other})"

    def parse_say(self, scope: Scope) -> list[str]:
        tok = self.peek()
        if tok.kind == "string":
            self.take()
            reads = []
            holes = interpolation_holes(tok.text[1:-1])
            if holes is None:
                raise OutOfFragment("unclosed { in a word literal")
            for name in holes:
                name = name.strip()
                if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", name):
                    raise OutOfFragment("interpolation of a non-name")
                reads.append(self.read_of(name, scope))
            return reads
        source = self.loan_local(scope)
        if source is not None:
            self.take()
            return [self.read_of(source, scope)]
        expr, ty = self.parse_expr(scope)
        if ty == "word" and VAR_RE.fullmatch(expr):
            return [f"(expr (len {expr[5:-1]}))"]
        if ty in ("int", "bool"):
            return [f"(expr {expr})"]
        raise OutOfFragment(f"say of a {ty} expression")

    def read_of(self, name: str, scope: Scope) -> str:
        if name not in scope:
            raise OutOfFragment(f"unknown name {name}")
        ty = scope[name]
        kname = scope.k(name)
        if ty in ("word", "&word", "&mut word"):
            return f"(expr (len {kname}))"
        if ty in ("int", "bool"):
            return f"(expr (var {kname}))"
        if is_loan(ty) and loan_target(ty) in ("int", "bool"):
            return f"(expr (deref {kname}))"
        raise OutOfFragment(f"say of a {ty} value")

    # ---- expressions ---------------------------------------------------
    def parse_expr(self, scope: Scope) -> tuple[str, str]:
        left, lty = self.parse_sum(scope)
        tok = self.peek()
        if tok.kind == "op" and tok.text in ("<", ">", "==", "<=", ">=", "!="):
            op = self.take().text
            right, rty = self.parse_sum(scope)
            if op in ("<=", ">=", "!="):
                raise OutOfFragment(f"operator {op}")
            if op in ("<", ">") and (lty != "int" or rty != "int"):
                raise OutOfFragment("ordering on non-int")
            if op == "==" and (lty != "int" or rty != "int"):
                raise OutOfFragment("== on non-int")
            if op == "<":
                return f"(lt {left} {right})", "bool"
            if op == ">":
                # The kernel has only <, so a > b is b < a. That swaps the
                # evaluation order, which only matters if an operand calls
                # a task (and so may move or lend something).
                if "(call " in left or "(call " in right:
                    raise OutOfFragment("> with a call operand (evaluation order)")
                return f"(lt {right} {left})", "bool"
            return f"(eq {left} {right})", "bool"
        if tok.kind == "name" and tok.text in ("and", "or", "not"):
            raise OutOfFragment(f"logic operator {tok.text}")
        if tok.kind == "op" and tok.text in ("*", "/", "%", "|>", "?", "&&", "||"):
            raise OutOfFragment(f"operator {tok.text}")
        return left, lty

    def parse_sum(self, scope: Scope) -> tuple[str, str]:
        left, lty = self.parse_unary(scope)
        while self.peek().kind == "op" and self.peek().text in ("+", "-"):
            op = self.take().text
            right, rty = self.parse_unary(scope)
            if op == "+" and lty == "word" and rty == "word":
                a, b = self.read_arg(left), self.read_arg(right)
                left = f"(call {self.concat(a, b)} {a} {b})"
                continue
            if lty != "int" or rty != "int":
                raise OutOfFragment(f"{op} on non-int")
            left = f"({'add' if op == '+' else 'sub'} {left} {right})"
        if self.peek().kind == "op" and self.peek().text in ("*", "/", "%"):
            raise OutOfFragment(f"operator {self.peek().text}")
        return left, lty

    def parse_unary(self, scope: Scope) -> tuple[str, str]:
        if self.at("-"):
            self.take()
            inner, ty = self.parse_unary(scope)
            if ty != "int":
                raise OutOfFragment("negation of non-int")
            return f"(sub (int 0) {inner})", "int"
        if self.at("not") or self.at("!"):
            raise OutOfFragment("not")
        return self.parse_postfix(scope)

    def parse_postfix(self, scope: Scope) -> tuple[str, str]:
        tok = self.take()
        if tok.kind == "number":
            digits = tok.text.replace('_', '').lstrip('0') or '0'
            # kcheck extracts Z to OCaml's 63-bit int (ExtrOcamlZInt). Check the
            # length first: int() refuses strings past Python's digit limit.
            if len(digits) > len(str(2 ** 62)) or int(digits) >= 2 ** 62:
                raise OutOfFragment("int literal beyond the extracted kernel's int range")
            return f"(int {int(digits)})", "int"
        if tok.kind == "string":
            body = tok.text[1:-1]
            if interpolation_holes(body) != []:
                raise OutOfFragment("interpolated word value")
            return f"(word {sexp_str(body)})", "word"
        if tok.text == "(":
            inner = self.parse_expr(scope)
            self.expect(")")
            return inner
        if tok.kind != "name":
            raise OutOfFragment(f"expression starting with {tok.text!r}")
        name = tok.text
        if name in BOOL_WORDS:
            return f"(bool {BOOL_WORDS[name]})", "bool"
        if self.passed_on:
            # The moved loan only ends after the statement, so a name read
            # after the moving call would see it still live: V4 has already
            # moved it there. Literals are harmless.
            raise OutOfFragment("name used after a call passed on a lend mut loan in the same statement")
        if name == "process" and self.at("::") and self.at("args_count", 1) \
                and self.at("(", 2) and self.at(")", 3):
            self.i += 4
            return "(int 1)", "int"
        if self.at("::"):
            raise OutOfFragment(f"path call {name}::...")
        if name in self.shapes and self.at("{"):
            return self.parse_shape_literal(self.shapes[name], scope)
        if self.at("("):
            return self.parse_call(name, scope)
        if name in STMT_KEYWORDS or name in ("lend", "mut", "some", "nobody", "ok", "err"):
            raise OutOfFragment(f"expression form {name!r}")
        if name not in scope:
            raise OutOfFragment(f"unknown name {name}")
        if self.at("."):
            return self.parse_member(name, scope)
        if is_loan(scope[name]):
            raise OutOfFragment("value use of a loan local")
        return f"(var {scope.k(name)})", scope[name]

    def parse_member(self, name: str, scope: Scope) -> tuple[str, str]:
        self.expect(".")
        member = self.name()
        ty = loan_target(scope[name])
        kname = scope.k(name)
        if self.at("("):
            self.take()
            self.expect(")")
            if member == "length" and ty == "word":
                return f"(len {kname})", "int"
            if member == "clone" and (ty == "word" or ty in self.shapes):
                return f"(call {self.cloner(ty)} (lend {kname}))", ty
            raise OutOfFragment(f"method {member}()")
        if self.at("("):
            raise OutOfFragment("method call")
        shape = self.shape_of(name, scope)
        fty = shape.field_type(member)
        if fty not in ("int", "bool"):
            raise OutOfFragment("read of a Move field (partial move)")
        if self.at("."):
            raise OutOfFragment("nested field path")
        return f"(call {self.getter(shape, member)} (lend {kname}))", fty

    def shape_of(self, name: str, scope: Scope) -> Shape:
        if name not in scope:
            raise OutOfFragment(f"unknown name {name}")
        ty = loan_target(scope[name])
        if ty not in self.shapes:
            raise OutOfFragment(f"field access on {ty}")
        return self.shapes[ty]

    def parse_shape_literal(self, shape: Shape, scope: Scope) -> tuple[str, str]:
        self.expect("{")
        given: dict[str, str] = {}
        order: list[str] = []
        while not self.at("}"):
            fname = self.name()
            self.expect(":")
            expr, ty = self.parse_expr(scope)
            fty = shape.field_type(fname)
            if fty not in KERNEL_TYPES and fty not in self.shapes:
                raise OutOfFragment(f"field type {fty}")
            if self.kernel_type(ty) != self.kernel_type(fty) or fname in given:
                raise OutOfFragment("shape literal field mismatch")
            given[fname] = expr
            order.append(fname)
            if self.at(","):
                self.take()
        self.expect("}")
        if set(given) != {f for f, _ in shape.fields}:
            raise OutOfFragment("shape literal missing fields")
        maker = self.maker(shape, order)
        args = " ".join(f"(val {given[f]})" for f in order)
        return f"(call {maker} {args})", shape.name

    def parse_call(self, name: str, scope: Scope) -> tuple[str, str]:
        if name not in self.sigs:
            raise OutOfFragment(f"call to unknown task {name}")
        sig = self.sigs[name]
        self.expect("(")
        args = []
        passed: list[str] = []
        while not self.at(")"):
            if self.at("lend"):
                self.take()
                kind = "lend"
                if self.at("mut"):
                    self.take()
                    kind = "lendmut"
                target = self.name()
                if target not in scope or self.at(".") or self.at("["):
                    raise OutOfFragment("lend of a non-local place")
                args.append((kind, scope.k(target), loan_target(scope[target])))
            elif self.loan_local(scope) and len(args) < len(sig.params):
                # A loan local passed to a lend parameter lends what it holds.
                source = self.take().text
                passed.append(source)
                mode = sig.params[len(args)][0]
                if mode == "val":
                    raise OutOfFragment("loan local passed by value")
                if loan_mut(scope[source]):
                    # The kernel checks each call on its own, so a second
                    # move in the same statement would slip past it.
                    if scope.k(source) in self.moved:
                        raise OutOfFragment("lend mut loan local passed on twice in one statement")
                    self.moved.append(scope.k(source))
                args.append((mode, scope.k(source), loan_target(scope[source])))
            else:
                expr, ty = self.parse_expr(scope)
                args.append(("val", expr, ty))
            if self.at(","):
                self.take()
        self.expect(")")
        if len(args) != len(sig.params):
            raise OutOfFragment("arity mismatch")
        out = []
        for (kind, item, ty), (mode, _, pty) in zip(args, sig.params):
            if kind != mode:
                raise OutOfFragment("call-site lend marker does not match the parameter")
            if self.kernel_type(ty) != self.kernel_type(pty) or ty != pty:
                raise OutOfFragment("argument type mismatch")
            out.append(f"({kind} {item})")
        if any(loan_mut(scope[source]) for source in passed):
            self.passed_on = True
        ret = sig.ret or "int"
        return f"(call {name}{' ' if out else ''}{' '.join(out)})", ret

    # ---- synthetic tasks ------------------------------------------------
    # Name parts are joined with `.`, which no FREAK identifier contains, so
    # A_B { c } and A { B_c } get different helpers.
    def maker(self, shape: Shape, order: list[str]) -> str:
        name = f"{GEN}mk.{shape.name}." + ".".join(order)
        if name not in self.synthetic:
            params = " ".join(f"(val {f} {self.kernel_type(shape.field_type(f))})" for f in order)
            self.synthetic[name] = f"(task {name} ({params}) (skip) (word {sexp_str(shape.name)}) word)"
        return name

    def getter(self, shape: Shape, field: str) -> str:
        name = f"{GEN}get.{shape.name}.{field}"
        if name not in self.synthetic:
            fty = shape.field_type(field)
            dummy = "(int 0)" if fty == "int" else "(bool false)"
            self.synthetic[name] = f"(task {name} ((lend p word)) (skip) {dummy} {fty})"
        return name

    def setter(self, shape: Shape, field: str) -> str:
        name = f"{GEN}set.{shape.name}.{field}"
        if name not in self.synthetic:
            fty = self.kernel_type(shape.field_type(field))
            self.synthetic[name] = f"(task {name} ((lendmut p word) (val v {fty})) (skip) (int 0) int)"
        return name

    @staticmethod
    def read_arg(expr: str) -> str:
        """A word operand of +: a named word is only read, a temporary is passed."""
        named = VAR_RE.fullmatch(expr)
        return f"(lend {named.group(1)})" if named else f"(val {expr})"

    def concat(self, a: str, b: str) -> str:
        modes = [arg[1:arg.index(" ")] for arg in (a, b)]
        name = f"{GEN}concat_" + "_".join(modes)
        if name not in self.synthetic:
            params = " ".join(f"({m} {n} word)" for m, n in zip(modes, "ab"))
            self.synthetic[name] = f"(task {name} ({params}) (skip) (word \"\") word)"
        return name

    def cloner(self, ty: str) -> str:
        name = f"{GEN}clone_{ty}"
        if name not in self.synthetic:
            self.synthetic[name] = f"(task {name} ((lend s word)) (skip) (word {sexp_str(ty)}) word)"
        return name


# ---- loan lifetimes (NLL) ------------------------------------------------
# The kernel keeps a loan local live until an (end r). V4 ends a loan at its
# last use, so the translator inserts the ends from a backward liveness pass
# over the translated task body.

class Word(str):
    """A word literal inside a parsed s-expression (never a name)."""


def parse_sexp(text: str):
    pos = 0

    def item():
        nonlocal pos
        while text[pos].isspace():
            pos += 1
        if text[pos] == "(":
            pos += 1
            out = []
            while True:
                while text[pos].isspace():
                    pos += 1
                if text[pos] == ")":
                    pos += 1
                    return out
                out.append(item())
        if text[pos] == '"':
            match = STRING_RE.match(text, pos)
            pos = match.end()
            return Word(match.group())
        start = pos
        while pos < len(text) and not text[pos].isspace() and text[pos] not in "()":
            pos += 1
        return text[start:pos]

    return item()


def render_sexp(node) -> str:
    if isinstance(node, list):
        return "(" + " ".join(render_sexp(n) for n in node) + ")"
    return str(node)


def uses(node, loans: set[str]) -> set[str]:
    """Loan locals an expression (or argument, or loan) reads."""
    if isinstance(node, Word):
        return set()
    if isinstance(node, str):
        return {node} & loans
    found: set[str] = set()
    items = node[2:] if node and node[0] == "call" else node[1:]
    for n in items:
        found |= uses(n, loans)
    return found


def nll(stmt, loans: set[str], live_out: set[str]):
    """(statement with ends inserted, loans live before it)."""
    tag = stmt[0]
    if tag == "seq":
        live = live_out
        out: list = []
        for item in reversed(stmt[1:]):
            new, live_in = nll(item, loans, live)
            # An if or a nested seq ends its loans itself; a loop keeps the
            # loans it reads live through every pass, so they end after it.
            seen = set() if item[0] in ("if", "seq") else live_in | defined(item)
            out = [new] + [["end", r] for r in sorted(seen - live)] + out
            live = live_in
        return ["seq"] + out, live
    if tag == "if":
        arm1, live1 = nll(stmt[2], loans, live_out)
        arm2, live2 = nll(stmt[3], loans, live_out)
        live_in = uses(stmt[1], loans) | live1 | live2
        return ["if", stmt[1], prepend_ends(arm1, live_in - live1),
                prepend_ends(arm2, live_in - live2)], live_in
    if tag == "while":
        head = uses(stmt[1], loans) | live_out
        while True:
            _, live_body = nll(stmt[2], loans, head)
            grown = head | live_body
            if grown == head:
                break
            head = grown
        body, live_body = nll(stmt[2], loans, head)
        # A loan live at the loop head that the body rebinds before reading
        # is dead from the start of each pass.
        return ["while", stmt[1], prepend_ends(body, head - live_body)], head
    if tag in ("letref", "setref"):
        name, rexpr = stmt[-2], stmt[-1]
        return stmt, (live_out - {name}) | uses(rexpr, loans)
    if tag == "store":
        return stmt, live_out | {stmt[1]} & loans | uses(stmt[2], loans)
    if tag in ("let", "assign", "expr"):
        return stmt, live_out | uses(stmt[-1], loans)
    return stmt, set(live_out)


def defined(stmt) -> set[str]:
    return {stmt[-2]} if stmt[0] in ("letref", "setref") else set()


def prepend_ends(stmt, names: set[str]):
    if not names:
        return stmt
    ends = [["end", r] for r in sorted(names)]
    if stmt[0] == "seq":
        return ["seq"] + ends + stmt[1:]
    if stmt[0] == "skip":
        return ["seq"] + ends
    return ["seq"] + ends + [stmt]


def translate(source: str) -> str:
    """Kernel s-expression for a FREAK program, or OutOfFragment."""
    return Translator(source).translate()


if __name__ == "__main__":
    import sys
    try:
        with open(sys.argv[1], encoding="utf-8") as source_file:
            sys.stdout.write(translate(source_file.read()))
    except OutOfFragment as error:
        print(f"out of fragment: {error}", file=sys.stderr)
        sys.exit(3)
