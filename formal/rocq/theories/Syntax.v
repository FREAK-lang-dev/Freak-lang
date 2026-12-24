(* ===================================================================
   Kernel FREAK: syntax
   ===================================================================
   The part of FREAK V4 that ownership is about (bible section 4),
   with everything else stripped out.

   - Types: int and bool are Copy, word is Move (bible 4.1).
   - Bindings: pilot (mutable), fixed pilot (immutable).
   - Tasks take parameters by value, by lend, or by lend mut, the shape
     of V4's `lend p: T` parameter contracts.
   - Locals can hold loans (slice 3): `pilot r = lend a`,
     `pilot mut r = lend mut a`, rebinding `r = lend mut b`, reads and
     writes through `r`, and passing `r` on to a lend parameter. A loan
     is a value of type `lend T` / `lend mut T` that points at a slot;
     loans of loans are not part of the kernel, and tasks take and
     return no loans yet (returned loans are a later slice). *)

From Coq Require Import String ZArith List.
Import ListNotations.

Definition name := string.

(* TRef m t: a loan of a t, `lend mut` when m is true. *)
Inductive ty : Type := TInt | TBool | TWord | TRef (m : bool) (t : ty).

Definition is_ref (t : ty) : bool := match t with TRef _ _ => true | _ => false end.

Definition ty_eq_dec (a b : ty) : {a = b} + {a <> b}.
Proof. decide equality. apply Bool.bool_dec. Defined.

Definition ty_eqb (a b : ty) : bool := if ty_eq_dec a b then true else false.

(* bible 4.1: "Primitives are copied, not moved (they implement Copy)".
   A shared loan copies; a `lend mut` loan moves (bible 4.2: only one
   mutable borrow at a time). *)
Definition is_copy (t : ty) : bool :=
  match t with TWord => false | TRef m _ => negb m | _ => true end.

Inductive val : Type :=
| VInt (z : Z)
| VBool (b : bool)
| VWord (s : string)
| VRef (m : bool) (t : ty) (l : nat).  (* a loan of the t in slot l *)

Definition val_ty (v : val) : ty :=
  match v with VInt _ => TInt | VBool _ => TBool | VWord _ => TWord
             | VRef m t _ => TRef m t end.

(* `pilot` vs `fixed pilot`. *)
Inductive mutability : Type := Mut | Fixed.

(* Parameter passing modes: `x: T`, `lend x: T`, `lend mut x: T`. *)
Inductive mode : Type := ByVal | Lend | LendMut.

Inductive binop : Type := Add | Sub | Lt | Eq.

Definition binop_ty (op : binop) : ty :=
  match op with Add | Sub => TInt | Lt | Eq => TBool end.

Inductive expr : Type :=
| EInt (z : Z)
| EBool (b : bool)
| EWord (s : string)
| EVar (x : name)                   (* copies a Copy value, moves a Move value *)
| ELen (x : name)                   (* x.length: reads a word without moving it,
                                       also through a loan of a word *)
| EDeref (x : name)                 (* read a Copy value through the loan in x *)
| EBin (op : binop) (e1 e2 : expr)  (* int arithmetic and comparison *)
| ECall (f : name) (a : args)       (* f(a1, ..., an) *)
with args : Type :=
| ANil
| AVal (e : expr) (rest : args)         (* plain argument: copy or move *)
| ALend (x : name) (rest : args)        (* lend x *)
| ALendMut (x : name) (rest : args).    (* lend mut x *)

(* The right-hand sides that make a loan. *)
Inductive rexpr : Type :=
| RLend (y : name)       (* lend y *)
| RLendMut (y : name)    (* lend mut y *)
| RVar (y : name).       (* the loan held in y: copied if shared, moved if mut *)

Inductive stmt : Type :=
| SSkip
| SLet (m : mutability) (x : name) (e : expr)  (* pilot x = e / fixed pilot x = e *)
| SAssign (x : name) (e : expr)                (* x = e *)
| SExpr (e : expr)                             (* a call for its effect *)
| SSeq (s1 s2 : stmt)
| SIf (c : expr) (s1 s2 : stmt)                (* if c { s1 } else { s2 } *)
| SWhile (c : expr) (body : stmt)              (* while c { body } *)
| SLetRef (m : mutability) (x : name) (r : rexpr)  (* pilot r = lend a, ... *)
| SSetRef (x : name) (r : rexpr)               (* r = lend b: the old loan ends *)
| SStore (x : name) (e : expr)                 (* write e through the lend mut in x *)
| SEnd (x : name).                             (* x's life ends here (last use) *)

Record param : Type := mkParam {
  p_mode : mode;
  p_name : name;
  p_ty : ty
}.

(* task f(params) -> ret_ty { body; give back ret } *)
Record task : Type := mkTask {
  t_params : list param;
  t_body : stmt;
  t_ret : expr;
  t_ret_ty : ty
}.

Definition program := list (name * task).

Fixpoint lookup {A : Type} (x : name) (l : list (name * A)) : option A :=
  match l with
  | [] => None
  | (y, a) :: r => if String.eqb x y then Some a else lookup x r
  end.
