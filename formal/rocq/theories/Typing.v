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
     was live before it, and the loop condition may not move.

   Loans held in locals (slice 3). A local of type `lend T` or
   `lend mut T` remembers the names it may borrow from (its sources):
   - 4.2 "Can have ONLY ONE mutable borrow at a time": `lend mut a`
     needs no live loan of a; `lend a` needs no live `lend mut` of a.
   - 4.2 "Cannot move while borrowed": a, while a live loan borrows it,
     cannot be moved, assigned or ended; while a live `lend mut`
     borrows it, it cannot be read or lent either.
   - A loan ends with the block that declared its source (issue #324):
     after an if, a loan that may borrow a name declared inside an arm
     is dead. A loop invariant keeps every source a later pass may
     still see, so a write in the next pass meets the loans of the pass
     before (the review's loop rewrite hole).
   - A `lend mut` loan moves when copied (`pilot mut p = q`); a shared
     loan copies. Rebinding `r = lend b` ends r's old loan.
   - `SEnd x` ends a binding at its last use, which is how a loan stops
     holding its source before the end of its block (Meiya's loans end
     at their last use; the translator places the SEnd). *)

From Coq Require Import String ZArith List Bool Arith.
From FreakKernel Require Import Syntax.
Import ListNotations.

Inductive kind : Type :=
| KOwn (m : mutability)   (* pilot / fixed pilot / by-value parameter *)
| KLend                   (* lend parameter *)
| KLendMut                (* lend mut parameter *)
| KRef (m : mutability) (srcs : list name).
                          (* a local holding a loan; srcs = what it may borrow *)

Record binding : Type := mkBinding {
  b_ty : ty;
  b_kind : kind;
  b_live : bool
}.

Definition ctx : Type := list (name * binding).

Definition writable (k : kind) : bool :=
  match k with KOwn Mut | KLendMut | KRef Mut _ => true | _ => false end.

Definition movable (k : kind) : bool :=
  match k with KOwn _ | KRef _ _ => true | _ => false end.

Definition srcs_of (k : kind) : list name :=
  match k with KRef _ Sr => Sr | _ => [] end.

(* The same kind with other sources (only a loan's sources can change). *)
Definition rekind (k : kind) (Sr : list name) : kind :=
  match k with KRef m _ => KRef m Sr | _ => k end.

Definition in_names (x : name) (Sr : list name) : bool := existsb (String.eqb x) Sr.

Definition ref_mut (t : ty) : bool := match t with TRef m _ => m | _ => false end.

Definition with_live (b : binding) (l : bool) : binding :=
  mkBinding (b_ty b) (b_kind b) l.

Definition set_live_to (l : bool) (G : ctx) (x : name) : ctx :=
  map (fun e => if String.eqb x (fst e) then (fst e, with_live (snd e) l) else e) G.

Definition set_moved := set_live_to false.
Definition set_live := set_live_to true.

Definition live_in (G : ctx) (x : name) : bool :=
  match lookup x G with Some b => b_live b | None => false end.

Definition in_dom (G : ctx) (x : name) : bool :=
  match lookup x G with Some _ => true | None => false end.

Definition srcs_in (G : ctx) (x : name) : list name :=
  match lookup x G with Some b => srcs_of (b_kind b) | None => [] end.

(* Is x borrowed by a live loan in G (by a live `lend mut`, if mut_only)? *)
Definition loans_on (G : ctx) (x : name) (mut_only : bool) : bool :=
  existsb (fun e : name * binding =>
             b_live (snd e) && in_names x (srcs_of (b_kind (snd e))) &&
             (negb mut_only || ref_mut (b_ty (snd e)))) G.

(* After `if`: the outer bindings, live only where both arms left them
   live. A loan may borrow what either arm left it borrowing, and it is
   dead if any of that was declared inside an arm (it died with it). *)
(* S1 then the names of S2 not already in S1: repeated joins of the same
   sources keep the list the same length instead of doubling it. *)
Definition union_names (S1 S2 : list name) : list name :=
  S1 ++ filter (fun y => negb (in_names y S1)) S2.

Definition join_binding (G0 G1 G2 : ctx) (x : name) (b : binding) : binding :=
  let Sr := union_names (srcs_in G1 x) (srcs_in G2 x) in
  mkBinding (b_ty b) (rekind (b_kind b) Sr)
    (live_in G1 x && live_in G2 x && forallb (in_dom G0) Sr).

Definition join (G0 G1 G2 : ctx) : ctx :=
  map (fun e : name * binding => (fst e, join_binding G0 G1 G2 (fst e) (snd e))) G0.

(* Rebinding a loan local: new sources, live again. *)
Definition set_ref (G : ctx) (x : name) (Sr : list name) : ctx :=
  map (fun e : name * binding =>
         if String.eqb x (fst e)
         then (fst e, mkBinding (b_ty (snd e)) (rekind (b_kind (snd e)) Sr) true)
         else e) G.

(* Gw is G with some bindings given up as moved: same names, types and
   kinds, and a binding live in Gw is live in G. A loop is typed from such
   a loop invariant (TS_While), so a body may leave a binding moved as
   long as no later pass and nothing after the loop reads it before
   reassigning it. This matches what V4's Meiya accepts. *)
Definition ctx_weaker (G Gw : ctx) : Prop :=
  (forall y, lookup y Gw = None -> lookup y G = None) /\
  (forall y b', lookup y Gw = Some b' -> exists b, lookup y G = Some b /\
      b_ty b' = b_ty b /\ rekind (b_kind b') [] = rekind (b_kind b) [] /\
      (b_live b' = true -> b_live b = true /\
         incl (srcs_of (b_kind b)) (srcs_of (b_kind b')))).

(* Everything live in G is still live in G', a loan borrows nothing G
   did not already allow, and a live loan of G borrows only names of G
   (so nothing a loop pass declares). *)
Definition ctx_le (G G' : ctx) : Prop :=
  forall x b, lookup x G = Some b -> b_live b = true ->
    (exists b', lookup x G' = Some b' /\ b_live b' = true /\
       incl (srcs_of (b_kind b')) (srcs_of (b_kind b))) /\
    (forall y, In y (srcs_of (b_kind b)) -> in_dom G y = true).

(* The names a call lends, tagged true for lend mut. *)
Definition lent : Type := list (bool * name).

(* What lending x reaches: x itself, or the sources of the loan in x. *)
Definition roots (G : ctx) (x : name) : list name :=
  match lookup x G with
  | Some b => if is_ref (b_ty b) then srcs_of (b_kind b) else [x]
  | None => [x]
  end.

(* How many of a call's lends reach y. *)
Definition uses (G : ctx) (L : lent) (y : name) : nat :=
  length (filter (fun e : bool * name => in_names y (roots G (snd e))) L).

Definition lent_ok (G : ctx) (L : lent) : Prop :=
  (forall m x, In (m, x) L -> live_in G x = true) /\
  (forall x y, In (true, x) L -> In y (roots G x) -> uses G L y = 1).

Inductive ty_expr (P : program) : ctx -> expr -> ty -> ctx -> Prop :=
| T_Int G z : ty_expr P G (EInt z) TInt G
| T_Bool G b : ty_expr P G (EBool b) TBool G
| T_Word G s : ty_expr P G (EWord s) TWord G
| T_Copy G x b :
    lookup x G = Some b -> b_live b = true -> is_copy (b_ty b) = true ->
    is_ref (b_ty b) = false -> loans_on G x true = false ->
    ty_expr P G (EVar x) (b_ty b) G
| T_Move G x b :
    lookup x G = Some b -> b_live b = true -> is_copy (b_ty b) = false ->
    is_ref (b_ty b) = false -> movable (b_kind b) = true -> loans_on G x false = false ->
    ty_expr P G (EVar x) (b_ty b) (set_moved G x)
| T_Len G x b :
    lookup x G = Some b -> b_live b = true -> b_ty b = TWord ->
    loans_on G x true = false ->
    ty_expr P G (ELen x) TInt G
| T_LenRef G x b m :
    lookup x G = Some b -> b_live b = true -> b_ty b = TRef m TWord ->
    ty_expr P G (ELen x) TInt G
| T_Deref G x b m t :
    lookup x G = Some b -> b_live b = true -> b_ty b = TRef m t ->
    is_copy t = true -> is_ref t = false ->
    ty_expr P G (EDeref x) t G
| T_Bin G G1 G2 op e1 e2 :
    ty_expr P G e1 TInt G1 -> ty_expr P G1 e2 TInt G2 ->
    ty_expr P G (EBin op e1 e2) (binop_ty op) G2
| T_Call G G' f t a L :
    lookup f P = Some t -> is_ref (t_ret_ty t) = false ->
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
    lookup x G = Some b -> b_ty b = p_ty p -> is_ref (b_ty b) = false ->
    loans_on G x true = false ->
    ty_args P G rest ps G2 L ->
    ty_args P G (ALend x rest) (p :: ps) G2 ((false, x) :: L)
| TA_LendRef G G2 x b m p ps rest L :
    p_mode p = Lend ->
    lookup x G = Some b -> b_live b = true -> b_ty b = TRef m (p_ty p) ->
    ty_args P G rest ps G2 L ->
    ty_args P G (ALend x rest) (p :: ps) G2 ((false, x) :: L)
| TA_LendMut G G2 x b p ps rest L :
    p_mode p = LendMut ->
    lookup x G = Some b -> b_ty b = p_ty p -> is_ref (b_ty b) = false ->
    writable (b_kind b) = true -> loans_on G x false = false ->
    ty_args P G rest ps G2 L ->
    ty_args P G (ALendMut x rest) (p :: ps) G2 ((true, x) :: L)
| TA_LendMutRef G G2 x b p ps rest L :
    p_mode p = LendMut ->
    lookup x G = Some b -> b_live b = true -> b_ty b = TRef true (p_ty p) ->
    ty_args P G rest ps G2 L ->
    ty_args P G (ALendMut x rest) (p :: ps) G2 ((true, x) :: L).

(* Making a loan: its type, its sources, and the context after. *)
Inductive ty_rexpr : ctx -> rexpr -> ty -> list name -> ctx -> Prop :=
| TR_Lend G y b :
    lookup y G = Some b -> b_live b = true -> is_ref (b_ty b) = false ->
    loans_on G y true = false ->
    ty_rexpr G (RLend y) (TRef false (b_ty b)) [y] G
| TR_LendMut G y b :
    lookup y G = Some b -> b_live b = true -> is_ref (b_ty b) = false ->
    writable (b_kind b) = true -> loans_on G y false = false ->
    ty_rexpr G (RLendMut y) (TRef true (b_ty b)) [y] G
| TR_Copy G y b m t Sr :
    lookup y G = Some b -> b_live b = true -> b_ty b = TRef false t ->
    b_kind b = KRef m Sr ->
    ty_rexpr G (RVar y) (TRef false t) Sr G
| TR_Move G y b m t Sr :
    lookup y G = Some b -> b_live b = true -> b_ty b = TRef true t ->
    b_kind b = KRef m Sr -> loans_on G y false = false ->
    ty_rexpr G (RVar y) (TRef true t) Sr (set_moved G y).

Inductive ty_stmt (P : program) : ctx -> stmt -> ctx -> Prop :=
| TS_Skip G : ty_stmt P G SSkip G
| TS_Let G G1 m x e t :
    lookup x G = None ->
    ty_expr P G e t G1 ->
    ty_stmt P G (SLet m x e) ((x, mkBinding t (KOwn m) true) :: G1)
| TS_Assign G G1 x e b :
    ty_expr P G e (b_ty b) G1 ->
    lookup x G1 = Some b -> writable (b_kind b) = true ->
    loans_on G1 x false = false ->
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
    ty_stmt P G (SWhile c body) Gi
| TS_LetRef G G1 m x r t Sr :
    lookup x G = None ->
    ty_rexpr G r t Sr G1 ->
    ty_stmt P G (SLetRef m x r) ((x, mkBinding t (KRef m Sr) true) :: G1)
| TS_SetRef G G1 x r t Sr b Sr0 :
    ty_rexpr G r t Sr G1 ->
    lookup x G1 = Some b -> b_ty b = t -> b_kind b = KRef Mut Sr0 ->
    ty_stmt P G (SSetRef x r) (set_ref G1 x Sr)
| TS_Store G G1 x e b t :
    ty_expr P G e t G1 ->
    lookup x G1 = Some b -> b_live b = true -> b_ty b = TRef true t ->
    ty_stmt P G (SStore x e) G1
| TS_End G x b :
    lookup x G = Some b -> movable (b_kind b) = true -> loans_on G x false = false ->
    ty_stmt P G (SEnd x) (set_moved G x).

(* A by-value parameter is an owned, writable binding: V4's Meiya lets a
   task reassign `w: word` like a plain `pilot` (found by diffing this
   checker against Meiya, formal/rocq/diff). *)
Definition kind_of_mode (m : mode) : kind :=
  match m with ByVal => KOwn Mut | Lend => KLend | LendMut => KLendMut end.

Definition params_ctx (ps : list param) : ctx :=
  map (fun p => (p_name p, mkBinding (p_ty p) (kind_of_mode (p_mode p)) true)) ps.

Definition task_ok (P : program) (t : task) : Prop :=
  NoDup (map p_name (t_params t)) /\
  forallb (fun p => negb (is_ref (p_ty p))) (t_params t) = true /\
  exists G1 G2,
    ty_stmt P (params_ctx (t_params t)) (t_body t) G1 /\
    ty_expr P G1 (t_ret t) (t_ret_ty t) G2.

Definition program_ok (P : program) : Prop :=
  forall f t, lookup f P = Some t -> task_ok P t.
