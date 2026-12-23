(* kcheck: run the extracted, proven Kernel FREAK checker on one program.

   Input (a file argument, or stdin) is the s-expression form printed by
   tools/fk2kernel.py:

     program := (program TASK...)
     TASK    := (task NAME (PARAM...) STMT EXPR TY)
     PARAM   := (val|lend|lendmut NAME TY)
     TY      := int | bool | word | (ref shared|mut TY)
     STMT    := (skip) | (let mut|fixed NAME EXPR) | (assign NAME EXPR)
              | (expr EXPR) | (seq STMT...) | (if EXPR STMT STMT)
              | (while EXPR STMT) | (letref mut|fixed NAME REXPR)
              | (setref NAME REXPR) | (store NAME EXPR) | (end NAME)
     EXPR    := (int N) | (bool true|false) | (word "S") | (var NAME)
              | (len NAME) | (deref NAME) | (add|sub|lt|eq EXPR EXPR)
              | (call NAME ARG...)
     ARG     := (val EXPR) | (lend NAME) | (lendmut NAME)
     REXPR   := (lend NAME) | (lendmut NAME) | (var NAME)

   Output is one line:  check=accept|reject run=ok|wrong|timeout
   check is Kernel.check_program, which Checker.v proves sound
   (check_program_sound). run is the instrumented interpreter on `main`
   with a fixed fuel budget; kernel_sound says an accepted program never
   ends in wrong. Exit status: 0 on success, 2 on malformed input. *)

(* Extraction renames binop Lt/Eq to Lt0/Eq0 (they clash with the
   comparison type). *)
open Kernel

type sexp = Atom of string | Str of string | List of sexp list

exception Bad of string

let bad fmt = Printf.ksprintf (fun s -> raise (Bad s)) fmt

let tokenize (s : string) : sexp =
  let n = String.length s in
  let pos = ref 0 in
  let rec skip () =
    if !pos < n then
      match s.[!pos] with
      | ' ' | '\t' | '\n' | '\r' -> incr pos; skip ()
      | ';' -> while !pos < n && s.[!pos] <> '\n' do incr pos done; skip ()
      | _ -> ()
  in
  let rec parse () =
    skip ();
    if !pos >= n then bad "unexpected end of input";
    match s.[!pos] with
    | '(' ->
        incr pos;
        let items = ref [] in
        let rec loop () =
          skip ();
          if !pos >= n then bad "unclosed (";
          if s.[!pos] = ')' then incr pos
          else (items := parse () :: !items; loop ())
        in
        loop ();
        List (List.rev !items)
    | ')' -> bad "unexpected ) at %d" !pos
    | '"' ->
        incr pos;
        let b = Buffer.create 16 in
        let rec loop () =
          if !pos >= n then bad "unclosed string";
          let c = s.[!pos] in
          incr pos;
          if c = '"' then ()
          else if c = '\\' && !pos < n then (Buffer.add_char b s.[!pos]; incr pos; loop ())
          else (Buffer.add_char b c; loop ())
        in
        loop ();
        Str (Buffer.contents b)
    | _ ->
        let start = !pos in
        while !pos < n && not (String.contains " \t\n\r()\";" s.[!pos]) do incr pos done;
        Atom (String.sub s start (!pos - start))
  in
  let v = parse () in
  skip ();
  if !pos <> n then bad "trailing input at %d" !pos;
  v

let name = function Atom a -> a | _ -> bad "expected a name"

let rec ty = function
  | Atom "int" -> TInt
  | Atom "bool" -> TBool
  | Atom "word" -> TWord
  | List [Atom "ref"; Atom "shared"; t] -> TRef (false, ty t)
  | List [Atom "ref"; Atom "mut"; t] -> TRef (true, ty t)
  | _ -> bad "expected a type"

let rec expr = function
  | List [Atom "int"; Atom z] ->
      (match int_of_string_opt z with Some v -> EInt v | None -> bad "bad int %s" z)
  | List [Atom "bool"; Atom "true"] -> EBool true
  | List [Atom "bool"; Atom "false"] -> EBool false
  | List [Atom "word"; Str w] -> EWord w
  | List [Atom "var"; x] -> EVar (name x)
  | List [Atom "len"; x] -> ELen (name x)
  | List [Atom "deref"; x] -> EDeref (name x)
  | List [Atom "add"; a; b] -> EBin (Add, expr a, expr b)
  | List [Atom "sub"; a; b] -> EBin (Sub, expr a, expr b)
  | List [Atom "lt"; a; b] -> EBin (Lt0, expr a, expr b)
  | List [Atom "eq"; a; b] -> EBin (Eq0, expr a, expr b)
  | List (Atom "call" :: f :: rest) -> ECall (name f, args rest)
  | _ -> bad "malformed expression"

and args = function
  | [] -> ANil
  | List [Atom "val"; e] :: rest -> AVal (expr e, args rest)
  | List [Atom "lend"; x] :: rest -> ALend (name x, args rest)
  | List [Atom "lendmut"; x] :: rest -> ALendMut (name x, args rest)
  | _ -> bad "malformed argument"

let rexpr = function
  | List [Atom "lend"; y] -> RLend (name y)
  | List [Atom "lendmut"; y] -> RLendMut (name y)
  | List [Atom "var"; y] -> RVar (name y)
  | _ -> bad "malformed loan"

let rec stmt = function
  | List [Atom "skip"] -> SSkip
  | List [Atom "let"; Atom "mut"; x; e] -> SLet (Mut, name x, expr e)
  | List [Atom "let"; Atom "fixed"; x; e] -> SLet (Fixed, name x, expr e)
  | List [Atom "assign"; x; e] -> SAssign (name x, expr e)
  | List [Atom "expr"; e] -> SExpr (expr e)
  | List (Atom "seq" :: ss) ->
      (match List.rev ss with
       | [] -> SSkip
       | last :: before ->
           List.fold_left (fun acc s -> SSeq (stmt s, acc)) (stmt last) before)
  | List [Atom "if"; c; a; b] -> SIf (expr c, stmt a, stmt b)
  | List [Atom "while"; c; b] -> SWhile (expr c, stmt b)
  | List [Atom "letref"; Atom "mut"; x; r] -> SLetRef (Mut, name x, rexpr r)
  | List [Atom "letref"; Atom "fixed"; x; r] -> SLetRef (Fixed, name x, rexpr r)
  | List [Atom "setref"; x; r] -> SSetRef (name x, rexpr r)
  | List [Atom "store"; x; e] -> SStore (name x, expr e)
  | List [Atom "end"; x] -> SEnd (name x)
  | _ -> bad "malformed statement"

let param = function
  | List [Atom "val"; x; t] -> { p_mode = ByVal; p_name = name x; p_ty = ty t }
  | List [Atom "lend"; x; t] -> { p_mode = Lend; p_name = name x; p_ty = ty t }
  | List [Atom "lendmut"; x; t] -> { p_mode = LendMut; p_name = name x; p_ty = ty t }
  | _ -> bad "malformed parameter"

let task = function
  | List [Atom "task"; f; List ps; body; ret; rt] ->
      (name f, { t_params = List.map param ps; t_body = stmt body;
                 t_ret = expr ret; t_ret_ty = ty rt })
  | _ -> bad "malformed task"

let program = function
  | List (Atom "program" :: ts) -> List.map task ts
  | _ -> bad "expected (program ...)"

let rec nat_of_int k = if k <= 0 then O else S (nat_of_int (k - 1))

let fuel = 20000

let () =
  let text =
    if Array.length Sys.argv > 1 then In_channel.with_open_bin Sys.argv.(1) In_channel.input_all
    else In_channel.input_all stdin
  in
  match program (tokenize text) with
  | exception Bad msg -> prerr_endline ("kcheck: " ^ msg); exit 2
  | p ->
      let verdict = if check_program p then "accept" else "reject" in
      let outcome =
        match run (nat_of_int fuel) p with
        | Ok _ -> "ok"
        | Wrong -> "wrong"
        | Timeout -> "timeout"
      in
      Printf.printf "check=%s run=%s\n" verdict outcome
