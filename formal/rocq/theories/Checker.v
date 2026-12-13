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

Definition lent_okb (G : ctx) (L : lent) : bool :=
  forallb (fun e : bool * name => live_in G (snd e)) L &&
  forallb (fun e : bool * name => if fst e
                    then Nat.eqb (count_occ String.string_dec (map snd L) (snd e)) 1
                    else true) L.

Fixpoint check_expr (P : program) (G : ctx) (e : expr) : option (ty * ctx) :=
  match e with
  | EInt _ => Some (TInt, G)
  | EBool _ => Some (TBool, G)
  | EWord _ => Some (TWord, G)
  | EVar x =>
      match lookup x G with
      | Some b =>
          if b_live b then
            if is_copy (b_ty b) then Some (b_ty b, G)
            else if movable (b_kind b) then Some (b_ty b, set_moved G x)
            else None
          else None
      | None => None
      end
  | ELen x =>
      match lookup x G with
      | Some b => if b_live b && ty_eqb (b_ty b) TWord then Some (TInt, G) else None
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
          if ty_eqb (b_ty b) (p_ty p) then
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
          if ty_eqb (b_ty b) (p_ty p) && writable (b_kind b) then
            match check_args P G rest ps' with
            | Some (G2, L) => Some (G2, (true, x) :: L)
            | None => None
            end
          else None
      | _, _ => None
      end
  | _, _ => None
  end.

Definition mutability_eq_dec (a b : mutability) : {a = b} + {a <> b}.
Proof. decide equality. Defined.

Definition kind_eq_dec (a b : kind) : {a = b} + {a <> b}.
Proof. decide equality. apply mutability_eq_dec. Defined.

Definition binding_eq_dec (a b : binding) : {a = b} + {a <> b}.
Proof. decide equality; [apply Bool.bool_dec|apply kind_eq_dec|apply ty_eq_dec]. Defined.

Definition ctx_eq_dec (a b : ctx) : {a = b} + {a <> b}.
Proof.
  apply list_eq_dec. intros [x1 b1] [x2 b2].
  destruct (String.string_dec x1 x2), (binding_eq_dec b1 b2); subst; auto;
    right; congruence.
Defined.

Definition ctx_leb (G G' : ctx) : bool :=
  forallb (fun e : name * binding => if b_live (snd e) then live_in G' (fst e) else true) G.

(* Loop invariants. Start from the context before the loop; while the
   body does not leave live everything the invariant has live, give up
   (mark moved) the bindings it did not leave live and try again. Each
   failed try marks at least one more binding moved, so `length G + 1`
   tries always suffice. Soundness does not depend on the search: the
   checker re-checks the invariant it returns against TS_While. *)
Definition ctx_meet (Gi G1 : ctx) : ctx :=
  map (fun e : name * binding =>
         (fst e, with_live (snd e) (b_live (snd e) && live_in G1 (fst e)))) Gi.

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
                         (if kind_eq_dec (b_kind (snd e)) (b_kind b) then true else false) &&
                         (negb (b_live (snd e)) || live_in G (fst e))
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
          | Some b => if ty_eqb t (b_ty b) && writable (b_kind b)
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
      match loop_search (S (length G)) P c (fun Gi => check_stmt P Gi body) G with
      | Some Gi => if ctx_weakerb G Gi then Some Gi else None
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

Lemma lent_okb_sound G L : lent_okb G L = true -> lent_ok G L.
Proof.
  unfold lent_okb. intros E. apply andb_prop in E as [A B].
  rewrite forallb_forall in A, B. split.
  - intros m x I. apply (A (m, x) I).
  - intros x I. pose proof (B (true, x) I) as C. simpl in C. apply Nat.eqb_eq; auto.
Qed.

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
    destruct (b_live b) eqn:Lb; [|discriminate].
    destruct (is_copy (b_ty b)) eqn:Cb.
    + inversion H; subst. constructor; auto.
    + destruct (movable (b_kind b)) eqn:Mb; [|discriminate].
      inversion H; subst. constructor; auto.
  - destruct (lookup x G) as [b|] eqn:Gx; [|discriminate].
    destruct (b_live b && ty_eqb (b_ty b) TWord) eqn:C; [|discriminate].
    apply andb_prop in C as [Lb Tb]. inversion H; subst.
    econstructor; eauto. apply ty_eqb_eq; auto.
  - destruct (check_expr P G e1) as [[t1 G1]|] eqn:E1; [|discriminate].
    destruct t1; try discriminate.
    destruct (check_expr P G1 e2) as [[t2 G2]|] eqn:E2; [|discriminate].
    destruct t2; try discriminate.
    inversion H1; subst. econstructor; eauto.
  - destruct (lookup f P) as [tk|] eqn:Pf; [|discriminate].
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
    destruct (ty_eqb (b_ty b) (p_ty p)) eqn:T; [|discriminate].
    destruct (check_args P G rest ps) as [[G2 L2]|] eqn:EA; [|discriminate].
    inversion H0; subst. econstructor; eauto. apply ty_eqb_eq; auto.
  - destruct ps as [|p ps]; [discriminate|].
    destruct (p_mode p) eqn:Mp; try discriminate.
    destruct (lookup x G) as [b|] eqn:Gx; [|discriminate].
    destruct (ty_eqb (b_ty b) (p_ty p) && writable (b_kind b)) eqn:T; [|discriminate].
    apply andb_prop in T as [T Wb].
    destruct (check_args P G rest ps) as [[G2 L2]|] eqn:EA; [|discriminate].
    inversion H0; subst. econstructor; eauto. apply ty_eqb_eq; auto.
Qed.

Lemma ctx_leb_sound G G' : ctx_leb G G' = true -> ctx_le G G'.
Proof.
  unfold ctx_leb. rewrite forallb_forall. intros A x b Gx Lb.
  pose proof (A (x, b) (lookup_in _ _ _ Gx)) as C. simpl in C. rewrite Lb in C.
  unfold live_in in C. destruct (lookup x G') as [b'|]; [|discriminate].
  exists b'; auto.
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
    split; [destruct (kind_eq_dec (b_kind b') (b_kind b)); [auto|discriminate]|].
    intros Lv. rewrite Lv in Lb. simpl in Lb. auto.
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
    destruct (ty_eqb t (b_ty b) && writable (b_kind b)) eqn:C; [|discriminate].
    apply andb_prop in C as [T Wb]. apply ty_eqb_eq in T; subst.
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
  - destruct (loop_search (S (length G)) P c (fun Gi => check_stmt P Gi s) G)
      as [Gi|] eqn:Ls; [|discriminate].
    destruct (ctx_weakerb G Gi) eqn:Wk; [|discriminate].
    inversion E; subst.
    destruct (loop_search_sound _ _ _ _ _ _ Ls) as [Ec [G1 [E1 Le]]].
    econstructor; eauto using ctx_weakerb_sound, ctx_leb_sound.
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
  unfold check_task in C. apply andb_prop in C as [ND C].
  apply nodupb_sound in ND.
  destruct (check_stmt P (params_ctx (t_params t)) (t_body t)) as [G1|] eqn:Es; [|discriminate].
  destruct (check_expr P G1 (t_ret t)) as [[rt G2]|] eqn:Er; [|discriminate].
  apply ty_eqb_eq in C; subst.
  split; auto. exists G1, G2. split.
  - apply check_stmt_sound; auto.
  - apply (proj1 (check_expr_sound P)); auto.
Qed.

(* What a checked program buys: it never goes wrong. *)
Corollary checked_never_wrong P tmain n :
  check_program P = true ->
  lookup "main"%string P = Some tmain -> t_params tmain = [] ->
  run n P <> Wrong.
Proof. intros C M N. apply (kernel_sound P tmain n); auto. apply check_program_sound; auto. Qed.
