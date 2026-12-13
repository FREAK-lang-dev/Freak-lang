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

Not translated (OutOfFragment): routes, when/check, maybe/result, lists,
maps, arrays, tuples, closures, methods, impls, doctrines, generics,
lifetimes, lend locals, returned loans, break/continue, early returns,
shadowing, uninitialized locals, partial moves out of fields, and every
std call except process::args_count. Those are later slices of the plan in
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
        for mode, pname, ty in sig.params:
            if ty == "void":
                raise OutOfFragment("void parameter")
        scope = {pname: ty for _, pname, ty in sig.params}
        if len(scope) != len(sig.params):
            raise OutOfFragment("duplicate parameter names")
        self.expect("{")
        stmts, ret = self.parse_block_body(scope, outermost=True, sig=sig)
        if ret is None:
            if sig.ret is not None:
                raise OutOfFragment(f"task {sig.name} does not end in give back")
            ret = "(int 0)"
        params = " ".join(f"({m} {p} {self.kernel_type(t)})" for m, p, t in sig.params)
        ret_ty = self.kernel_type(sig.ret) if sig.ret else "int"
        return f"(task {sig.name} ({params}) {stmts} {ret} {ret_ty})"

    # ---- statements ----------------------------------------------------
    def parse_block_body(self, scope: dict[str, str], outermost: bool = False,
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
            stmts.extend(self.parse_stmt(scope))
        self.expect("}")
        return "(seq " + " ".join(stmts) + ")" if stmts else "(skip)", ret

    def nested_block(self, scope: dict[str, str]) -> str:
        self.expect("{")
        body, _ = self.parse_block_body(dict(scope))
        return body

    def fresh(self, stem: str) -> str:
        self.counter += 1
        return f"{GEN}{stem}{self.counter}"

    def parse_stmt(self, scope: dict[str, str]) -> list[str]:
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
            expr, ty = self.parse_expr(scope)
            if ann is not None and self.kernel_type(ann) != self.kernel_type(ty):
                raise OutOfFragment("annotation does not match the initializer")
            if name in scope:
                raise OutOfFragment(f"shadowing of {name}")
            scope[name] = ann or ty
            return [f"(let {mut} {name} {expr})"]
        if self.at("if"):
            return [self.parse_if(scope)]
        if self.at("while"):
            self.take()
            cond, ty = self.parse_expr(scope)
            if ty != "bool":
                raise OutOfFragment("non-bool while condition")
            return [f"(while {cond} {self.nested_block(scope)})"]
        if self.at("repeat"):
            self.take()
            count, ty = self.parse_expr(scope)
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
            expr, ty = self.parse_expr(scope)
            if self.kernel_type(ty) != self.kernel_type(scope[name]):
                raise OutOfFragment("assignment type mismatch")
            if op != "=" and scope[name] == "word":
                if op == "-=" or ty != "word":
                    raise OutOfFragment(f"word {op}")
                # As for word `+`: both sides are read, neither is moved.
                right = self.read_arg(expr)
                expr = f"(call {self.concat('(lend x)', right)} (lend {name}) {right})"
            elif op == "+=":
                if scope[name] != "int":
                    raise OutOfFragment(f"+= on {scope[name]}")
                expr = f"(add (var {name}) {expr})"
            elif op == "-=":
                if scope[name] != "int":
                    raise OutOfFragment(f"-= on {scope[name]}")
                expr = f"(sub (var {name}) {expr})"
            return [f"(assign {name} {expr})"]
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
                expr = f"({kop} (call {getter} (lend {name})) {expr})"
            setter = self.setter(shape, field)
            return [f"(expr (call {setter} (lendmut {name}) (val {expr})))"]
        expr, _ = self.parse_expr(scope)
        return [f"(expr {expr})"]

    def parse_if(self, scope: dict[str, str]) -> str:
        self.expect("if")
        cond, ty = self.parse_expr(scope)
        if ty != "bool":
            raise OutOfFragment("non-bool if condition")
        then = self.nested_block(scope)
        other = "(skip)"
        if self.at("else"):
            self.take()
            other = self.parse_if(dict(scope)) if self.at("if") else self.nested_block(scope)
        return f"(if {cond} {then} {other})"

    def parse_say(self, scope: dict[str, str]) -> list[str]:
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
        expr, ty = self.parse_expr(scope)
        if ty == "word" and re.fullmatch(r"\(var ([A-Za-z_][A-Za-z0-9_]*)\)", expr):
            return [f"(expr (len {expr[5:-1]}))"]
        if ty in ("int", "bool"):
            return [f"(expr {expr})"]
        raise OutOfFragment(f"say of a {ty} expression")

    def read_of(self, name: str, scope: dict[str, str]) -> str:
        if name not in scope:
            raise OutOfFragment(f"unknown name {name}")
        ty = scope[name]
        if ty == "word":
            return f"(expr (len {name}))"
        if ty in ("int", "bool"):
            return f"(expr (var {name}))"
        raise OutOfFragment(f"say of a {ty} value")

    # ---- expressions ---------------------------------------------------
    def parse_expr(self, scope: dict[str, str]) -> tuple[str, str]:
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

    def parse_sum(self, scope: dict[str, str]) -> tuple[str, str]:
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

    def parse_unary(self, scope: dict[str, str]) -> tuple[str, str]:
        if self.at("-"):
            self.take()
            inner, ty = self.parse_unary(scope)
            if ty != "int":
                raise OutOfFragment("negation of non-int")
            return f"(sub (int 0) {inner})", "int"
        if self.at("not") or self.at("!"):
            raise OutOfFragment("not")
        return self.parse_postfix(scope)

    def parse_postfix(self, scope: dict[str, str]) -> tuple[str, str]:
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
        return f"(var {name})", scope[name]

    def parse_member(self, name: str, scope: dict[str, str]) -> tuple[str, str]:
        self.expect(".")
        member = self.name()
        ty = scope[name]
        if self.at("("):
            self.take()
            self.expect(")")
            if member == "length" and ty == "word":
                return f"(len {name})", "int"
            if member == "clone" and (ty == "word" or ty in self.shapes):
                return f"(call {self.cloner(ty)} (lend {name}))", ty
            raise OutOfFragment(f"method {member}()")
        if self.at("("):
            raise OutOfFragment("method call")
        shape = self.shape_of(name, scope)
        fty = shape.field_type(member)
        if fty not in ("int", "bool"):
            raise OutOfFragment("read of a Move field (partial move)")
        if self.at("."):
            raise OutOfFragment("nested field path")
        return f"(call {self.getter(shape, member)} (lend {name}))", fty

    def shape_of(self, name: str, scope: dict[str, str]) -> Shape:
        if name not in scope:
            raise OutOfFragment(f"unknown name {name}")
        ty = scope[name]
        if ty not in self.shapes:
            raise OutOfFragment(f"field access on {ty}")
        return self.shapes[ty]

    def parse_shape_literal(self, shape: Shape, scope: dict[str, str]) -> tuple[str, str]:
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

    def parse_call(self, name: str, scope: dict[str, str]) -> tuple[str, str]:
        if name not in self.sigs:
            raise OutOfFragment(f"call to unknown task {name}")
        sig = self.sigs[name]
        self.expect("(")
        args = []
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
                args.append((kind, target, scope[target]))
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
        named = re.fullmatch(r"\(var ([A-Za-z_][A-Za-z0-9_]*)\)", expr)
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
