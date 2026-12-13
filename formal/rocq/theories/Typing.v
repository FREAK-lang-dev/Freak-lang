(* ===================================================================
   Kernel FREAK: the ownership rules (Meiya, in miniature)
   ===================================================================
   A context gives each binding its type, its kind (owned pilot, owned
   fixed pilot, lend parameter, lend mut parameter) and whether it is
   live or has been moved. Typing threads the context left to right, so
   a move in one expression is seen by everything after it.

   The rules, with the bible text they come from:
   - 4.1 "After a move, the original binding is invalid": a moved
     binding cannot be read, lent or moved again ("Shirogane. You gave
     this away."). Copy types never move.
   - fixed pilot and lend bindings cannot be assigned.
   - Only owned bindings can be moved out of; a lend or lend mut
     parameter cannot give away what it does not own.
   - 4.2 "Can have ONLY ONE mutable borrow at a time": in one call, a
     name lent with `lend mut` appears in no other lend of that call.
   - 4.2 "Cannot move while borrowed": every name a call lends is still
     live after all of the call's arguments are evaluated.
   - An if joins its arms: a binding is live afterwards only if it is
     live after both arms. A while body must leave live everything that
     was live before it, and the loop condition may not move. *)

From Coq Require Import String ZArith List Bool Arith.
From FreakKernel Require Import Syntax.
Import ListNotations.

Inductive kind : Type :=
| KOwn (m : mutability)   (* pilot / fixed pilot / by-value parameter *)
| KLend                   (* lend parameter *)
| KLendMut.               (* lend mut parameter *)

Record binding : Type := mkBinding {
  b_ty : ty;
  b_kind : kind;
  b_live : bool
}.

Definition ctx : Type := list (name * binding).

Definition writable (k : kind) : bool :=
  match k with KOwn Mut | KLendMut => true | _ => false end.

Definition movable (k : kind) : bool :=
  match k with KOwn _ => true | _ => false end.

Definition with_live (b : binding) (l : bool) : binding :=
  mkBinding (b_ty b) (b_kind b) l.

Definition set_live_to (l : bool) (G : ctx) (x : name) : ctx :=
  map (fun e => if String.eqb x (fst e) then (fst e, with_live (snd e) l) else e) G.

Definition set_moved := set_live_to false.
Definition set_live := set_live_to true.

Definition live_in (G : ctx) (x : name) : bool :=
  match lookup x G with Some b => b_live b | None => false end.

(* After `if`: the outer bindings, live only where both arms left them live. *)
Definition join (G0 G1 G2 : ctx) : ctx :=
  map (fun e => (fst e, with_live (snd e) (live_in G1 (fst e) && live_in G2 (fst e)))) G0.

(* Gw is G with some bindings given up as moved: same names, types and
   kinds, and a binding live in Gw is live in G. A loop is typed from such
   a loop invariant (TS_While), so a body may leave a binding moved as
   long as no later pass and nothing after the loop reads it before
   reassigning it. This matches what V4's Meiya accepts. *)
Definition ctx_weaker (G Gw : ctx) : Prop :=
  (forall y, lookup y Gw = None -> lookup y G = None) /\
  (forall y b', lookup y Gw = Some b' -> exists b, lookup y G = Some b /\
      b_ty b' = b_ty b /\ b_kind b' = b_kind b /\
      (b_live b' = true -> live_in G y = true)).

(* Everything live in G is still live in G'. *)
Definition ctx_le (G G' : ctx) : Prop :=
  forall x b, lookup x G = Some b -> b_live b = true ->
    exists b', lookup x G' = Some b' /\ b_live b' = true.

(* The names a call lends, tagged true for lend mut. *)
Definition lent : Type := list (bool * name).

Definition lent_ok (G : ctx) (L : lent) : Prop :=
  (forall m x, In (m, x) L -> live_in G x = true) /\
  (forall x, In (true, x) L -> count_occ String.string_dec (map snd L) x = 1).

Inductive ty_expr (P : program) : ctx -> expr -> ty -> ctx -> Prop :=
| T_Int G z : ty_expr P G (EInt z) TInt G
| T_Bool G b : ty_expr P G (EBool b) TBool G
| T_Word G s : ty_expr P G (EWord s) TWord G
| T_Copy G x b :
    lookup x G = Some b -> b_live b = true -> is_copy (b_ty b) = true ->
    ty_expr P G (EVar x) (b_ty b) G
| T_Move G x b :
    lookup x G = Some b -> b_live b = true -> is_copy (b_ty b) = false ->
    movable (b_kind b) = true ->
    ty_expr P G (EVar x) (b_ty b) (set_moved G x)
| T_Len G x b :
    lookup x G = Some b -> b_live b = true -> b_ty b = TWord ->
    ty_expr P G (ELen x) TInt G
| T_Bin G G1 G2 op e1 e2 :
    ty_expr P G e1 TInt G1 -> ty_expr P G1 e2 TInt G2 ->
    ty_expr P G (EBin op e1 e2) (binop_ty op) G2
| T_Call G G' f t a L :
    lookup f P = Some t ->
    ty_args P G a (t_params t) G' L ->
    lent_ok G' L ->
    ty_expr P G (ECall f a) (t_ret_ty t) G'

with ty_args (P : program) : ctx -> args -> list param -> ctx -> lent -> Prop :=
| TA_Nil G : ty_args P G ANil [] G []
| TA_Val G G1 G2 e p ps rest L :
    p_mode p = ByVal ->
    ty_expr P G e (p_ty p) G1 ->
    ty_args P G1 rest ps G2 L ->
    ty_args P G (AVal e rest) (p :: ps) G2 L
| TA_Lend G G2 x b p ps rest L :
    p_mode p = Lend ->
    lookup x G = Some b -> b_ty b = p_ty p ->
    ty_args P G rest ps G2 L ->
    ty_args P G (ALend x rest) (p :: ps) G2 ((false, x) :: L)
| TA_LendMut G G2 x b p ps rest L :
    p_mode p = LendMut ->
    lookup x G = Some b -> b_ty b = p_ty p -> writable (b_kind b) = true ->
    ty_args P G rest ps G2 L ->
    ty_args P G (ALendMut x rest) (p :: ps) G2 ((true, x) :: L).

Inductive ty_stmt (P : program) : ctx -> stmt -> ctx -> Prop :=
| TS_Skip G : ty_stmt P G SSkip G
| TS_Let G G1 m x e t :
    lookup x G = None ->
    ty_expr P G e t G1 ->
    ty_stmt P G (SLet m x e) ((x, mkBinding t (KOwn m) true) :: G1)
| TS_Assign G G1 x e b :
    ty_expr P G e (b_ty b) G1 ->
    lookup x G1 = Some b -> writable (b_kind b) = true ->
    ty_stmt P G (SAssign x e) (set_live G1 x)
| TS_Expr G G1 e t :
    ty_expr P G e t G1 -> ty_stmt P G (SExpr e) G1
| TS_Seq G G1 G2 s1 s2 :
    ty_stmt P G s1 G1 -> ty_stmt P G1 s2 G2 -> ty_stmt P G (SSeq s1 s2) G2
| TS_If G G0 G1 G2 c s1 s2 :
    ty_expr P G c TBool G0 ->
    ty_stmt P G0 s1 G1 -> ty_stmt P G0 s2 G2 ->
    ty_stmt P G (SIf c s1 s2) (join G0 G1 G2)
| TS_While G Gi G1 c body :
    ctx_weaker G Gi ->
    ty_expr P Gi c TBool Gi ->
    ty_stmt P Gi body G1 -> ctx_le Gi G1 ->
    ty_stmt P G (SWhile c body) Gi.

(* A by-value parameter is an owned, writable binding: V4's Meiya lets a
   task reassign `w: word` like a plain `pilot` (found by diffing this
   checker against Meiya, formal/rocq/diff). *)
Definition kind_of_mode (m : mode) : kind :=
  match m with ByVal => KOwn Mut | Lend => KLend | LendMut => KLendMut end.

Definition params_ctx (ps : list param) : ctx :=
  map (fun p => (p_name p, mkBinding (p_ty p) (kind_of_mode (p_mode p)) true)) ps.

Definition task_ok (P : program) (t : task) : Prop :=
  NoDup (map p_name (t_params t)) /\
  exists G1 G2,
    ty_stmt P (params_ctx (t_params t)) (t_body t) G1 /\
    ty_expr P G1 (t_ret t) (t_ret_ty t) G2.

Definition program_ok (P : program) : Prop :=
  forall f t, lookup f P = Some t -> task_ok P t.
