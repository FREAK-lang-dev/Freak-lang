(* ===================================================================
   Kernel FREAK: a checker you can run
   ===================================================================
   [check_program] decides the ownership rules for a whole program.
   [check_program_sound] proves that whatever it accepts passes the
   rules in Typing.v, so by [kernel_sound] it never goes wrong. This is
   the reference checker that later slices extract to OCaml and run
   against Meiya on tests/v4_safety. *)

From Coq Require Import String ZArith List Bool Arith Lia.
From FreakKernel Require Import Syntax Semantics Typing Soundness.
Import ListNotations.

Definition incl_b (l1 l2 : list name) : bool := forallb (fun y => in_names y l2) l1.

Definition lent_okb (G : ctx) (L : lent) : bool :=
  forallb (fun e : bool * name => live_in G (snd e)) L &&
  forallb (fun e : bool * name =>
             if fst e then forallb (fun y => Nat.eqb (uses G L y) 1) (roots G (snd e))
             else true) L.

Fixpoint check_expr (P : program) (G : ctx) (e : expr) : option (ty * ctx) :=
  match e with
  | EInt _ => Some (TInt, G)
  | EBool _ => Some (TBool, G)
  | EWord _ => Some (TWord, G)
  | EVar x =>
      match lookup x G with
      | Some b =>
          if b_live b && negb (is_ref (b_ty b)) then
            if is_copy (b_ty b) then
              if loans_on G x true then None else Some (b_ty b, G)
            else if movable (b_kind b) && negb (loans_on G x false)
            then Some (b_ty b, set_moved G x)
            else None
          else None
      | None => None
      end
  | ELen x =>
      match lookup x G with
      | Some b =>
          if b_live b then
            match b_ty b with
            | TWord => if loans_on G x true then None else Some (TInt, G)
            | TRef _ TWord => Some (TInt, G)
            | _ => None
            end
          else None
      | None => None
      end
  | EDeref x =>
      match lookup x G with
      | Some b =>
          if b_live b then
            match b_ty b with
            | TRef _ t => if is_copy t && negb (is_ref t) then Some (t, G) else None
            | _ => None
            end
          else None
      | None => None
      end
  | EBin op e1 e2 =>
      match check_expr P G e1 with
      | Some (TInt, G1) =>
          match check_expr P G1 e2 with
          | Some (TInt, G2) => Some (binop_ty op, G2)
          | _ => None
          end
      | _ => None
      end
  | ECall f a =>
      match lookup f P with
      | Some t =>
          if is_ref (t_ret_ty t) then None else
          match check_args P G a (t_params t) with
          | Some (G', L) => if lent_okb G' L then Some (t_ret_ty t, G') else None
          | None => None
          end
      | None => None
      end
  end

with check_args (P : program) (G : ctx) (a : args) (ps : list param)
  : option (ctx * lent) :=
  match a, ps with
  | ANil, [] => Some (G, [])
  | AVal e rest, p :: ps' =>
      match p_mode p with
      | ByVal =>
          match check_expr P G e with
          | Some (t, G1) => if ty_eqb t (p_ty p) then check_args P G1 rest ps' else None
          | None => None
          end
      | _ => None
      end
  | ALend x rest, p :: ps' =>
      match p_mode p, lookup x G with
      | Lend, Some b =>
          if match b_ty b with
             | TRef _ t => b_live b && ty_eqb t (p_ty p)
             | t => ty_eqb t (p_ty p) && negb (loans_on G x true)
             end then
            match check_args P G rest ps' with
            | Some (G2, L) => Some (G2, (false, x) :: L)
            | None => None
            end
          else None
      | _, _ => None
      end
  | ALendMut x rest, p :: ps' =>
      match p_mode p, lookup x G with
      | LendMut, Some b =>
          if match b_ty b with
             | TRef m t => m && b_live b && ty_eqb t (p_ty p)
             | t => ty_eqb t (p_ty p) && writable (b_kind b) && negb (loans_on G x false)
             end then
            match check_args P G rest ps' with
            | Some (G2, L) => Some (G2, (true, x) :: L)
            | None => None
            end
          else None
      | _, _ => None
      end
  | _, _ => None
  end.

(* Making a loan: its type, what it borrows, and the context after. *)
Definition check_rexpr (G : ctx) (r : rexpr) : option (ty * list name * ctx) :=
  match r with
  | RLend y =>
      match lookup y G with
      | Some b =>
          if b_live b && negb (is_ref (b_ty b)) && negb (loans_on G y true)
          then Some (TRef false (b_ty b), [y], G) else None
      | None => None
      end
  | RLendMut y =>
      match lookup y G with
      | Some b =>
          if b_live b && negb (is_ref (b_ty b)) && writable (b_kind b) &&
             negb (loans_on G y false)
          then Some (TRef true (b_ty b), [y], G) else None
      | None => None
      end
  | RVar y =>
      match lookup y G with
      | Some b =>
          if b_live b then
            match b_ty b, b_kind b with
            | TRef false t, KRef _ Sr => Some (TRef false t, Sr, G)
            | TRef true t, KRef _ Sr =>
                if loans_on G y false then None else Some (TRef true t, Sr, set_moved G y)
            | _, _ => None
            end
          else None
      | None => None
      end
  end.

Definition mutability_eq_dec (a b : mutability) : {a = b} + {a <> b}.
Proof. decide equality. Defined.

Definition kind_eq_dec (a b : kind) : {a = b} + {a <> b}.
Proof.
  decide equality; try apply mutability_eq_dec. apply (list_eq_dec String.string_dec).
Defined.

Definition binding_eq_dec (a b : binding) : {a = b} + {a <> b}.
Proof. decide equality; [apply Bool.bool_dec|apply kind_eq_dec|apply ty_eq_dec]. Defined.

Definition ctx_eq_dec (a b : ctx) : {a = b} + {a <> b}.
Proof.
  apply list_eq_dec. intros [x1 b1] [x2 b2].
  destruct (String.string_dec x1 x2), (binding_eq_dec b1 b2); subst; auto;
    right; congruence.
Defined.

Definition ctx_leb (G G' : ctx) : bool :=
  forallb (fun e : name * binding =>
             if b_live (snd e) then
               live_in G' (fst e) && incl_b (srcs_in G' (fst e)) (srcs_of (b_kind (snd e))) &&
               forallb (in_dom G) (srcs_of (b_kind (snd e)))
             else true) G.

(* Loop invariants. Start from the context before the loop; while the
   body does not leave the invariant's live bindings live (with no new
   sources for its loans), give up (mark moved) the bindings it did not
   leave live, let each loan also borrow what the body made it borrow,
   and try again. A loan that the body pointed at a name the loop
   declares is given up. Each failed try gives up a binding or adds a
   source, so the fuel below always suffices. Soundness does not depend
   on the search: the checker re-checks the invariant it returns. *)
Definition widen (Sr S1 : list name) : list name :=
  Sr ++ filter (fun y => negb (in_names y Sr)) S1.

Definition ctx_meet (Gi G1 : ctx) : ctx :=
  map (fun e : name * binding =>
         let b := snd e in
         let S1 := srcs_in G1 (fst e) in
         (fst e, mkBinding (b_ty b) (rekind (b_kind b) (widen (srcs_of (b_kind b)) S1))
                   (b_live b && live_in G1 (fst e) && forallb (in_dom Gi) S1))) Gi.

Fixpoint loop_search (k : nat) (P : program) (c : expr) (f : ctx -> option ctx)
    (Gi : ctx) : option ctx :=
  match k with
  | O => None
  | S k' =>
      match check_expr P Gi c with
      | Some (TBool, G') =>
          if ctx_eq_dec G' Gi then
            match f Gi with
            | Some G1 => if ctx_leb Gi G1 then Some Gi
                         else loop_search k' P c f (ctx_meet Gi G1)
            | None => None
            end
          else None
      | _ => None
      end
  end.

(* Keep `simpl` from unrolling the search in proofs about check_stmt. *)
Arguments loop_search : simpl never.

Definition ctx_weakerb (G Gw : ctx) : bool :=
  forallb (fun e : name * binding =>
             match lookup (fst e) Gw with Some _ => true | None => false end) G &&
  forallb (fun e : name * binding =>
             match lookup (fst e) G with
             | Some b => ty_eqb (b_ty (snd e)) (b_ty b) &&
                         (if kind_eq_dec (rekind (b_kind (snd e)) []) (rekind (b_kind b) [])
                          then true else false) &&
                         (negb (b_live (snd e)) ||
                          (b_live b && incl_b (srcs_of (b_kind b)) (srcs_of (b_kind (snd e)))))
             | None => false
             end) Gw.

Fixpoint check_stmt (P : program) (G : ctx) (s : stmt) : option ctx :=
  match s with
  | SSkip => Some G
  | SLet m x e =>
      match lookup x G with
      | Some _ => None
      | None =>
          match check_expr P G e with
          | Some (t, G1) => Some ((x, mkBinding t (KOwn m) true) :: G1)
          | None => None
          end
      end
  | SAssign x e =>
      match check_expr P G e with
      | Some (t, G1) =>
          match lookup x G1 with
          | Some b => if ty_eqb t (b_ty b) && writable (b_kind b) && negb (loans_on G1 x false)
                      then Some (set_live G1 x) else None
          | None => None
          end
      | None => None
      end
  | SExpr e =>
      match check_expr P G e with
      | Some (_, G1) => Some G1
      | None => None
      end
  | SSeq s1 s2 =>
      match check_stmt P G s1 with
      | Some G1 => check_stmt P G1 s2
      | None => None
      end
  | SIf c s1 s2 =>
      match check_expr P G c with
      | Some (TBool, G0) =>
          match check_stmt P G0 s1, check_stmt P G0 s2 with
          | Some G1, Some G2 => Some (join G0 G1 G2)
          | _, _ => None
          end
      | _ => None
      end
  | SWhile c body =>
      match loop_search (S (length G * S (length G))) P c
              (fun Gi => check_stmt P Gi body) G with
      | Some Gi => if ctx_weakerb G Gi then Some Gi else None
      | None => None
      end
  | SLetRef m x r =>
      match lookup x G with
      | Some _ => None
      | None =>
          match check_rexpr G r with
          | Some (t, Sr, G1) => Some ((x, mkBinding t (KRef m Sr) true) :: G1)
          | None => None
          end
      end
  | SSetRef x r =>
      match check_rexpr G r with
      | Some (t, Sr, G1) =>
          match lookup x G1 with
          | Some b =>
              match b_kind b with
              | KRef Mut _ => if ty_eqb (b_ty b) t then Some (set_ref G1 x Sr) else None
              | _ => None
              end
          | None => None
          end
      | None => None
      end
  | SStore x e =>
      match check_expr P G e with
      | Some (t, G1) =>
          match lookup x G1 with
          | Some b => if b_live b && ty_eqb (b_ty b) (TRef true t) then Some G1 else None
          | None => None
          end
      | None => None
      end
  | SEnd x =>
      match lookup x G with
      | Some b => if movable (b_kind b) && negb (loans_on G x false)
                  then Some (set_moved G x) else None
      | None => None
      end
  end.

Fixpoint nodupb (l : list name) : bool :=
  match l with
  | [] => true
  | x :: r => negb (existsb (String.eqb x) r) && nodupb r
  end.

Definition check_task (P : program) (t : task) : bool :=
  nodupb (map p_name (t_params t)) &&
  forallb (fun p => negb (is_ref (p_ty p))) (t_params t) &&
  match check_stmt P (params_ctx (t_params t)) (t_body t) with
  | Some G1 =>
      match check_expr P G1 (t_ret t) with
      | Some (rt, _) => ty_eqb rt (t_ret_ty t)
      | None => false
      end
  | None => false
  end.

Definition check_program (P : program) : bool :=
  forallb (fun ft => check_task P (snd ft)) P.

(* ------------------------------------------------------------------ *)
(* The checker agrees with the rules                                   *)
(* ------------------------------------------------------------------ *)

Lemma ty_eqb_eq a b : ty_eqb a b = true -> a = b.
Proof. unfold ty_eqb. destruct (ty_eq_dec a b); congruence. Qed.

Lemma incl_b_sound l1 l2 : incl_b l1 l2 = true -> incl l1 l2.
Proof.
  unfold incl_b. rewrite forallb_forall. intros A y I.
  apply in_names_iff. apply A; auto.
Qed.

Lemma lent_okb_sound G L : lent_okb G L = true -> lent_ok G L.
Proof.
  unfold lent_okb. intros E. apply andb_prop in E as [A B].
  rewrite forallb_forall in A, B. split.
  - intros m x I. apply (A (m, x) I).
  - intros x y I R. pose proof (B (true, x) I) as C. simpl in C.
    rewrite forallb_forall in C. apply Nat.eqb_eq; auto.
Qed.

Lemma negb_true b : negb b = true -> b = false.
Proof. destruct b; auto. Qed.

Ltac bools :=
  repeat match goal with
  | H : _ && _ = true |- _ => apply andb_prop in H; destruct H
  | H : negb _ = true |- _ => apply negb_true in H
  end.

Scheme expr_mut := Induction for expr Sort Prop
with args_mut := Induction for args Sort Prop.
Combined Scheme expr_args_mut from expr_mut, args_mut.

Lemma check_expr_sound P :
  (forall e G t G', check_expr P G e = Some (t, G') -> ty_expr P G e t G') /\
  (forall a G ps G' L, check_args P G a ps = Some (G', L) -> ty_args P G a ps G' L).
Proof.
  apply (expr_args_mut
    (fun e => forall G t G', check_expr P G e = Some (t, G') -> ty_expr P G e t G')
    (fun a => forall G ps G' L, check_args P G a ps = Some (G', L) -> ty_args P G a ps G' L));
    simpl; intros.
  - inversion H; subst; constructor.
  - inversion H; subst; constructor.
  - inversion H; subst; constructor.
  - destruct (lookup x G) as [b|] eqn:Gx; [|discriminate].
    destruct (b_live b && negb (is_ref (b_ty b))) eqn:LR; [|discriminate]. bools.
    destruct (is_copy (b_ty b)) eqn:Cb.
    + destruct (loans_on G x true) eqn:Lo; [discriminate|].
      inversion H; subst. constructor; auto.
    + destruct (movable (b_kind b) && negb (loans_on G x false)) eqn:Mb; [|discriminate].
      bools. inversion H; subst. constructor; auto.
  - destruct (lookup x G) as [b|] eqn:Gx; [|discriminate].
    destruct (b_live b) eqn:Lb; [|discriminate].
    destruct (b_ty b) as [| | |m t0] eqn:Tb; try discriminate.
    + destruct (loans_on G x true) eqn:Lo; [discriminate|].
      inversion H; subst. econstructor; eauto.
    + destruct t0; try discriminate. inversion H; subst. eapply T_LenRef; eauto.
  - destruct (lookup x G) as [b|] eqn:Gx; [|discriminate].
    destruct (b_live b) eqn:Lb; [|discriminate].
    destruct (b_ty b) as [| | |m t0] eqn:Tb; try discriminate.
    destruct (is_copy t0 && negb (is_ref t0)) eqn:C; [|discriminate]. bools.
    inversion H; subst. eapply T_Deref; eauto.
  - destruct (check_expr P G e1) as [[t1 G1]|] eqn:E1; [|discriminate].
    destruct t1; try discriminate.
    destruct (check_expr P G1 e2) as [[t2 G2]|] eqn:E2; [|discriminate].
    destruct t2; try discriminate.
    inversion H1; subst. econstructor; eauto.
  - destruct (lookup f P) as [tk|] eqn:Pf; [|discriminate].
    destruct (is_ref (t_ret_ty tk)) eqn:Rr; [discriminate|].
    destruct (check_args P G a (t_params tk)) as [[G2 L]|] eqn:EA; [|discriminate].
    destruct (lent_okb G2 L) eqn:LO; [|discriminate].
    inversion H0; subst. econstructor; eauto. apply lent_okb_sound; auto.
  - destruct ps; [|discriminate]. inversion H; subst. constructor.
  - destruct ps as [|p ps]; [discriminate|].
    destruct (p_mode p) eqn:Mp; try discriminate.
    destruct (check_expr P G e) as [[t G1]|] eqn:E; [|discriminate].
    destruct (ty_eqb t (p_ty p)) eqn:T; [|discriminate].
    apply ty_eqb_eq in T; subst. econstructor; eauto.
  - destruct ps as [|p ps]; [discriminate|].
    destruct (p_mode p) eqn:Mp; try discriminate.
    destruct (lookup x G) as [b|] eqn:Gx; [|discriminate].
    revert H0. destruct (b_ty b) as [| | |m t0] eqn:Tb; intros H0; cbn in H0;
      (destruct (check_args P G rest ps) as [[G2 L2]|] eqn:EA;
       [|match goal with Hc : (if ?c then _ else _) = _ |- _ => destruct c; discriminate end]);
      match goal with
      | Hc : (if ?c then _ else _) = _ |- _ => destruct c eqn:C; [|discriminate]
      end;
      bools; (repeat match goal with Hq : ty_eqb _ _ = true |- _ => apply ty_eqb_eq in Hq end);
      inversion H0; subst.
    + eapply TA_Lend; eauto; try congruence; rewrite Tb; auto.
    + eapply TA_Lend; eauto; try congruence; rewrite Tb; auto.
    + eapply TA_Lend; eauto; try congruence; rewrite Tb; auto.
    + eapply TA_LendRef; eauto; rewrite Tb; congruence.
  - destruct ps as [|p ps]; [discriminate|].
    destruct (p_mode p) eqn:Mp; try discriminate.
    destruct (lookup x G) as [b|] eqn:Gx; [|discriminate].
    revert H0. destruct (b_ty b) as [| | |m t0] eqn:Tb; intros H0; cbn in H0;
      (destruct (check_args P G rest ps) as [[G2 L2]|] eqn:EA;
       [|match goal with Hc : (if ?c then _ else _) = _ |- _ => destruct c; discriminate end]);
      match goal with
      | Hc : (if ?c then _ else _) = _ |- _ => destruct c eqn:C; [|discriminate]
      end;
      bools; (repeat match goal with Hq : ty_eqb _ _ = true |- _ => apply ty_eqb_eq in Hq end);
      inversion H0; subst.
    + eapply TA_LendMut; eauto; try congruence; rewrite Tb; auto.
    + eapply TA_LendMut; eauto; try congruence; rewrite Tb; auto.
    + eapply TA_LendMut; eauto; try congruence; rewrite Tb; auto.
    + eapply TA_LendMutRef; eauto; rewrite Tb; congruence.
Qed.

Lemma check_rexpr_sound G r t Sr G1 :
  check_rexpr G r = Some (t, Sr, G1) -> ty_rexpr G r t Sr G1.
Proof.
  destruct r as [y|y|y]; simpl; destruct (lookup y G) as [b|] eqn:Gy; try discriminate.
  - destruct (b_live b && negb (is_ref (b_ty b)) && negb (loans_on G y true)) eqn:C;
      [|discriminate]. bools. intros E; inversion E; subst. constructor; auto.
  - destruct (b_live b && negb (is_ref (b_ty b)) && writable (b_kind b) &&
              negb (loans_on G y false)) eqn:C; [|discriminate].
    bools. intros E; inversion E; subst. constructor; auto.
  - destruct (b_live b) eqn:Lb; [|discriminate].
    destruct (b_ty b) as [| | |m t0] eqn:Tb; try discriminate.
    destruct (b_kind b) as [ | | | m' S0] eqn:Kb; destruct m; try discriminate.
    + destruct (loans_on G y false) eqn:Lo; [discriminate|].
      intros E; inversion E; subst. eapply TR_Move; eauto.
    + intros E; inversion E; subst. eapply TR_Copy; eauto.
Qed.

Lemma ctx_leb_sound G G' : ctx_leb G G' = true -> ctx_le G G'.
Proof.
  unfold ctx_leb. rewrite forallb_forall. intros A x b Gx Lb.
  pose proof (A (x, b) (lookup_in _ _ _ Gx)) as C. simpl in C. rewrite Lb in C.
  bools. split.
  - unfold live_in in H. unfold srcs_in in H1.
    destruct (lookup x G') as [b'|]; [|discriminate].
    exists b'. split; [auto|]. split; [auto|]. apply incl_b_sound; auto.
  - rewrite forallb_forall in H0. auto.
Qed.

Lemma loop_search_sound k P c f : forall Gi Gf,
  loop_search k P c f Gi = Some Gf ->
  check_expr P Gf c = Some (TBool, Gf) /\
  exists G1, f Gf = Some G1 /\ ctx_leb Gf G1 = true.
Proof.
  induction k as [|k IH]; intros Gi Gf E; unfold loop_search in E; fold loop_search in E; [discriminate|].
  destruct (check_expr P Gi c) as [[t G']|] eqn:Ec; [|discriminate].
  destruct t; try discriminate.
  destruct (ctx_eq_dec G' Gi); [subst G'|discriminate].
  destruct (f Gi) as [G1|] eqn:Ef; [|discriminate].
  destruct (ctx_leb Gi G1) eqn:Le.
  - inversion E; subst Gf. eauto.
  - eapply IH; eauto.
Qed.

Lemma ctx_weakerb_sound G Gw : ctx_weakerb G Gw = true -> ctx_weaker G Gw.
Proof.
  unfold ctx_weakerb. rewrite andb_true_iff, !forallb_forall. intros [A B]. split.
  - intros y N. destruct (lookup y G) as [b|] eqn:Gy; [|auto].
    pose proof (A _ (lookup_in _ _ _ Gy)) as Ay. simpl in Ay. rewrite N in Ay. discriminate.
  - intros y b' Gwy. pose proof (B _ (lookup_in _ _ _ Gwy)) as By. simpl in By.
    destruct (lookup y G) as [b|] eqn:Gy; [|discriminate].
    rewrite !andb_true_iff in By. destruct By as [[Tb Kb] Lb].
    exists b. split; [auto|]. split; [apply ty_eqb_eq; auto|].
    split; [destruct (kind_eq_dec (rekind (b_kind b') []) (rekind (b_kind b) []));
            [auto|discriminate]|].
    intros Lv. rewrite Lv in Lb. simpl in Lb. bools. split; auto. apply incl_b_sound; auto.
Qed.

Lemma check_stmt_sound P s : forall G G', check_stmt P G s = Some G' -> ty_stmt P G s G'.
Proof.
  pose proof (proj1 (check_expr_sound P)) as CE.
  induction s; simpl; intros G G' E.
  - inversion E; subst; constructor.
  - destruct (lookup x G) eqn:Gx; [discriminate|].
    destruct (check_expr P G e) as [[t G1]|] eqn:Ee; [|discriminate].
    inversion E; subst. constructor; auto.
  - destruct (check_expr P G e) as [[t G1]|] eqn:Ee; [|discriminate].
    destruct (lookup x G1) as [b|] eqn:Gx; [|discriminate].
    destruct (ty_eqb t (b_ty b) && writable (b_kind b) && negb (loans_on G1 x false)) eqn:C;
      [|discriminate].
    bools. apply ty_eqb_eq in H; subst.
    inversion E; subst. econstructor; eauto.
  - destruct (check_expr P G e) as [[t G1]|] eqn:Ee; [|discriminate].
    inversion E; subst. econstructor; eauto.
  - destruct (check_stmt P G s1) as [G1|] eqn:E1; [|discriminate].
    econstructor; eauto.
  - destruct (check_expr P G c) as [[t G0]|] eqn:Ec; [|discriminate].
    destruct t; try discriminate.
    destruct (check_stmt P G0 s1) as [G1|] eqn:E1; [|discriminate].
    destruct (check_stmt P G0 s2) as [G2|] eqn:E2; [|discriminate].
    inversion E; subst. econstructor; eauto.
  - destruct (loop_search (S (length G * S (length G))) P c (fun Gi => check_stmt P Gi s) G)
      as [Gi|] eqn:Ls; [|discriminate].
    destruct (ctx_weakerb G Gi) eqn:Wk; [|discriminate].
    inversion E; subst.
    destruct (loop_search_sound _ _ _ _ _ _ Ls) as [Ec [G1 [E1 Le]]].
    econstructor; eauto using ctx_weakerb_sound, ctx_leb_sound.
  - destruct (lookup x G) eqn:Gx; [discriminate|].
    destruct (check_rexpr G r) as [[[t Sr] G1]|] eqn:Er; [|discriminate].
    inversion E; subst. constructor; auto. apply check_rexpr_sound; auto.
  - destruct (check_rexpr G r) as [[[t Sr] G1]|] eqn:Er; [|discriminate].
    destruct (lookup x G1) as [b|] eqn:Gx; [|discriminate].
    destruct (b_kind b) as [ | | | m S0] eqn:Kb; try discriminate. destruct m; try discriminate.
    destruct (ty_eqb (b_ty b) t) eqn:T; [|discriminate]. apply ty_eqb_eq in T.
    inversion E; subst. eapply TS_SetRef; eauto. apply check_rexpr_sound; eauto.
  - destruct (check_expr P G e) as [[t G1]|] eqn:Ee; [|discriminate].
    destruct (lookup x G1) as [b|] eqn:Gx; [|discriminate].
    destruct (b_live b && ty_eqb (b_ty b) (TRef true t)) eqn:C; [|discriminate].
    bools. apply ty_eqb_eq in H0. inversion E; subst. econstructor; eauto.
  - destruct (lookup x G) as [b|] eqn:Gx; [|discriminate].
    destruct (movable (b_kind b) && negb (loans_on G x false)) eqn:C; [|discriminate].
    bools. inversion E; subst. econstructor; eauto.
Qed.

Lemma nodupb_sound l : nodupb l = true -> NoDup l.
Proof.
  induction l as [|x r IH]; simpl; intros E; [constructor|].
  apply andb_prop in E as [N R]. constructor; auto.
  intros I. apply negb_true_iff in N.
  assert (existsb (String.eqb x) r = true) by (apply existsb_exists; exists x; split; auto; apply String.eqb_refl).
  congruence.
Qed.

Theorem check_program_sound P : check_program P = true -> program_ok P.
Proof.
  unfold check_program. rewrite forallb_forall. intros A f t Pf.
  pose proof (A (f, t) (lookup_in _ _ _ Pf)) as C. simpl in C.
  unfold check_task in C. apply andb_prop in C as [C0 C]. apply andb_prop in C0 as [ND NR].
  apply nodupb_sound in ND.
  destruct (check_stmt P (params_ctx (t_params t)) (t_body t)) as [G1|] eqn:Es; [|discriminate].
  destruct (check_expr P G1 (t_ret t)) as [[rt G2]|] eqn:Er; [|discriminate].
  apply ty_eqb_eq in C; subst.
  split; [auto|]. split; [auto|]. exists G1, G2. split.
  - apply check_stmt_sound; auto.
  - apply (proj1 (check_expr_sound P)); auto.
Qed.

(* What a checked program buys: it never goes wrong. *)
Corollary checked_never_wrong P tmain n :
  check_program P = true ->
  lookup "main"%string P = Some tmain -> t_params tmain = [] ->
  run n P <> Wrong.
Proof. intros C M N. apply (kernel_sound P tmain n); auto. apply check_program_sound; auto. Qed.
