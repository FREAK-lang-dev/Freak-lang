(* ===================================================================
   Kernel FREAK: soundness of the ownership rules
   ===================================================================
   Main result, [kernel_sound]: if every task of a program passes the
   rules in Typing.v, then running it never ends in [Wrong], for any
   amount of fuel. The interpreter in Semantics.v returns [Wrong] on a
   read of a moved slot, a write through a fixed or lend binding, a
   move out of a lend, an aliased lend mut at task entry, a read or
   write through a loan whose slot was moved or died with its block,
   or a type mismatch, so each of those is ruled out for accepted
   programs. *)

From Coq Require Import String ZArith List Bool Arith Lia.
From FreakKernel Require Import Syntax Semantics Typing.
Import ListNotations.

(* ------------------------------------------------------------------ *)
(* Lists, lookups and heap updates                                     *)
(* ------------------------------------------------------------------ *)

Lemma lookup_in {A} (x : name) (l : list (name * A)) a :
  lookup x l = Some a -> In (x, a) l.
Proof.
  induction l as [|[y b] r IH]; simpl; [discriminate|].
  destruct (String.eqb_spec x y); intros Hl.
  - inversion Hl; subst; auto.
  - auto.
Qed.

Lemma lookup_none_notin {A} (x : name) (l : list (name * A)) :
  lookup x l = None -> ~ In x (map fst l).
Proof.
  induction l as [|[y b] r IH]; simpl; auto.
  destruct (String.eqb_spec x y); [discriminate|].
  intros Hl [E|E]; [congruence| apply IH; auto].
Qed.

Lemma notin_lookup_none {A} (x : name) (l : list (name * A)) :
  ~ In x (map fst l) -> lookup x l = None.
Proof.
  induction l as [|[y b] r IH]; simpl; auto.
  destruct (String.eqb_spec x y); intros N.
  - exfalso; apply N; auto.
  - apply IH; auto.
Qed.

Lemma in_lookup_nodup {A} (x : name) (l : list (name * A)) a :
  NoDup (map fst l) -> In (x, a) l -> lookup x l = Some a.
Proof.
  induction l as [|[y b] r IH]; simpl; [contradiction|].
  intros ND [E|E]; inversion ND; subst.
  - inversion E; subst. rewrite String.eqb_refl; auto.
  - destruct (String.eqb_spec x y); subst.
    + exfalso. apply H1. apply (in_map fst) in E; auto.
    + auto.
Qed.

Lemma lookup_same_keys {A B} (x : name) (l1 : list (name * A)) (l2 : list (name * B)) :
  map fst l1 = map fst l2 -> (lookup x l1 = None <-> lookup x l2 = None).
Proof.
  intros E; split; intros N.
  - apply notin_lookup_none. rewrite <- E. apply lookup_none_notin; auto.
  - apply notin_lookup_none. rewrite E. apply lookup_none_notin; auto.
Qed.

Lemma length_upd H l c : length (upd H l c) = length H.
Proof.
  revert l; induction H as [|d r IH]; intros [|l]; simpl; auto.
Qed.

Lemma nth_upd_eq H l c :
  l < length H -> nth_error (upd H l c) l = Some c.
Proof.
  revert l; induction H as [|d r IH]; intros [|l]; simpl; intros Hl; try lia; auto.
  apply IH; lia.
Qed.

Lemma nth_upd_neq H l l' c :
  l <> l' -> nth_error (upd H l c) l' = nth_error H l'.
Proof.
  revert l l'; induction H as [|d r IH]; intros [|l] [|l'] N; simpl; auto; try lia.
Qed.

Lemma nth_some_lt {A} (l : list A) i a : nth_error l i = Some a -> i < length l.
Proof. intros E. apply nth_error_Some. congruence. Qed.

Lemma count_in_pos (l : list nat) x : In x l -> count_occ Nat.eq_dec l x >= 1.
Proof. intros I. apply (count_occ_In Nat.eq_dec) in I. lia. Qed.

(* Two different bindings that reach the same slot push its count to 2. *)
Lemma two_entries_count (F : frame) x y sx sy :
  In (x, sx) F -> In (y, sy) F -> x <> y -> s_loc sx = s_loc sy ->
  count_occ Nat.eq_dec (frame_locs F) (s_loc sx) >= 2.
Proof.
  induction F as [|[z sz] r IH]; simpl; [contradiction|].
  intros Ix Iy N E.
  destruct (Nat.eq_dec (s_loc sz) (s_loc sx)) as [Ez|Ez].
  - destruct Ix as [Ix|Ix]; destruct Iy as [Iy|Iy].
    + inversion Ix; inversion Iy; subst; congruence.
    + assert (In (s_loc sy) (frame_locs r)) by (apply in_map_iff; exists (y, sy); auto).
      rewrite E. pose proof (count_in_pos _ _ H). lia.
    + assert (In (s_loc sx) (frame_locs r)) by (apply in_map_iff; exists (x, sx); auto).
      pose proof (count_in_pos _ _ H). lia.
    + pose proof (IH Ix Iy N E). lia.
  - destruct Ix as [Ix|Ix]; [inversion Ix; subst; congruence|].
    destruct Iy as [Iy|Iy]; [inversion Iy; subst; congruence|].
    apply IH; auto.
Qed.


Lemma lookup_map_snd {A B} (g : name -> A -> B) (l : list (name * A)) x :
  lookup x (map (fun e => (fst e, g (fst e) (snd e))) l) = option_map (g x) (lookup x l).
Proof.
  induction l as [|[y a] r IH]; simpl; auto.
  destruct (String.eqb_spec x y); subst; simpl; auto.
Qed.

Lemma in_names_iff x l : in_names x l = true <-> In x l.
Proof.
  unfold in_names. rewrite existsb_exists. split.
  - intros [y [I E]]. apply String.eqb_eq in E. subst; auto.
  - intros I. exists x; split; auto. apply String.eqb_refl.
Qed.

Lemma nth_firstn_lt {A} (l : list A) n i : i < n -> nth_error (firstn n l) i = nth_error l i.
Proof.
  revert n i; induction l as [|a r IH]; intros [|n] [|i] Lt; simpl; auto; try lia.
  apply IH; lia.
Qed.

Lemma nth_skipn {A} (l : list A) n i : nth_error (skipn n l) i = nth_error l (n + i).
Proof.
  revert l; induction n as [|n IH]; intros [|a r]; simpl; auto.
  destruct i; auto.
Qed.

Lemma length_kill n H : length (kill_from n H) = length H.
Proof.
  unfold kill_from. rewrite app_length, map_length.
  rewrite <- (firstn_skipn n H) at 3. rewrite app_length. auto.
Qed.

Lemma nth_kill_lt n H l : l < n -> nth_error (kill_from n H) l = nth_error H l.
Proof.
  intros Lt. unfold kill_from. destruct (Nat.lt_ge_cases l (length (firstn n H))) as [A|A].
  - rewrite nth_error_app1; auto. apply nth_firstn_lt; auto.
  - rewrite firstn_length in A. assert (length H <= l) by lia.
    rewrite (proj2 (nth_error_None H l)); [|lia].
    apply nth_error_None. rewrite app_length, map_length, firstn_length, skipn_length. lia.
Qed.

Lemma nth_kill_ge n H l : n <= l ->
  nth_error (kill_from n H) l = option_map (fun c : cell => (fst c, None)) (nth_error H l).
Proof.
  intros Ge. unfold kill_from. destruct (Nat.le_gt_cases (length H) n) as [Sh|Lo].
  - rewrite firstn_all2; auto. rewrite skipn_all2; auto. simpl. rewrite app_nil_r.
    rewrite (proj2 (nth_error_None H l)); [|lia]. auto.
  - rewrite nth_error_app2; rewrite firstn_length; [|lia].
    rewrite Nat.min_l by lia. rewrite nth_error_map. rewrite nth_skipn.
    f_equal. f_equal. lia.
Qed.

(* ------------------------------------------------------------------ *)
(* Contexts                                                            *)
(* ------------------------------------------------------------------ *)

Lemma lookup_set_live_to l G x y :
  lookup y (set_live_to l G x) =
  if String.eqb y x then option_map (fun b => with_live b l) (lookup y G)
  else lookup y G.
Proof.
  induction G as [|[z b] r IH]; simpl.
  - destruct (String.eqb y x); auto.
  - destruct (String.eqb_spec x z) as [Exz|Nxz]; simpl;
      destruct (String.eqb_spec y z) as [Eyz|Nyz]; subst; simpl;
      try rewrite String.eqb_refl; simpl; try rewrite IH; auto;
      destruct (String.eqb_spec z x); congruence.
Qed.

Lemma lookup_set_ref G x Sr y :
  lookup y (set_ref G x Sr) =
  if String.eqb y x
  then option_map (fun b => mkBinding (b_ty b) (rekind (b_kind b) Sr) true) (lookup y G)
  else lookup y G.
Proof.
  induction G as [|[z b] r IH]; simpl.
  - destruct (String.eqb y x); auto.
  - destruct (String.eqb_spec x z) as [Exz|Nxz]; simpl;
      destruct (String.eqb_spec y z) as [Eyz|Nyz]; subst; simpl;
      try rewrite String.eqb_refl; simpl; try rewrite IH; auto;
      destruct (String.eqb_spec z x); congruence.
Qed.

Lemma union_names_r S1 S2 : incl S2 (union_names S1 S2).
Proof.
  intros z Iz. unfold union_names. apply in_or_app.
  destruct (in_names z S1) eqn:E.
  - left. apply in_names_iff; exact E.
  - right. apply filter_In. rewrite E. auto.
Qed.

Lemma lookup_join G0 G1 G2 x :
  lookup x (join G0 G1 G2) = option_map (join_binding G0 G1 G2 x) (lookup x G0).
Proof. unfold join. apply (lookup_map_snd (join_binding G0 G1 G2)). Qed.

Lemma writable_rekind k Sr : writable (rekind k Sr) = writable k.
Proof. destruct k; auto. Qed.

Lemma movable_rekind k Sr : movable (rekind k Sr) = movable k.
Proof. destruct k; auto. Qed.

Lemma rekind_twice k S1 S2 : rekind (rekind k S1) S2 = rekind k S2.
Proof. destruct k; auto. Qed.

Lemma perms_of_rekind k k' :
  rekind k' [] = rekind k [] -> writable k' = writable k /\ movable k' = movable k.
Proof.
  intros E. rewrite <- (writable_rekind k' []), <- (movable_rekind k' []), E.
  rewrite writable_rekind, movable_rekind. auto.
Qed.

(* No live loan borrows x. *)
Lemma loans_none G x y b :
  loans_on G x false = false -> lookup y G = Some b -> b_live b = true ->
  ~ In x (srcs_of (b_kind b)).
Proof.
  intros Lo Gy Lv I. unfold loans_on in Lo.
  assert (existsb (fun e : name * binding =>
             b_live (snd e) && in_names x (srcs_of (b_kind (snd e))) &&
             (negb false || ref_mut (b_ty (snd e)))) G = true) as C.
  { apply existsb_exists. exists (y, b). split; [apply lookup_in; auto|].
    simpl. rewrite Lv. apply (proj2 (in_names_iff _ _)) in I. rewrite I. auto. }
  congruence.
Qed.

(* No live `lend mut` borrows x. *)
Lemma loans_none_mut G x y b :
  loans_on G x true = false -> lookup y G = Some b -> b_live b = true ->
  In x (srcs_of (b_kind b)) -> ref_mut (b_ty b) = false.
Proof.
  intros Lo Gy Lv I. destruct (ref_mut (b_ty b)) eqn:R; auto. exfalso.
  unfold loans_on in Lo.
  assert (existsb (fun e : name * binding =>
             b_live (snd e) && in_names x (srcs_of (b_kind (snd e))) &&
             (negb true || ref_mut (b_ty (snd e)))) G = true) as C.
  { apply existsb_exists. exists (y, b). split; [apply lookup_in; auto|].
    simpl. rewrite Lv, R. apply (proj2 (in_names_iff _ _)) in I. rewrite I. auto. }
  congruence.
Qed.

Scheme ty_expr_mut := Induction for ty_expr Sort Prop
with ty_args_mut := Induction for ty_args Sort Prop.

(* Typing an expression only changes liveness, and never that of a loan
   local: types and kinds stay. *)
Definition keeps_shape (G G' : ctx) : Prop :=
  forall x b, lookup x G = Some b ->
    exists b', lookup x G' = Some b' /\ b_ty b' = b_ty b /\ b_kind b' = b_kind b /\
      (is_ref (b_ty b) = true -> b_live b' = b_live b).

Lemma keeps_shape_refl G : keeps_shape G G.
Proof. intros x b E; exists b; auto. Qed.

Lemma keeps_shape_trans G1 G2 G3 :
  keeps_shape G1 G2 -> keeps_shape G2 G3 -> keeps_shape G1 G3.
Proof.
  intros A B x b E. destruct (A _ _ E) as [b2 [E2 [T2 [K2 L2]]]].
  destruct (B _ _ E2) as [b3 [E3 [T3 [K3 L3]]]]. exists b3; split; [auto|].
  split; [congruence|]. split; [congruence|]. intros R.
  rewrite L3 by congruence. auto.
Qed.

Lemma keeps_shape_set_moved G x b :
  lookup x G = Some b -> is_ref (b_ty b) = false -> keeps_shape G (set_moved G x).
Proof.
  intros Gx R y b' E. unfold set_moved. rewrite lookup_set_live_to.
  destruct (String.eqb_spec y x); [subst; rewrite E; simpl|]; eexists; repeat split; eauto.
  rewrite Gx in E. inversion E; subst. intros R'; congruence.
Qed.

Lemma ty_expr_shape P :
  (forall G e t G', ty_expr P G e t G' -> keeps_shape G G') /\
  (forall G a ps G' L, ty_args P G a ps G' L -> keeps_shape G G').
Proof.
  split.
  - apply (ty_expr_mut P (fun G _ _ G' _ => keeps_shape G G')
                         (fun G _ _ G' _ _ => keeps_shape G G'));
      intros; try (eapply keeps_shape_set_moved; eauto);
      eauto using keeps_shape_refl, keeps_shape_trans.
  - apply (ty_args_mut P (fun G _ _ G' _ => keeps_shape G G')
                         (fun G _ _ G' _ _ => keeps_shape G G'));
      intros; try (eapply keeps_shape_set_moved; eauto);
      eauto using keeps_shape_refl, keeps_shape_trans.
Qed.

(* Expressions never make loans. *)
Lemma ty_expr_nonref P G e t G' : ty_expr P G e t G' -> is_ref t = false.
Proof. intros T; destruct T; auto; destruct op; auto. Qed.

(* A statement keeps every binding it was given, with its type and the
   shape of its kind (a loan local may change sources). *)
Lemma ty_stmt_keeps P G s G' :
  ty_stmt P G s G' -> forall x b, lookup x G = Some b ->
  exists b', lookup x G' = Some b' /\ b_ty b' = b_ty b /\
    rekind (b_kind b') [] = rekind (b_kind b) [].
Proof.
  induction 1; intros y b0 Gy.
  - exists b0; auto.
  - destruct (proj1 (ty_expr_shape P) _ _ _ _ H0 _ _ Gy) as [b' [E [T [K _]]]].
    exists b'. simpl. destruct (String.eqb_spec y x); [subst; congruence|].
    rewrite K; auto.
  - destruct (proj1 (ty_expr_shape P) _ _ _ _ H _ _ Gy) as [b' [E [T [K _]]]].
    unfold set_live. rewrite lookup_set_live_to. rewrite E.
    destruct (String.eqb y x); simpl; eexists; repeat split; eauto; simpl; rewrite K; auto.
  - destruct (proj1 (ty_expr_shape P) _ _ _ _ H _ _ Gy) as [b' [E [T [K _]]]].
    exists b'. rewrite K; auto.
  - destruct (IHty_stmt1 _ _ Gy) as [b1 [E1 [T1 K1]]].
    destruct (IHty_stmt2 _ _ E1) as [b2 [E2 [T2 K2]]].
    exists b2; repeat split; congruence.
  - rewrite lookup_join.
    destruct (proj1 (ty_expr_shape P) _ _ _ _ H _ _ Gy) as [b' [E [T [K _]]]].
    rewrite E. simpl. eexists; split; [eauto|]. simpl. rewrite rekind_twice, K. auto.
  - destruct H as [D B].
    destruct (lookup y Gi) as [bi|] eqn:Gi_y.
    + destruct (B _ _ Gi_y) as [b1 [Gy' [T [K _]]]]. rewrite Gy in Gy'. inversion Gy'; subst.
      exists bi; auto.
    + rewrite (D _ Gi_y) in Gy; discriminate.
  - simpl. destruct (String.eqb_spec y x); [subst|].
    + exfalso. assert (lookup x G = None) by auto. congruence.
    + destruct H0.
      * exists b0; auto.
      * exists b0; auto.
      * exists b0; auto.
      * unfold set_moved. rewrite lookup_set_live_to. rewrite Gy.
        destruct (String.eqb y y0); simpl; eexists; repeat split; eauto.
  - rewrite lookup_set_ref.
    assert (E1 : exists b1, lookup y G1 = Some b1 /\ b_ty b1 = b_ty b0 /\ b_kind b1 = b_kind b0).
    { destruct H.
      - exists b0; auto.
      - exists b0; auto.
      - exists b0; auto.
      - unfold set_moved. rewrite lookup_set_live_to. rewrite Gy.
        destruct (String.eqb y y0); simpl; eexists; repeat split; eauto. }
    destruct E1 as [b1 [E1 [T1 K1]]]. rewrite E1.
    destruct (String.eqb y x); simpl; eexists; repeat split; eauto;
      simpl; rewrite ?rekind_twice; congruence.
  - destruct (proj1 (ty_expr_shape P) _ _ _ _ H _ _ Gy) as [b' [E [T [K _]]]].
    exists b'. rewrite K; auto.
  - unfold set_moved. rewrite lookup_set_live_to. rewrite Gy.
    destruct (String.eqb y x); simpl; eexists; repeat split; eauto.
Qed.

(* ------------------------------------------------------------------ *)
(* The runtime invariant                                               *)
(* ------------------------------------------------------------------ *)

(* Every stored value has its slot's type. *)
Definition heap_ok (H : heap) : Prop :=
  forall l t v, nth_error H l = Some (t, Some v) -> val_ty v = t.

(* A live loan local holds a loan of one of its sources, and that
   source's slot holds a value (it was neither moved nor killed). A
   `lend mut` loan points at a writable slot. *)
Definition refs_ok (G : ctx) (F : frame) (H : heap) : Prop :=
  forall x b mm t, lookup x G = Some b -> b_live b = true -> b_ty b = TRef mm t ->
    exists s y sy v, lookup x F = Some s /\
      nth_error H (s_loc s) = Some (TRef mm t, Some (VRef mm t (s_loc sy))) /\
      In y (srcs_of (b_kind b)) /\ lookup y F = Some sy /\
      nth_error H (s_loc sy) = Some (t, Some v) /\ is_ref t = false /\
      (mm = true -> s_writable sy = true).

(* A frame matches a context: each binding has a slot with the right
   permissions and type, a live binding's slot holds a value, owned
   slots sit at or above [base] (the heap size when this task was
   entered), an exclusive slot is reached by one binding only, and live
   loans point at live sources. *)
Definition wf_frame (G : ctx) (F : frame) (H : heap) (base : nat) : Prop :=
  base <= length H /\
  NoDup (map fst F) /\
  (forall x, lookup x G = None -> lookup x F = None) /\
  (forall x b, lookup x G = Some b -> exists s ov,
      lookup x F = Some s /\
      s_writable s = writable (b_kind b) /\
      s_movable s = movable (b_kind b) /\
      nth_error H (s_loc s) = Some (b_ty b, ov) /\
      (b_live b = true -> ov <> None) /\
      (movable (b_kind b) = true -> base <= s_loc s)) /\
  (forall x s, lookup x F = Some s -> slot_exclusive s = true ->
      count_occ Nat.eq_dec (frame_locs F) (s_loc s) = 1) /\
  refs_ok G F H.

(* How the heap may change while a task runs: slots never disappear or
   change type, slots below [base] (the callers' slots) that hold a
   value still hold one, and the callers' loan slots do not change. *)
Definition preserve (base : nat) (H H' : heap) : Prop :=
  forall l t ov, nth_error H l = Some (t, ov) ->
    exists ov', nth_error H' l = Some (t, ov') /\ (l < base -> ov <> None -> ov' <> None) /\
      (l < base -> is_ref t = true -> ov' = ov).

(* An expression changes no loan slot. *)
Definition refs_kept (H H' : heap) : Prop :=
  forall l mm t ov, nth_error H l = Some (TRef mm t, ov) -> nth_error H' l = Some (TRef mm t, ov).

Lemma refs_kept_refl H : refs_kept H H.
Proof. intros l mm t ov E; auto. Qed.

Lemma refs_kept_trans H1 H2 H3 : refs_kept H1 H2 -> refs_kept H2 H3 -> refs_kept H1 H3.
Proof. intros A B l mm t ov E; auto. Qed.

Lemma preserve_refl b H : preserve b H H.
Proof. intros l t ov E. exists ov; auto. Qed.

Lemma preserve_trans b H1 H2 H3 :
  preserve b H1 H2 -> preserve b H2 H3 -> preserve b H1 H3.
Proof.
  intros A B l t ov E. destruct (A _ _ _ E) as [o2 [E2 [L2 R2]]].
  destruct (B _ _ _ E2) as [o3 [E3 [L3 R3]]]. exists o3; split; [auto|split].
  - intros; apply L3; auto.
  - intros Lt R. rewrite R3, R2; auto.
Qed.

Lemma preserve_weaken b b' H H' : b' <= b -> preserve b H H' -> preserve b' H H'.
Proof.
  intros Le A l t ov E. destruct (A _ _ _ E) as [o [E' [L R]]]. exists o; split; [auto|split].
  - intros; apply L; auto; lia.
  - intros; apply R; auto; lia.
Qed.

Lemma preserve_app b H cs : preserve b H (H ++ cs).
Proof.
  intros l t ov E. exists ov; split; auto.
  rewrite nth_error_app1; auto. eapply nth_some_lt; eauto.
Qed.

Lemma preserve_length b H H' : preserve b H H' -> length H <= length H'.
Proof.
  intros A. destruct (length H) eqn:L; [lia|].
  destruct (nth_error H n) as [[t ov]|] eqn:E.
  - destruct (A _ _ _ E) as [o [E' _]]. apply nth_some_lt in E'. lia.
  - apply nth_error_None in E. lia.
Qed.

Lemma refs_kept_of_preserve H H' : preserve (length H) H H' -> refs_kept H H'.
Proof.
  intros A l mm t ov E. destruct (A _ _ _ E) as [o [E' [_ R]]].
  rewrite R in E'; auto. eapply nth_some_lt; eauto.
Qed.

Lemma refs_kept_upd H l t ov ov' :
  nth_error H l = Some (t, ov) -> is_ref t = false -> refs_kept H (upd H l (t, ov')).
Proof.
  intros N R l' mm t' o E. destruct (Nat.eq_dec l l') as [El|El].
  - exfalso. rewrite <- El in E. pose proof (eq_trans (eq_sym N) E) as X.
    inversion X; subst. discriminate.
  - rewrite (nth_upd_neq H l l' (t, ov') El). exact E.
Qed.

Lemma heap_ok_app H t v : heap_ok H -> val_ty v = t -> heap_ok (H ++ [(t, Some v)]).
Proof.
  intros A E l t' v' N. destruct (Nat.lt_ge_cases l (length H)).
  - rewrite nth_error_app1 in N; eauto.
  - rewrite nth_error_app2 in N; auto. destruct (l - length H) as [|k]; simpl in N.
    + inversion N; subst; auto.
    + destruct k; discriminate.
Qed.

Lemma heap_ok_upd H l t ov : heap_ok H -> (forall v, ov = Some v -> val_ty v = t) ->
  heap_ok (upd H l (t, ov)).
Proof.
  intros A B l' t' v' N. destruct (Nat.eq_dec l l') as [E|E].
  - subst. destruct (Nat.lt_ge_cases l' (length H)).
    + rewrite nth_upd_eq in N; auto. inversion N; subst; auto.
    + apply nth_some_lt in N. rewrite length_upd in N. lia.
  - rewrite nth_upd_neq in N; eauto.
Qed.

Lemma heap_ok_kill n H : heap_ok H -> heap_ok (kill_from n H).
Proof.
  intros A l t v N. destruct (Nat.lt_ge_cases l n).
  - rewrite nth_kill_lt in N; eauto.
  - rewrite nth_kill_ge in N; auto. destruct (nth_error H l); simpl in N; discriminate.
Qed.

Lemma wf_lookup_F G F H base x s :
  wf_frame G F H base -> lookup x F = Some s ->
  exists b ov, lookup x G = Some b /\ nth_error H (s_loc s) = Some (b_ty b, ov) /\
    s_writable s = writable (b_kind b) /\ s_movable s = movable (b_kind b) /\
    (b_live b = true -> ov <> None) /\ (movable (b_kind b) = true -> base <= s_loc s).
Proof.
  intros (Hb & ND & Dom & Bind & Al & Rf) E.
  destruct (lookup x G) as [b|] eqn:Gx.
  - destruct (Bind _ _ Gx) as [s' [ov [Fs [W [M [N [L B]]]]]]].
    rewrite E in Fs; inversion Fs; subst. exists b, ov; repeat split; auto.
  - rewrite (Dom _ Gx) in E; discriminate.
Qed.

Lemma wf_loc_lt G F H base x s :
  wf_frame G F H base -> lookup x F = Some s -> s_loc s < length H.
Proof.
  intros W E. destruct (wf_lookup_F _ _ _ _ _ _ W E) as [b [ov [_ [N _]]]].
  eapply nth_some_lt; eauto.
Qed.

Lemma wf_in_lt G F H base x s :
  wf_frame G F H base -> In (x, s) F -> s_loc s < length H.
Proof.
  intros W I. assert (ND : NoDup (map fst F)) by apply W.
  apply (wf_loc_lt G F H base x s W). apply in_lookup_nodup; auto.
Qed.

Lemma wf_distinct G F H base x y sx sy :
  wf_frame G F H base -> lookup x F = Some sx -> lookup y F = Some sy -> x <> y ->
  slot_exclusive sx = true -> s_loc sx <> s_loc sy.
Proof.
  intros W Ex Ey N X E. destruct W as (_ & _ & _ & _ & Al & _).
  pose proof (Al _ _ Ex X) as C.
  pose proof (two_entries_count F x y sx sy (lookup_in _ _ _ Ex) (lookup_in _ _ _ Ey) N E).
  lia.
Qed.

(* Two slots that hold cells of different types are different slots. *)
Lemma loc_ne_types (H : heap) l1 l2 (c1 c2 : cell) :
  nth_error H l1 = Some c1 -> nth_error H l2 = Some c2 -> fst c1 <> fst c2 -> l1 <> l2.
Proof. intros A B N E. subst. rewrite A in B. inversion B; subst. auto. Qed.

(* A callee run cannot hurt the caller's frame. *)
Lemma wf_preserve G F H H' base :
  wf_frame G F H base -> preserve (length H) H H' -> wf_frame G F H' base.
Proof.
  intros W Pr. pose proof (preserve_length _ _ _ Pr) as Len.
  destruct W as (Hb & ND & Dom & Bind & Al & Rf).
  split; [lia|]. split; [auto|]. split; [auto|]. split; [|split; [auto|]].
  - intros x b Gx. destruct (Bind _ _ Gx) as [s [ov [Fs [Wr [Mv [N [L B]]]]]]].
    destruct (Pr _ _ _ N) as [ov' [N' [L' _]]].
    exists s, ov'. repeat split; auto.
    intros Lv. apply L'; auto. eapply nth_some_lt; eauto.
  - intros x b mm t Gx Lx Tx.
    destruct (Rf _ _ _ _ Gx Lx Tx) as [s [y [sy [v [Fs [Ns [Iy [Fy [Ny [Rt Wy]]]]]]]]]].
    destruct (Pr _ _ _ Ns) as [o1 [N1 [_ R1]]].
    rewrite R1 in N1; [|eapply nth_some_lt; eauto|auto].
    destruct (Pr _ _ _ Ny) as [o2 [N2 [L2 _]]].
    destruct o2 as [v2|]; [|exfalso; apply L2; [eapply nth_some_lt; eauto|discriminate|auto]].
    exists s, y, sy, v2. repeat split; auto.
Qed.

Lemma ty_eqb_refl0 t : ty_eqb t t = true.
Proof. unfold ty_eqb. destruct (ty_eq_dec t t); congruence. Qed.

Ltac splits_simple := repeat split; auto; try discriminate.

(* Split only the top-level conjunctions of the goal, never the
   invariants defined above. *)
Ltac splits := repeat match goal with |- _ /\ _ => split end.

(* ------------------------------------------------------------------ *)
(* Entering a task                                                     *)
(* ------------------------------------------------------------------ *)

Lemma roots_direct G x b : lookup x G = Some b -> is_ref (b_ty b) = false -> roots G x = [x].
Proof. intros E R. unfold roots. rewrite E, R. auto. Qed.

Lemma roots_ref G x b : lookup x G = Some b -> is_ref (b_ty b) = true ->
  roots G x = srcs_of (b_kind b).
Proof. intros E R. unfold roots. rewrite E, R. auto. Qed.

Lemma uses_cons G m x L y :
  uses G ((m, x) :: L) y = (if in_names y (roots G x) then 1 else 0) + uses G L y.
Proof. unfold uses. simpl. destruct (in_names y (roots G x)); simpl; auto. Qed.

Lemma uses_pos G L m x y : In (m, x) L -> In y (roots G x) -> uses G L y >= 1.
Proof.
  induction L as [|[m' x'] L IH]; simpl; [contradiction|].
  intros [E|I] R; rewrite uses_cons.
  - inversion E; subst. apply (proj2 (in_names_iff _ _)) in R. rewrite R. lia.
  - pose proof (IH I R). lia.
Qed.

(* Where a lend argument points: the lent binding's own slot, or, for a
   local holding a loan, the slot of the loan. *)
Definition lend_loc (G : ctx) (F : frame) (H : heap) (m : bool) (x : name) (t : ty)
    (l : nat) : Prop :=
  exists b s, lookup x G = Some b /\ lookup x F = Some s /\
   ((is_ref (b_ty b) = false /\ b_ty b = t /\ l = s_loc s /\
       (m = true -> writable (b_kind b) = true)) \/
    (exists mm, b_ty b = TRef mm t /\
       nth_error H (s_loc s) = Some (TRef mm t, Some (VRef mm t l)) /\
       (m = true -> mm = true))).

Lemma lend_loc_move G G' F H H' m x t l :
  keeps_shape G G' -> refs_kept H H' -> lend_loc G F H m x t l -> lend_loc G' F H' m x t l.
Proof.
  intros K R [b [s [Gx [Fx C]]]]. destruct (K _ _ Gx) as [b' [Gx' [Tb [Kb _]]]].
  exists b', s. split; [auto|]. split; [auto|]. rewrite Tb, Kb.
  destruct C as [C|[mm [T [N M]]]]; [left; auto|right; exists mm; auto].
Qed.

(* A live lend argument reaches a root of the lent name, whose slot holds
   a value; a lend mut argument reaches a writable root. *)
Lemma lend_root G F H base m x t l :
  wf_frame G F H base -> lend_loc G F H m x t l -> live_in G x = true ->
  exists r sr v, In r (roots G x) /\ lookup r F = Some sr /\ s_loc sr = l /\
    nth_error H l = Some (t, Some v) /\ (m = true -> s_writable sr = true).
Proof.
  intros W [b [s [Gx [Fx C]]]] Lv. unfold live_in in Lv. rewrite Gx in Lv.
  pose proof W as (_ & _ & _ & Bind & _ & Rf).
  destruct C as [[R [T [El Wm]]]|[mm [T [N M]]]].
  - destruct (Bind _ _ Gx) as [s' [ov [Fs [Ws [_ [Ns [Ls _]]]]]]].
    rewrite Fx in Fs; inversion Fs; subst s'.
    destruct ov as [v|]; [|exfalso; apply Ls; auto].
    exists x, s, v. rewrite (roots_direct _ _ _ Gx R). subst t l.
    split; [left; auto|]. split; [auto|]. split; [auto|]. split; [auto|].
    intros M; rewrite Ws; auto.
  - destruct (Rf _ _ _ _ Gx Lv T) as [s' [y [sy [v [Fs [Ns [Iy [Fy [Ny [Rt Wy]]]]]]]]]].
    rewrite Fx in Fs; inversion Fs; subst s'. rewrite N in Ns. inversion Ns; subst l.
    exists y, sy, v. rewrite (roots_ref _ _ _ Gx) by (rewrite T; auto).
    repeat split; auto.
Qed.

(* What evaluated arguments look like, next to the parameters they feed
   and the names they lend. *)
Inductive args_rel (G : ctx) (F : frame) (H : heap) : list param -> list aval -> lent -> Prop :=
| AR_Nil : args_rel G F H [] [] []
| AR_Val p ps v avs L :
    p_mode p = ByVal -> val_ty v = p_ty p ->
    args_rel G F H ps avs L -> args_rel G F H (p :: ps) (AV v :: avs) L
| AR_Lend p ps x l avs L :
    p_mode p = Lend -> lend_loc G F H false x (p_ty p) l ->
    args_rel G F H ps avs L -> args_rel G F H (p :: ps) (AL l :: avs) ((false, x) :: L)
| AR_LendMut p ps x l avs L :
    p_mode p = LendMut -> lend_loc G F H true x (p_ty p) l ->
    args_rel G F H ps avs L -> args_rel G F H (p :: ps) (ALM l :: avs) ((true, x) :: L).

Lemma args_rel_move G G' F H H' ps avs L :
  keeps_shape G G' -> refs_kept H H' -> args_rel G F H ps avs L -> args_rel G' F H' ps avs L.
Proof.
  intros K R A. induction A; econstructor; eauto using lend_loc_move.
Qed.

Inductive uniq_frame : frame -> Prop :=
| UF_nil : uniq_frame []
| UF_cons x s F :
    (slot_exclusive s = true -> ~ In (s_loc s) (frame_locs F)) ->
    (forall y s', In (y, s') F -> slot_exclusive s' = true -> s_loc s' <> s_loc s) ->
    uniq_frame F -> uniq_frame ((x, s) :: F).

Lemma uniq_count F :
  uniq_frame F -> forall e, In e F -> slot_exclusive (snd e) = true ->
  count_occ Nat.eq_dec (frame_locs F) (s_loc (snd e)) = 1.
Proof.
  induction 1 as [|x s F A B U IH]; simpl; [contradiction|].
  intros [y s'] [E|I] X; simpl in *.
  - inversion E; subst. destruct (Nat.eq_dec (s_loc s') (s_loc s')); [|congruence].
    rewrite (proj1 (count_occ_not_In _ _ _) (A X)). auto.
  - destruct (Nat.eq_dec (s_loc s) (s_loc s')) as [E|E].
    + exfalso. apply (B _ _ I X). auto.
    + apply (IH (y, s')); auto.
Qed.

Lemma uniq_unique F : uniq_frame F -> frame_unique F = true.
Proof.
  intros U. unfold frame_unique. apply forallb_forall. intros e I.
  destruct (slot_exclusive (snd e)) eqn:X; auto.
  apply Nat.eqb_eq. apply uniq_count; auto.
Qed.

(* Two lends of one call reach different slots when either is a lend
   mut: a lend mut's roots are reached by no other lend of the call. *)
Lemma lend_roots_apart G F H base L m x r sr m' x' r' sr' :
  wf_frame G F H base ->
  (forall a y, In (true, a) ((m, x) :: L) -> In y (roots G a) -> uses G ((m, x) :: L) y = 1) ->
  In r (roots G x) -> lookup r F = Some sr ->
  In (m', x') L -> In r' (roots G x') -> lookup r' F = Some sr' ->
  (m = true /\ s_writable sr = true) \/ (m' = true /\ s_writable sr' = true) ->
  s_loc sr <> s_loc sr'.
Proof.
  intros W HC Ir Fr I' Ir' Fr' [[Mt Ws]|[Mt Ws]]; subst.
  - pose proof (HC x r (or_introl eq_refl) Ir) as U. rewrite uses_cons in U.
    apply (proj2 (in_names_iff _ _)) in Ir. rewrite Ir in U.
    assert (Nr : r <> r').
    { intros E; subst. pose proof (uses_pos G L _ _ _ I' Ir'). lia. }
    apply (wf_distinct _ _ _ _ _ _ _ _ W Fr Fr' Nr).
    unfold slot_exclusive. rewrite Ws; auto.
  - pose proof (HC x' r' (or_intror I') Ir') as U. rewrite uses_cons in U.
    pose proof (uses_pos G L _ _ _ I' Ir').
    assert (Nr : r' <> r).
    { intros E; subst. apply (proj2 (in_names_iff _ _)) in Ir. rewrite Ir in U. lia. }
    intros E. symmetry in E. revert E.
    apply (wf_distinct _ _ _ _ _ _ _ _ W Fr' Fr Nr).
    unfold slot_exclusive. rewrite Ws; auto.
Qed.

Lemma uses_tail G m x L :
  (forall a y, In (true, a) ((m, x) :: L) -> In y (roots G a) -> uses G ((m, x) :: L) y = 1) ->
  (forall a y, In (true, a) L -> In y (roots G a) -> uses G L y = 1).
Proof.
  intros HC a y I R. pose proof (HC a y (or_intror I) R) as U. rewrite uses_cons in U.
  pose proof (uses_pos G L _ _ _ I R). destruct (in_names y (roots G x)); lia.
Qed.

Definition callee_entry (G : ctx) (F : frame) (L : lent) (base : nat) (e : name * slot) : Prop :=
  (s_movable (snd e) = true /\ base <= s_loc (snd e)) \/
  (s_movable (snd e) = false /\ exists m x r sr,
     In (m, x) L /\ In r (roots G x) /\ lookup r F = Some sr /\
     s_loc sr = s_loc (snd e) /\ s_writable (snd e) = m /\ (m = true -> s_writable sr = true)).

Lemma bind_gen G F H1 base ps avs L :
  args_rel G F H1 ps avs L -> wf_frame G F H1 base ->
  (forall m x, In (m, x) L -> live_in G x = true) ->
  (forall x y, In (true, x) L -> In y (roots G x) -> uses G L y = 1) ->
  forall Hc, (forall l c, nth_error H1 l = Some c -> nth_error Hc l = Some c) ->
  length H1 <= length Hc -> heap_ok Hc ->
  exists Fc H2,
    bind_params ps avs Hc = Some (Fc, H2) /\
    (exists cs, H2 = Hc ++ cs) /\ heap_ok H2 /\
    map fst Fc = map p_name ps /\
    uniq_frame Fc /\
    (forall e, In e Fc -> callee_entry G F L (length Hc) e) /\
    (forall x b, lookup x (params_ctx ps) = Some b -> exists s v,
        lookup x Fc = Some s /\ s_writable s = writable (b_kind b) /\
        s_movable s = movable (b_kind b) /\
        nth_error H2 (s_loc s) = Some (b_ty b, Some v) /\
        (movable (b_kind b) = true -> length Hc <= s_loc s)).
Proof.
  intros R W.
  induction R as [|p ps v avs L Hm Hv R IHR
                 |p ps x l avs L Hm LL R IHR
                 |p ps x l avs L Hm LL R IHR];
    intros HL HC Hc Pre Len HO.
  - exists [], Hc. simpl. repeat split; auto.
    + exists []. rewrite app_nil_r; auto.
    + constructor.
    + intros e [].
    + intros x b E; discriminate.
  - (* by value: a fresh owned slot *)
    destruct (IHR HL HC (Hc ++ [(p_ty p, Some v)])) as
      [Fc [H2 [B [[cs Ecs] [HO2 [Nm [U [Cl Pm]]]]]]]].
    { intros l c N. rewrite nth_error_app1; auto. eapply nth_some_lt; eauto. }
    { rewrite app_length; simpl; lia. }
    { apply heap_ok_app; auto. }
    exists ((p_name p, mkSlot (length Hc) true true) :: Fc), H2.
    simpl. rewrite Hm, Hv. unfold ty_eqb. destruct (ty_eq_dec (p_ty p) (p_ty p)) as [TyEq|TyNe]; [|congruence].
    rewrite B. rewrite app_length in Cl; simpl in Cl.
    split; [auto|]. split; [exists ((p_ty p, Some v) :: cs); rewrite Ecs, <- app_assoc; auto|].
    split; [auto|]. split; [simpl; rewrite Nm; auto|]. split.
    + constructor; auto.
      * intros _ I. apply in_map_iff in I. destruct I as [e [Le Ie]]. simpl in Le.
        destruct (Cl e Ie) as [[_ Ge]|[_ [m [y [r [sr [_ [_ [Fr [Ls _]]]]]]]]]]; [lia|].
        pose proof (wf_loc_lt _ _ _ _ _ _ W Fr). lia.
      * intros y s' I _. destruct (Cl _ I) as [[_ Ge]|[_ [m [z [r [sr [_ [_ [Fr [Ls _]]]]]]]]]];
          simpl in *; [lia|]. pose proof (wf_loc_lt _ _ _ _ _ _ W Fr). lia.
    + split.
      * intros e [E|I]; [subst; left; simpl; auto|].
        destruct (Cl e I) as [[M Ge]|R2]; [left; split; auto; lia|right; auto].
      * intros x b Px. unfold params_ctx in Px; simpl in Px.
        revert Px; destruct (String.eqb_spec x (p_name p)); intros Px.
        -- inversion Px; subst; simpl. try rewrite Hm. exists (mkSlot (length Hc) true true), v.
           simpl. repeat split; auto. try rewrite Ecs. rewrite <- app_assoc.
           rewrite nth_error_app2; [|lia]. rewrite Nat.sub_diag. auto.
        -- destruct (Pm _ _ Px) as [s [v' [Fs [Wr [Mv [N Ge]]]]]].
           exists s, v'. repeat split; auto. intros M; pose proof (Ge M) as G2; rewrite app_length in G2; simpl in G2; lia.
  - (* lend: the root's slot, shared *)
    destruct (lend_root _ _ _ _ _ _ _ _ W LL (HL false x (or_introl eq_refl))) as
      [r [sr [v0 [Ir [Fr [El [Nl Wr]]]]]]].
    destruct (IHR (fun m y I => HL m y (or_intror I)) (uses_tail _ _ _ _ HC) Hc Pre Len HO) as
      [Fc [H2 [B [[cs Ecs] [HO2 [Nm [U [Cl Pm]]]]]]]].
    exists ((p_name p, mkSlot l false false) :: Fc), H2.
    simpl. rewrite Hm. rewrite (Pre _ _ Nl). rewrite ty_eqb_refl0. rewrite B.
    pose proof (nth_some_lt _ _ _ Nl) as LtN.
    split; [auto|]. split; [exists cs; auto|]. split; [auto|].
    split; [simpl; rewrite Nm; auto|]. split.
    + constructor; [simpl; discriminate|..|auto].
      intros y s' I X. simpl.
      destruct (Cl _ I) as [[_ Ge]|[Mf [m [z [r' [sr' [Iz [Ir' [Fr' [Ls [Wm Wr']]]]]]]]]]]; simpl in *; [lia|].
      unfold slot_exclusive in X. rewrite Mf, orb_false_r in X.
      assert (Em : m = true) by congruence. subst m.
      rewrite <- Ls, <- El. intros E. symmetry in E. revert E.
      apply (lend_roots_apart _ _ _ _ _ _ _ _ _ _ _ _ _ W HC Ir Fr Iz Ir' Fr').
      right; split; auto.
    + split.
      * intros e [E|I]; [subst; right; simpl; split; auto; exists false, x, r, sr; repeat split; auto; discriminate|].
        destruct (Cl e I) as [L1|[M [m [y [r1 [s1 [I1 R1]]]]]]]; [left; auto|].
        right; split; auto. exists m, y, r1, s1; split; [right|]; auto.
      * intros y b' Py. unfold params_ctx in Py; simpl in Py.
        revert Py; destruct (String.eqb_spec y (p_name p)); intros Py.
        -- inversion Py; subst; simpl. try rewrite Hm. exists (mkSlot (s_loc sr) false false), v0.
           simpl. repeat split; auto; try discriminate. try rewrite Ecs.
           rewrite nth_error_app1; [|lia]. rewrite (Pre _ _ Nl). auto.
        -- apply Pm; auto.
  - (* lend mut: the root's slot, exclusive *)
    destruct (lend_root _ _ _ _ _ _ _ _ W LL (HL true x (or_introl eq_refl))) as
      [r [sr [v0 [Ir [Fr [El [Nl Wr]]]]]]].
    specialize (Wr eq_refl).
    destruct (IHR (fun m y I => HL m y (or_intror I)) (uses_tail _ _ _ _ HC) Hc Pre Len HO) as
      [Fc [H2' [B [[cs Ecs] [HO2 [Nm [U [Cl Pm]]]]]]]].
    exists ((p_name p, mkSlot l true false) :: Fc), H2'.
    simpl. rewrite Hm. rewrite (Pre _ _ Nl). rewrite ty_eqb_refl0. rewrite B.
    pose proof (nth_some_lt _ _ _ Nl) as LtN.
    assert (Away : forall e, In e Fc -> s_loc (snd e) <> l).
    { intros e I. destruct (Cl _ I) as [[_ Ge]|[Mf [m [z [r' [sr' [Iz [Ir' [Fr' [Ls [Wm Wr']]]]]]]]]]]; [lia|].
      rewrite <- Ls, <- El. intros E. symmetry in E. revert E.
      apply (lend_roots_apart _ _ _ _ _ _ _ _ _ _ _ _ _ W HC Ir Fr Iz Ir' Fr').
      left; split; auto. }
    split; [auto|]. split; [exists cs; auto|]. split; [auto|].
    split; [simpl; rewrite Nm; auto|]. split.
    + constructor; [|intros y s' I _; apply (Away (y, s') I)|auto].
      simpl. intros _ I. apply in_map_iff in I. destruct I as [e [Le Ie]].
      apply (Away e Ie); auto.
    + split.
      * intros e [E|I]; [subst; right; simpl; split; auto; exists true, x, r, sr; repeat split; auto|].
        destruct (Cl e I) as [L1|[M [m [y [r1 [s1 [I1 R1]]]]]]]; [left; auto|].
        right; split; auto. exists m, y, r1, s1; split; [right|]; auto.
      * intros y b' Py. unfold params_ctx in Py; simpl in Py.
        revert Py; destruct (String.eqb_spec y (p_name p)); intros Py.
        -- inversion Py; subst; simpl. try rewrite Hm. exists (mkSlot (s_loc sr) true false), v0.
           simpl. repeat split; auto; try discriminate. try rewrite Ecs.
           rewrite nth_error_app1; [|lia]. rewrite (Pre _ _ Nl). auto.
        -- apply Pm; auto.
Qed.

Lemma params_ctx_names ps : map fst (params_ctx ps) = map p_name ps.
Proof. unfold params_ctx. rewrite map_map. simpl. auto. Qed.

Lemma params_ctx_nonref ps x b :
  forallb (fun p => negb (is_ref (p_ty p))) ps = true ->
  lookup x (params_ctx ps) = Some b -> is_ref (b_ty b) = false.
Proof.
  induction ps as [|p ps IH]; simpl; [discriminate|].
  intros A. apply andb_prop in A. destruct A as [A1 A2].
  destruct (String.eqb x (p_name p)); intros E.
  - inversion E; subst; simpl. destruct (is_ref (p_ty p)); simpl in *; congruence.
  - apply IH; auto.
Qed.

(* Entering a task with arguments the rules accepted: the callee frame
   is built, passes the alias check, and matches the parameters. *)
Lemma enter_task G F H1 base ps avs L :
  args_rel G F H1 ps avs L -> wf_frame G F H1 base -> heap_ok H1 ->
  lent_ok G L -> NoDup (map p_name ps) ->
  forallb (fun p => negb (is_ref (p_ty p))) ps = true ->
  exists Fc H2,
    bind_params ps avs H1 = Some (Fc, H2) /\ frame_unique Fc = true /\
    wf_frame (params_ctx ps) Fc H2 (length H1) /\ heap_ok H2 /\
    (exists cs, H2 = H1 ++ cs).
Proof.
  intros R W HO [HL HC] ND NR.
  destruct (bind_gen G F H1 base ps avs L R W HL HC H1 (fun l c N => N)
              (le_n _) HO) as [Fc [H2 [B [[cs Ecs] [HO2 [Nm [U [Cl Pm]]]]]]]].
  exists Fc, H2. split; [auto|]. split; [apply uniq_unique; auto|].
  split; [|split; [auto|exists cs; auto]].
  subst H2. split; [rewrite app_length; lia|].
  split; [rewrite Nm; auto|]. split.
  - intros x N. apply (lookup_same_keys x (params_ctx ps) Fc); auto.
    rewrite params_ctx_names, Nm; auto.
  - split; [|split].
    + intros x b Px. destruct (Pm _ _ Px) as [s [v [Fs [Wr [Mv [N Ge]]]]]].
      exists s, (Some v). repeat split; auto; discriminate.
    + intros x s Fs X. pose proof (uniq_count Fc U (x, s) (lookup_in _ _ _ Fs) X). auto.
    + intros x b mm t Px _ T. pose proof (params_ctx_nonref _ _ _ NR Px) as R0.
      rewrite T in R0; discriminate.
Qed.

(* ------------------------------------------------------------------ *)
(* What each step does to the invariant                                *)
(* ------------------------------------------------------------------ *)

Lemma lookup_set_moved_neq G x y : y <> x -> lookup y (set_moved G x) = lookup y G.
Proof.
  intros N. unfold set_moved. rewrite lookup_set_live_to.
  destruct (String.eqb_spec y x); congruence.
Qed.

(* Moving out of (or ending) x: its slot is emptied. Nothing live
   borrows x. *)
Lemma wf_move G F H base x b s t ov :
  wf_frame G F H base -> lookup x G = Some b -> movable (b_kind b) = true ->
  loans_on G x false = false ->
  lookup x F = Some s -> nth_error H (s_loc s) = Some (t, ov) ->
  wf_frame (set_moved G x) F (upd H (s_loc s) (t, None)) base /\
  preserve base H (upd H (s_loc s) (t, None)).
Proof.
  intros W Gx Mx Lo Fx N.
  pose proof W as (Hb & ND & Dom & Bind & Al & Rf).
  destruct (Bind _ _ Gx) as [s0 [ov0 [Fs0 [Wr0 [Mv0 [N0 [L0 B0]]]]]]].
  rewrite Fx in Fs0; inversion Fs0; subst s0.
  rewrite N in N0; inversion N0; subst t ov0.
  assert (Xs : slot_exclusive s = true) by (unfold slot_exclusive; rewrite Mv0, Mx, orb_true_r; auto).
  assert (Lt : s_loc s < length H) by (eapply nth_some_lt; eauto).
  assert (Away : forall y sy, y <> x -> lookup y F = Some sy -> s_loc sy <> s_loc s).
  { intros y sy Ny Fy E. symmetry in E. revert E.
    apply (wf_distinct _ _ _ _ _ _ _ _ W Fx Fy); auto. }
  split.
  - split; [rewrite length_upd; auto|]. split; [auto|]. split; [|split; [|split; [auto|]]].
    + intros y Ny. apply Dom. unfold set_moved in Ny. rewrite lookup_set_live_to in Ny.
      destruct (String.eqb y x); [destruct (lookup y G); [discriminate|auto]|auto].
    + intros y b' Gy. unfold set_moved in Gy. rewrite lookup_set_live_to in Gy.
      destruct (String.eqb_spec y x) as [E|E].
      * subst y. rewrite Gx in Gy. simpl in Gy. inversion Gy; subst b'. simpl.
        exists s, None. repeat split; auto. rewrite nth_upd_eq; auto.
        intros D; discriminate.
      * destruct (Bind _ _ Gy) as [sy [ovy [Fy [Wy [My [Ny [Ly By]]]]]]].
        exists sy, ovy. repeat split; auto.
        rewrite nth_upd_neq; auto. intros E'; apply (Away y sy E Fy); auto.
    + intros z bz mm t' Gz Lz Tz.
      destruct (String.eqb_spec z x) as [E|E].
      * subst z. unfold set_moved in Gz. rewrite lookup_set_live_to, String.eqb_refl, Gx in Gz.
        simpl in Gz. inversion Gz; subst bz. simpl in Lz; discriminate.
      * rewrite lookup_set_moved_neq in Gz by auto.
        destruct (Rf _ _ _ _ Gz Lz Tz) as [sz [y [sy [v [Fz [Nz [Iy [Fy [Ny [Rt Wy]]]]]]]]]].
        assert (Yx : y <> x) by (intros ->; apply (loans_none _ _ _ _ Lo Gz Lz Iy)).
        exists sz, y, sy, v. repeat split; auto.
        -- rewrite nth_upd_neq; auto. intros E'; apply (Away z sz E Fz); auto.
        -- rewrite nth_upd_neq; auto. intros E'; apply (Away y sy Yx Fy); auto.
  - intros l t' ov' E. destruct (Nat.eq_dec (s_loc s) l) as [El|El].
    + subst l. rewrite N in E; inversion E; subst. exists None. split.
      * rewrite nth_upd_eq; auto.
      * pose proof (B0 Mx). split; intros Lb; lia.
    + exists ov'. rewrite nth_upd_neq; auto.
Qed.

(* Writing a plain (non-loan) value into a slot of its type. *)
Lemma wf_write G F H base l t ov v :
  wf_frame G F H base -> nth_error H l = Some (t, ov) -> val_ty v = t -> is_ref t = false ->
  wf_frame G F (upd H l (t, Some v)) base /\ preserve base H (upd H l (t, Some v)).
Proof.
  intros W N Tv R. pose proof W as (Hb & ND & Dom & Bind & Al & Rf).
  assert (Lt : l < length H) by (eapply nth_some_lt; eauto).
  split.
  - split; [rewrite length_upd; auto|]. split; [auto|]. split; [auto|].
    split; [|split; [auto|]].
    + intros y b Gy. destruct (Bind _ _ Gy) as [sy [ovy [Fy [Wy [My [Ny [Ly By]]]]]]].
      destruct (Nat.eq_dec l (s_loc sy)) as [E|E].
      * subst l. rewrite N in Ny; inversion Ny; subst.
        exists sy, (Some v). repeat split; auto; [|discriminate].
        rewrite nth_upd_eq; auto.
      * exists sy, ovy. repeat split; auto. rewrite nth_upd_neq; auto.
    + intros z bz mm t' Gz Lz Tz.
      destruct (Rf _ _ _ _ Gz Lz Tz) as [sz [y [sy [v0 [Fz [Nz [Iy [Fy [Ny [Rt Wy]]]]]]]]]].
      assert (Ez : l <> s_loc sz).
      { apply (loc_ne_types H l (s_loc sz) (t, ov) (TRef mm t', Some (VRef mm t' (s_loc sy))) N Nz).
        simpl. intros ->. discriminate. }
      destruct (Nat.eq_dec l (s_loc sy)) as [E|E].
      * exists sz, y, sy, v. rewrite nth_upd_neq by auto. subst l.
        rewrite N in Ny; inversion Ny; subst. repeat split; auto.
        rewrite nth_upd_eq; auto.
      * exists sz, y, sy, v0. repeat split; auto; rewrite nth_upd_neq; auto.
  - intros l' t' ov' E. destruct (Nat.eq_dec l l') as [El|El].
    + subst l'. rewrite N in E; inversion E; subst. exists (Some v).
      rewrite nth_upd_eq; auto. split; [auto|]. split; [intros _ _; discriminate|].
      intros _ R'; congruence.
    + exists ov'. rewrite nth_upd_neq; auto.
Qed.

Lemma wf_set_live G F H base x b :
  wf_frame G F H base -> lookup x G = Some b -> is_ref (b_ty b) = false ->
  (forall s, lookup x F = Some s -> exists t v, nth_error H (s_loc s) = Some (t, Some v)) ->
  wf_frame (set_live G x) F H base.
Proof.
  intros W Gx R V. pose proof W as (Hb & ND & Dom & Bind & Al & Rf).
  split; [auto|]. split; [auto|]. split; [|split; [|split; [auto|]]].
  - intros y Ny. apply Dom. unfold set_live in Ny. rewrite lookup_set_live_to in Ny.
    destruct (String.eqb y x); [destruct (lookup y G); [discriminate|auto]|auto].
  - intros y b' Gy. unfold set_live in Gy. rewrite lookup_set_live_to in Gy.
    destruct (String.eqb_spec y x) as [E|E].
    + subst y. rewrite Gx in Gy. simpl in Gy. inversion Gy; subst b'. simpl.
      destruct (Bind _ _ Gx) as [s [ov [Fs [Ws [Ms [Ns [Ls Bs]]]]]]].
      destruct (V _ Fs) as [t [v Nv]]. rewrite Nv in Ns; inversion Ns; subst.
      exists s, (Some v). repeat split; auto; discriminate.
    + apply Bind; auto.
  - intros z bz mm t Gz Lz Tz. unfold set_live in Gz. rewrite lookup_set_live_to in Gz.
    destruct (String.eqb_spec z x) as [E|E].
    + subst z. rewrite Gx in Gz. simpl in Gz. inversion Gz; subst bz. simpl in Tz.
      rewrite Tz in R; discriminate.
    + apply (Rf _ _ _ _ Gz Lz Tz).
Qed.

(* What a new loan value points at. *)
Definition loan_into (F : frame) (H : heap) (Sr : list name) (mm : bool) (t : ty) (v : val)
    : Prop :=
  exists y sy v0, v = VRef mm t (s_loc sy) /\ In y Sr /\ lookup y F = Some sy /\
    nth_error H (s_loc sy) = Some (t, Some v0) /\ is_ref t = false /\
    (mm = true -> s_writable sy = true).

Lemma wf_let_gen G F H base x k t v :
  wf_frame G F H base -> lookup x G = None -> movable k = true -> val_ty v = t ->
  (forall mm t', t = TRef mm t' -> loan_into F H (srcs_of k) mm t' v) ->
  wf_frame ((x, mkBinding t k true) :: G)
           ((x, mkSlot (length H) (writable k) true) :: F)
           (H ++ [(t, Some v)]) base.
Proof.
  intros W Gx Mk Tv Ln. pose proof W as (Hb & ND & Dom & Bind & Al & Rf).
  pose proof (Dom _ Gx) as Fx.
  assert (NotIn : ~ In (length H) (frame_locs F)).
  { intros I. apply in_map_iff in I. destruct I as [[y s] [E I]]. simpl in E.
    pose proof (wf_in_lt _ _ _ _ _ _ W I). lia. }
  assert (Old : forall l c, nth_error H l = Some c -> nth_error (H ++ [(t, Some v)]) l = Some c).
  { intros l c N. rewrite nth_error_app1; auto. eapply nth_some_lt; eauto. }
  assert (NE : nth_error (H ++ [(t, Some v)]) (length H) = Some (t, Some v))
    by (rewrite nth_error_app2; [rewrite Nat.sub_diag; auto|lia]).
  split; [rewrite app_length; lia|]. split.
  { simpl. constructor; auto. apply lookup_none_notin; auto. }
  split; [|split; [|split]].
  - intros y. simpl. destruct (String.eqb y x); [discriminate|auto].
  - intros y b. simpl. destruct (String.eqb_spec y x) as [E|E].
    + intros Eb; inversion Eb; subst. simpl.
      exists (mkSlot (length H) (writable k) true), (Some v).
      simpl. repeat split; auto; try discriminate; try (intros _; lia).
    + intros Gy. destruct (Bind _ _ Gy) as [s [ov [Fs [Ws [Ms [Ns [Ls Bs]]]]]]].
      exists s, ov. repeat split; auto.
  - intros y s. simpl. destruct (String.eqb_spec y x) as [E|E].
    + intros Es _; inversion Es; subst. simpl.
      destruct (Nat.eq_dec (length H) (length H)); [|congruence].
      rewrite (proj1 (count_occ_not_In _ _ _) NotIn). auto.
    + intros Fy X. simpl. pose proof (wf_loc_lt _ _ _ _ _ _ W Fy).
      destruct (Nat.eq_dec (length H) (s_loc s)); [lia|]. apply (Al y s Fy X).
  - intros z bz mm t' Gz Lz Tz. simpl in Gz.
    destruct (String.eqb_spec z x) as [E|E].
    + subst z. inversion Gz; subst bz. simpl in Tz. subst t.
      destruct (Ln mm t' Tz) as [y [sy [v0 [Ev [Iy [Fy [Ny [Rt Wy]]]]]]]].
      assert (Yx : y <> x) by (intros ->; congruence).
      exists (mkSlot (length H) (writable k) true), y, sy, v0. simpl.
      rewrite String.eqb_refl. destruct (String.eqb_spec y x); [congruence|].
      subst v. repeat split; auto.
    + destruct (Rf _ _ _ _ Gz Lz Tz) as [sz [y [sy [v0 [Fz [Nz [Iy [Fy [Ny [Rt Wy]]]]]]]]]].
      assert (Yx : y <> x) by (intros ->; congruence).
      exists sz, y, sy, v0. simpl.
      destruct (String.eqb_spec z x); [congruence|].
      destruct (String.eqb_spec y x); [congruence|].
      repeat split; auto.
Qed.

(* Rebinding the loan local x to a new loan. *)
Lemma wf_setref G F H base x b sx Sr mm t v m0 Sr0 :
  wf_frame G F H base -> lookup x G = Some b -> b_ty b = TRef mm t ->
  b_kind b = KRef m0 Sr0 -> lookup x F = Some sx ->
  loan_into F H Sr mm t v ->
  wf_frame (set_ref G x Sr) F (upd H (s_loc sx) (TRef mm t, Some v)) base /\
  preserve base H (upd H (s_loc sx) (TRef mm t, Some v)).
Proof.
  intros W Gx Tb Kx Fx Ln.
  assert (Mx : movable (b_kind b) = true) by (rewrite Kx; auto).
  pose proof W as (Hb & ND & Dom & Bind & Al & Rf).
  destruct (Bind _ _ Gx) as [s0 [ov0 [Fs0 [Wr0 [Mv0 [N0 [L0 B0]]]]]]].
  rewrite Fx in Fs0; inversion Fs0; subst s0. rewrite Tb in N0.
  assert (Xs : slot_exclusive sx = true) by (unfold slot_exclusive; rewrite Mv0, Mx, orb_true_r; auto).
  assert (Lt : s_loc sx < length H) by (eapply nth_some_lt; eauto).
  assert (Away : forall y sy, y <> x -> lookup y F = Some sy -> s_loc sy <> s_loc sx).
  { intros y sy Ny Fy E. symmetry in E. revert E.
    apply (wf_distinct _ _ _ _ _ _ _ _ W Fx Fy); auto. }
  destruct Ln as [y [sy [v0 [Ev [Iy [Fy [Ny [Rt Wy]]]]]]]].
  assert (Nyx : s_loc sy <> s_loc sx).
  { intros E. rewrite E, N0 in Ny. injection Ny as Et _. rewrite <- Et in Rt.
    simpl in Rt; discriminate. }
  split.
  - split; [rewrite length_upd; auto|]. split; [auto|]. split; [|split; [|split; [auto|]]].
    + intros z Nz. apply Dom. rewrite lookup_set_ref in Nz.
      destruct (String.eqb z x); [destruct (lookup z G); [discriminate|auto]|auto].
    + intros z b' Gz. rewrite lookup_set_ref in Gz.
      destruct (String.eqb_spec z x) as [E|E].
      * subst z. rewrite Gx in Gz. simpl in Gz. inversion Gz; subst b'. simpl.
        exists sx, (Some v). rewrite writable_rekind, movable_rekind, Tb.
        repeat split; auto; try discriminate. rewrite nth_upd_eq; auto.
      * destruct (Bind _ _ Gz) as [sz [ovz [Fz [Wz [Mz [Nz [Lz Bz]]]]]]].
        exists sz, ovz. repeat split; auto.
        rewrite nth_upd_neq; auto. intros E'; apply (Away z sz E Fz); auto.
    + intros z bz mm' t' Gz Lz Tz. rewrite lookup_set_ref in Gz.
      destruct (String.eqb_spec z x) as [E|E].
      * subst z. rewrite Gx in Gz. simpl in Gz. inversion Gz; subst bz. simpl in Tz.
        rewrite Tb in Tz. inversion Tz; subst mm' t'. simpl.
        exists sx, y, sy, v0. rewrite nth_upd_eq by auto. subst v.
        rewrite Kx. simpl. repeat split; auto. rewrite nth_upd_neq; auto.
      * destruct (Rf _ _ _ _ Gz Lz Tz) as [sz [y' [sy' [v1 [Fz [Nz [Iy' [Fy' [Ny' [Rt' Wy']]]]]]]]]].
        exists sz, y', sy', v1. repeat split; auto.
        -- rewrite nth_upd_neq; auto. intros E'; apply (Away z sz E Fz); auto.
        -- rewrite nth_upd_neq; auto. intros E'. rewrite <- E', N0 in Ny'.
           inversion Ny'; subst t'. simpl in Rt'; discriminate.
  - intros l t' ov' E. destruct (Nat.eq_dec (s_loc sx) l) as [El|El].
    + subst l. rewrite N0 in E; inversion E; subst t' ov'. exists (Some v). split.
      * rewrite nth_upd_eq; auto.
      * pose proof (B0 Mx). split; intros Lb; lia.
    + exists ov'. rewrite nth_upd_neq; auto.
Qed.

(* After a block (an if arm or a loop pass) the outer frame comes back
   and every slot the block made dies. A binding is live afterwards only
   if the block left it live, and a live loan borrows only outer names,
   so nothing it points at died. *)
Lemma wf_restore G0 F H H' base Gi Fi G' n :
  wf_frame G0 F H base -> preserve base H H' -> length H <= n ->
  wf_frame Gi Fi H' base ->
  (forall y s, lookup y F = Some s -> lookup y Fi = Some s) ->
  (forall y, lookup y G' = None -> lookup y G0 = None) ->
  (forall y b', lookup y G' = Some b' -> exists b, lookup y G0 = Some b /\
      b_ty b' = b_ty b /\ rekind (b_kind b') [] = rekind (b_kind b) [] /\
      (b_live b' = true -> exists bi, lookup y Gi = Some bi /\ b_live bi = true /\
          b_ty bi = b_ty b /\ incl (srcs_of (b_kind bi)) (srcs_of (b_kind b')) /\
          (forall z, In z (srcs_of (b_kind b')) -> in_dom G0 z = true))) ->
  wf_frame G' F (kill_from n H') base /\ preserve base H (kill_from n H').
Proof.
  intros W Pr Ln Wi FF D0 B0.
  pose proof W as (Hb & ND & Dom & Bind & Al & Rf).
  pose proof Wi as (Hbi & NDi & Domi & Bindi & Ali & Rfi).
  assert (Keep : forall y s, lookup y F = Some s -> nth_error (kill_from n H') (s_loc s) = nth_error H' (s_loc s)).
  { intros y s Fs. apply nth_kill_lt. pose proof (wf_loc_lt _ _ _ _ _ _ W Fs). lia. }
  split.
  - split; [rewrite length_kill; pose proof (preserve_length _ _ _ Pr); lia|].
    split; [auto|]. split; [intros y Ny; apply Dom, D0; auto|].
    split; [|split; [auto|]].
    + intros y b' Gy'. destruct (B0 _ _ Gy') as [b [Gy [Tb [Kb Lb]]]].
      destruct (perms_of_rekind _ _ Kb) as [Wk Mk].
      destruct (Bind _ _ Gy) as [s [ov [Fs [Ws [Ms [Ns [Ls Bs]]]]]]].
      destruct (Pr _ _ _ Ns) as [ov' [Ns' _]].
      exists s, ov'. rewrite Tb, Wk, Mk, (Keep _ _ Fs). repeat split; auto.
      intros Lv. destruct (Lb Lv) as [bi [Giy [Li _]]].
      destruct (Bindi _ _ Giy) as [si [ovi [Fsi [_ [_ [Nsi [Lsi _]]]]]]].
      rewrite (FF _ _ Fs) in Fsi. inversion Fsi; subst si.
      rewrite Ns' in Nsi. inversion Nsi; subst. auto.
    + intros x b' mm t Gx' Lx Tx. destruct (B0 _ _ Gx') as [b [Gx [Tb [Kb Lb]]]].
      destruct (Lb Lx) as [bi [Gix [Li [Ti [Inc Dm]]]]].
      assert (Tbi : b_ty bi = TRef mm t) by congruence.
      destruct (Rfi _ _ _ _ Gix Li Tbi) as [s [y [sy [v [Fs [Ns [Iy [Fy [Ny [Rt Wy]]]]]]]]]].
      pose proof (Inc _ Iy) as Iy'.
      pose proof (Dm _ Iy') as Dy. unfold in_dom in Dy.
      destruct (lookup y G0) as [by0|] eqn:G0y; [|discriminate].
      destruct (Bind _ _ G0y) as [sy0 [_ [Fy0 _]]].
      rewrite (FF _ _ Fy0) in Fy. inversion Fy; subst sy0.
      destruct (Bind _ _ Gx) as [s0 [_ [Fs0 _]]].
      rewrite (FF _ _ Fs0) in Fs. inversion Fs; subst s0.
      exists s, y, sy, v. rewrite (Keep _ _ Fs0), (Keep _ _ Fy0). repeat split; auto.
  - intros l t ov E. destruct (Pr _ _ _ E) as [ov' [E' [P1 P2]]].
    pose proof (nth_some_lt _ _ _ E) as Lt.
    rewrite nth_kill_lt by lia. exists ov'. auto.
Qed.

Lemma wf_weaken G Gw F H base :
  wf_frame G F H base -> ctx_weaker G Gw -> wf_frame Gw F H base.
Proof.
  intros W [Dw Bw].
  pose proof W as (Hb & ND & Dom & Bind & Al & Rf).
  split; [auto|]. split; [auto|]. split; [intros y Ny; apply Dom, Dw; auto|].
  split; [|split; [auto|]].
  - intros y b' Gy'. destruct (Bw _ _ Gy') as [b [Gy [Tb [Kb Lb]]]].
    destruct (perms_of_rekind _ _ Kb) as [Wk Mk].
    destruct (Bind _ _ Gy) as [s [ov [Fs [Ws [Ms [Ns [Ls Bs]]]]]]].
    exists s, ov. rewrite Tb, Wk, Mk. repeat split; auto.
    intros Lv. apply Ls. apply (Lb Lv).
  - intros x b' mm t Gx' Lx Tx. destruct (Bw _ _ Gx') as [b [Gx [Tb [Kb Lb]]]].
    destruct (Lb Lx) as [L0 Inc].
    destruct (Rf _ _ _ _ Gx L0 (eq_trans (eq_sym Tb) Tx)) as
      [s [y [sy [v [Fs [Ns [Iy [Fy [Ny [Rt Wy]]]]]]]]]].
    exists s, y, sy, v. repeat split; auto.
Qed.

Lemma ctx_weaker_refl G : ctx_weaker G G.
Proof.
  split; [auto|]. intros y b' E. exists b'. repeat split; auto using incl_refl.
Qed.

(* Making a loan. *)
Lemma rexpr_safe G r t Sr G1 F H base :
  ty_rexpr G r t Sr G1 -> wf_frame G F H base -> heap_ok H ->
  exists H1 v mm t', eval_rexpr F H r = Ok (H1, v) /\ t = TRef mm t' /\ val_ty v = t /\
    wf_frame G1 F H1 base /\ heap_ok H1 /\ preserve base H H1 /\
    loan_into F H1 Sr mm t' v.
Proof.
  intros T W HO. pose proof W as (Hb & ND & Dom & Bind & Al & Rf).
  destruct T as [G y b Gy Ly Ry Lo|G y b Gy Ly Ry Wb Lo|G y b m t Sr Gy Ly Ty Ky
                |G y b m t Sr Gy Ly Ty Ky Lo]; simpl.
  - destruct (Bind _ _ Gy) as [s [ov [Fs [Ws [Ms [Ns [Ls Bs]]]]]]].
    destruct ov as [v|]; [|exfalso; apply Ls; auto; discriminate]. rewrite Fs, Ns.
    eexists _, _, false, (b_ty b). split; [eauto|]. simpl.
    splits; auto using preserve_refl.
    exists y, s, v. repeat split; simpl; auto. discriminate.
  - destruct (Bind _ _ Gy) as [s [ov [Fs [Ws [Ms [Ns [Ls Bs]]]]]]].
    destruct ov as [v|]; [|exfalso; apply Ls; auto; discriminate]. rewrite Fs, Ws, Wb, Ns.
    eexists _, _, true, (b_ty b). split; [eauto|]. simpl.
    splits; auto using preserve_refl.
    exists y, s, v. repeat split; simpl; auto. rewrite Ws; auto.
  - destruct (Rf _ _ _ _ Gy Ly Ty) as [s [z [sz [v [Fs [Ns [Iz [Fz [Nz [Rt Wz]]]]]]]]]].
    rewrite Fs, Ns. eexists _, _, false, t. split; [eauto|]. simpl.
    splits; auto using preserve_refl.
    exists z, sz, v. rewrite Ky in Iz. repeat split; auto; discriminate.
  - destruct (Rf _ _ _ _ Gy Ly Ty) as [s [z [sz [v [Fs [Ns [Iz [Fz [Nz [Rt Wz]]]]]]]]]].
    destruct (Bind _ _ Gy) as [s' [ov [Fs' [Ws [Ms [Ns' [Ls Bs]]]]]]].
    rewrite Fs in Fs'; inversion Fs'; subst s'.
    assert (My : movable (b_kind b) = true) by (rewrite Ky; auto).
    rewrite Fs, Ns, Ms, My.
    destruct (wf_move _ _ _ _ _ _ _ _ _ W Gy My Lo Fs Ns) as [W' Pr].
    eexists _, _, true, t. split; [eauto|]. simpl. splits; auto.
    + apply heap_ok_upd; auto. intros v' E; discriminate.
    + exists z, sz, v. rewrite Ky in Iz. repeat split; auto.
      rewrite nth_upd_neq; auto. intros E. rewrite <- E, Ns in Nz. injection Nz as Et _.
      rewrite <- Et in Rt. simpl in Rt; discriminate.
Qed.

(* ------------------------------------------------------------------ *)
(* The main induction, on fuel                                         *)
(* ------------------------------------------------------------------ *)

Lemma lookup_set_moved_none G x y : lookup y G = None -> lookup y (set_moved G x) = None.
Proof.
  intros N. unfold set_moved. rewrite lookup_set_live_to, N.
  destruct (String.eqb y x); auto.
Qed.

(* Typing an expression or making a loan declares nothing. *)
Lemma ty_expr_dom P :
  (forall G e t G', ty_expr P G e t G' -> forall y, lookup y G = None -> lookup y G' = None) /\
  (forall G a ps G' L, ty_args P G a ps G' L -> forall y, lookup y G = None -> lookup y G' = None).
Proof.
  split.
  - apply (ty_expr_mut P (fun G _ _ G' _ => forall y, lookup y G = None -> lookup y G' = None)
                         (fun G _ _ G' _ _ => forall y, lookup y G = None -> lookup y G' = None));
      intros; auto using lookup_set_moved_none.
  - apply (ty_args_mut P (fun G _ _ G' _ => forall y, lookup y G = None -> lookup y G' = None)
                         (fun G _ _ G' _ _ => forall y, lookup y G = None -> lookup y G' = None));
      intros; auto using lookup_set_moved_none.
Qed.

Lemma ty_rexpr_dom G r t Sr G1 :
  ty_rexpr G r t Sr G1 -> forall y, lookup y G = None -> lookup y G1 = None.
Proof. destruct 1; intros; auto using lookup_set_moved_none. Qed.

Lemma srcs_rekind_incl k k' Sr :
  rekind k' [] = rekind k [] -> incl (srcs_of k') Sr -> incl (srcs_of k') (srcs_of (rekind k Sr)).
Proof.
  destruct k'; destruct k; simpl; intros E I; try discriminate; auto using incl_nil_l.
Qed.

Lemma in_srcs_rekind z k Sr : In z (srcs_of (rekind k Sr)) -> In z Sr.
Proof. destruct k; simpl; tauto. Qed.

Definition expr_safe (n : nat) : Prop :=
  forall P G e t G' F H base,
    program_ok P -> ty_expr P G e t G' -> wf_frame G F H base -> heap_ok H ->
    match eval_expr n P F H e with
    | Ok (H', v) => val_ty v = t /\ wf_frame G' F H' base /\ heap_ok H' /\
                    preserve base H H' /\ refs_kept H H'
    | Wrong => False
    | Timeout => True
    end.

Definition args_safe (n : nat) : Prop :=
  forall P G a ps G' L F H base,
    program_ok P -> ty_args P G a ps G' L -> wf_frame G F H base -> heap_ok H ->
    match eval_args n P F H a with
    | Ok (H', avs) => wf_frame G' F H' base /\ heap_ok H' /\ preserve base H H' /\
                      refs_kept H H' /\ args_rel G' F H' ps avs L
    | Wrong => False
    | Timeout => True
    end.

Definition stmt_safe (n : nat) : Prop :=
  forall P G s G' F H base,
    program_ok P -> ty_stmt P G s G' -> wf_frame G F H base -> heap_ok H ->
    match eval_stmt n P F H s with
    | Ok (F', H') => wf_frame G' F' H' base /\ heap_ok H' /\ preserve base H H' /\
                     (forall x sl, lookup x F = Some sl -> lookup x F' = Some sl)
    | Wrong => False
    | Timeout => True
    end.

Lemma val_ty_int v : val_ty v = TInt -> exists z, v = VInt z.
Proof. destruct v; simpl; intros E; try discriminate; eauto. Qed.

Lemma val_ty_bool v : val_ty v = TBool -> exists b, v = VBool b.
Proof. destruct v; simpl; intros E; try discriminate; eauto. Qed.

Lemma val_ty_word v : val_ty v = TWord -> exists w, v = VWord w.
Proof. destruct v; simpl; intros E; try discriminate; eauto. Qed.

(* A slot of a plain type never holds a loan. *)
Lemma cell_plain H l t ov :
  heap_ok H -> nth_error H l = Some (t, ov) -> is_ref t = false ->
  forall m t' l', ov <> Some (VRef m t' l').
Proof.
  intros HO N R m t' l' E. subst. pose proof (HO _ _ _ N) as V. simpl in V.
  subst t. discriminate.
Qed.

Theorem safe_all : forall n, expr_safe n /\ args_safe n /\ stmt_safe n.
Proof.
  induction n as [|n [IHe [IHa IHs]]].
  { split; [|split]; unfold expr_safe, args_safe, stmt_safe; intros; simpl; exact I. }
  split; [|split].
  (* ---------------- expressions ---------------- *)
  - intros P G e t G' F H base PO T W HO.
    destruct T as [G z|G b|G s|G x b Gx Lx Cx Rx Lo|G x b Gx Lx Cx Rx Mx Lo|G x b Gx Lx Tx Lo
                  |G x b m Gx Lx Tx|G x b m t Gx Lx Tx Cx Rt
                  |G G1 G2 op e1 e2 T1 T2|G G' f tk a L Pf Rr TA LO]; simpl.
    + splits; auto using preserve_refl, refs_kept_refl.
    + splits; auto using preserve_refl, refs_kept_refl.
    + splits; auto using preserve_refl, refs_kept_refl.
    + (* copy *)
      pose proof W as (_ & _ & _ & Bind & _).
      destruct (Bind _ _ Gx) as [s [ov [Fs [_ [_ [Ns [Ls _]]]]]]].
      rewrite Fs, Ns. destruct ov as [v|]; [|exfalso; apply (Ls Lx); auto].
      rewrite Cx. splits; eauto using preserve_refl, refs_kept_refl.
    + (* move *)
      pose proof W as (_ & _ & _ & Bind & _).
      destruct (Bind _ _ Gx) as [s [ov [Fs [_ [Ms [Ns [Ls _]]]]]]].
      rewrite Fs, Ns. destruct ov as [v|]; [|exfalso; apply (Ls Lx); auto].
      rewrite Cx, Ms, Mx.
      destruct (wf_move _ _ _ _ _ _ _ _ _ W Gx Mx Lo Fs Ns) as [W' Pr].
      splits; eauto.
      * apply heap_ok_upd; auto. intros v' E; discriminate.
      * eapply refs_kept_upd; eauto.
    + (* length of a word *)
      pose proof W as (_ & _ & _ & Bind & _).
      destruct (Bind _ _ Gx) as [s [ov [Fs [_ [_ [Ns [Ls _]]]]]]].
      rewrite Fs, Ns. destruct ov as [v|]; [|exfalso; apply (Ls Lx); auto].
      rewrite Tx in Ns. destruct (val_ty_word v (HO _ _ _ Ns)) as [w Ew]; subst v.
      splits; auto using preserve_refl, refs_kept_refl.
    + (* length through a loan *)
      pose proof W as (_ & _ & _ & _ & _ & Rf).
      destruct (Rf _ _ _ _ Gx Lx Tx) as [s [y [sy [v [Fs [Ns [Iy [Fy [Ny [Rt Wy]]]]]]]]]].
      rewrite Fs, Ns, Ny. destruct (val_ty_word v (HO _ _ _ Ny)) as [w Ew]; subst v.
      splits; auto using preserve_refl, refs_kept_refl.
    + (* read through a loan *)
      pose proof W as (_ & _ & _ & _ & _ & Rf).
      destruct (Rf _ _ _ _ Gx Lx Tx) as [s [y [sy [v [Fs [Ns [Iy [Fy [Ny [Rt' Wy]]]]]]]]]].
      rewrite Fs, Ns, Ny, Cx. splits; eauto using preserve_refl, refs_kept_refl.
    + (* binary operator *)
      destruct (eval_expr n P F H e1) as [[H1 v1]| |] eqn:E1;
        pose proof (IHe P G e1 TInt G1 F H base PO T1 W HO) as R1; rewrite E1 in R1;
        [|contradiction|exact I].
      destruct R1 as [V1 [W1 [HO1 [Pr1 K1]]]].
      destruct (eval_expr n P F H1 e2) as [[H2 v2]| |] eqn:E2;
        pose proof (IHe P G1 e2 TInt G2 F H1 base PO T2 W1 HO1) as R2; rewrite E2 in R2;
        [|contradiction|exact I].
      destruct R2 as [V2 [W2 [HO2 [Pr2 K2]]]].
      destruct (val_ty_int _ V1) as [i1 ->]. destruct (val_ty_int _ V2) as [i2 ->].
      destruct op; simpl; splits; eauto using preserve_trans, refs_kept_trans.
    + (* call *)
      rewrite Pf.
      destruct (eval_args n P F H a) as [[H1 avs]| |] eqn:EA;
        pose proof (IHa P G a (t_params tk) G' L F H base PO TA W HO) as RA; rewrite EA in RA;
        [|contradiction|exact I].
      destruct RA as [W1 [HO1 [Pr1 [K1 AR]]]].
      destruct (PO f tk Pf) as [ND [NR [Gb [Gr [Tb Tr]]]]].
      destruct (enter_task _ _ _ _ _ _ _ AR W1 HO1 LO ND NR) as
        [Fc [H2 [B [U [Wc [HO2 [cs Ecs]]]]]]].
      rewrite B, U.
      destruct (eval_stmt n P Fc H2 (t_body tk)) as [[Fc' H3]| |] eqn:ES;
        pose proof (IHs P _ _ _ Fc H2 (length H1) PO Tb Wc HO2) as RS; rewrite ES in RS;
        [|contradiction|exact I].
      destruct RS as [W3 [HO3 [Pr3 _]]].
      destruct (eval_expr n P Fc' H3 (t_ret tk)) as [[H4 v]| |] eqn:ER;
        pose proof (IHe P _ _ _ _ Fc' H3 (length H1) PO Tr W3 HO3) as RR; rewrite ER in RR;
        [|contradiction|exact I].
      destruct RR as [V4 [W4 [HO4 [Pr4 _]]]].
      rewrite V4, ty_eqb_refl0.
      assert (PrC : preserve (length H1) H1 H4).
      { subst H2. eapply preserve_trans; [apply preserve_app|].
        eapply preserve_trans; eauto. }
      pose proof W1 as (Hb1 & _).
      splits; auto.
      * apply (wf_preserve _ _ _ _ _ W1 PrC).
      * eapply preserve_trans; [exact Pr1|]. eapply preserve_weaken; eauto.
      * eapply refs_kept_trans; [exact K1|]. apply refs_kept_of_preserve; auto.
  (* ---------------- arguments ---------------- *)
  - intros P G a ps G' L F H base PO T W HO.
    pose proof W as (_ & _ & _ & Bind & _ & Rf).
    destruct T as [G|G G1 G2 e p ps rest L Hm Te Tr
                  |G G2 x b p ps rest L Hm Gx Tb Rb Lo Tr
                  |G G2 x b m p ps rest L Hm Gx Lx Tb Tr
                  |G G2 x b p ps rest L Hm Gx Tb Rb Wb Lo Tr
                  |G G2 x b p ps rest L Hm Gx Lx Tb Tr]; simpl.
    + splits; auto using preserve_refl, refs_kept_refl. constructor.
    + destruct (eval_expr n P F H e) as [[H1 v]| |] eqn:E1;
        pose proof (IHe P G e (p_ty p) G1 F H base PO Te W HO) as R1; rewrite E1 in R1;
        [|contradiction|exact I].
      destruct R1 as [V1 [W1 [HO1 [Pr1 K1]]]].
      destruct (eval_args n P F H1 rest) as [[H2 avs]| |] eqn:E2;
        pose proof (IHa P G1 rest ps G2 L F H1 base PO Tr W1 HO1) as R2; rewrite E2 in R2;
        [|contradiction|exact I].
      destruct R2 as [W2 [HO2 [Pr2 [K2 AR]]]].
      splits; eauto using preserve_trans, refs_kept_trans. constructor; auto.
    + (* lend of a plain binding: its own slot *)
      destruct (Bind _ _ Gx) as [s [ov [Fs [Ws [Ms [Ns _]]]]]]. rewrite Fs.
      assert (El : match nth_error H (s_loc s) with
                   | Some (_, Some (VRef _ _ l')) => l' | _ => s_loc s end = s_loc s).
      { rewrite Ns. destruct ov as [[z|bb|w|m' t' l']|]; auto.
        exfalso. eapply (cell_plain _ _ _ _ HO Ns Rb); eauto. }
      rewrite El.
      destruct (eval_args n P F H rest) as [[H2 avs]| |] eqn:E2;
        pose proof (IHa P G rest ps G2 L F H base PO Tr W HO) as R2; rewrite E2 in R2;
        [|contradiction|exact I].
      destruct R2 as [W2 [HO2 [Pr2 [K2 AR]]]].
      splits; auto. eapply AR_Lend; eauto.
      apply (lend_loc_move G G2 F H H2 _ _ _ _ (proj2 (ty_expr_shape P) _ _ _ _ _ Tr) K2).
      exists b, s. splits; auto. left. splits; auto. intros D; discriminate.
    + (* lend of a loan local: the loan's target *)
      destruct (Rf _ _ _ _ Gx Lx Tb) as [s [y [sy [v [Fs [Ns [Iy [Fy [Ny [Rt Wy]]]]]]]]]].
      rewrite Fs, Ns.
      destruct (eval_args n P F H rest) as [[H2 avs]| |] eqn:E2;
        pose proof (IHa P G rest ps G2 L F H base PO Tr W HO) as R2; rewrite E2 in R2;
        [|contradiction|exact I].
      destruct R2 as [W2 [HO2 [Pr2 [K2 AR]]]].
      splits; auto. eapply AR_Lend; eauto.
      apply (lend_loc_move G G2 F H H2 _ _ _ _ (proj2 (ty_expr_shape P) _ _ _ _ _ Tr) K2).
      exists b, s. splits; auto. right. exists m. splits; auto. intros D; discriminate.
    + (* lend mut of a plain binding *)
      destruct (Bind _ _ Gx) as [s [ov [Fs [Ws [Ms [Ns _]]]]]]. rewrite Fs, Ns.
      assert (LL : forall H2, refs_kept H H2 -> lend_loc G2 F H2 true x (p_ty p) (s_loc s)).
      { intros H2 K2.
        apply (lend_loc_move G G2 F H H2 _ _ _ _ (proj2 (ty_expr_shape P) _ _ _ _ _ Tr) K2).
        exists b, s. splits; auto; try (left; splits; auto). }
      destruct ov as [[z|bb|w|m' t' l']|];
        [| | |exfalso; eapply (cell_plain _ _ _ _ HO Ns Rb); eauto|];
        simpl; rewrite Ws, Wb;
        (destruct (eval_args n P F H rest) as [[H2 avs]| |] eqn:E2;
         pose proof (IHa P G rest ps G2 L F H base PO Tr W HO) as R2; rewrite E2 in R2;
         [|contradiction|exact I]);
        destruct R2 as [W2 [HO2 [Pr2 [K2 AR]]]];
        splits; auto; eapply AR_LendMut; eauto.
    + (* lend mut of a `lend mut` loan local *)
      destruct (Rf _ _ _ _ Gx Lx Tb) as [s [y [sy [v [Fs [Ns [Iy [Fy [Ny [Rt Wy]]]]]]]]]].
      rewrite Fs, Ns.
      destruct (eval_args n P F H rest) as [[H2 avs]| |] eqn:E2;
        pose proof (IHa P G rest ps G2 L F H base PO Tr W HO) as R2; rewrite E2 in R2;
        [|contradiction|exact I].
      destruct R2 as [W2 [HO2 [Pr2 [K2 AR]]]].
      splits; auto. eapply AR_LendMut; eauto.
      apply (lend_loc_move G G2 F H H2 _ _ _ _ (proj2 (ty_expr_shape P) _ _ _ _ _ Tr) K2).
      exists b, s. splits; auto. right. exists true. splits; auto.
  (* ---------------- statements ---------------- *)
  - intros P G s G' F H base PO T W HO.
    destruct T as [G|G G1 m x e t Nx Te|G G1 x e b Te Gx Wb Lo|G G1 e t Te
                  |G G1 G2 s1 s2 T1 T2|G G0 G1 G2 c s1 s2 Tc T1 T2|G Gi G1 c body Wk Tc Tb Le
                  |G G1 m x r t Sr Nx Tr|G G1 x r t Sr b Sr0 Tr Gx Tb Kb
                  |G G1 x e b t Te Gx Lx Tb|G x b Gx Mx Lo];
      simpl.
    + splits; auto using preserve_refl.
    + (* let *)
      destruct (eval_expr n P F H e) as [[H1 v]| |] eqn:E1;
        pose proof (IHe P G e t G1 F H base PO Te W HO) as R1; rewrite E1 in R1;
        [|contradiction|exact I].
      destruct R1 as [V1 [W1 [HO1 [Pr1 _]]]].
      pose proof W as (_ & _ & Dom & _).
      pose proof (Dom _ Nx) as Fx.
      pose proof (proj1 (ty_expr_dom P) _ _ _ _ Te _ Nx) as Nx1.
      pose proof (ty_expr_nonref _ _ _ _ _ Te) as Rt.
      subst t.
      splits.
      * pose proof (wf_let_gen G1 F H1 base x (KOwn m) (val_ty v) v W1 Nx1 eq_refl eq_refl) as WL.
        destruct m; apply WL; intros mm t' E; rewrite E in Rt; discriminate.
      * apply heap_ok_app; auto.
      * eapply preserve_trans; eauto using preserve_app.
      * intros y sl Fy. simpl. destruct (String.eqb_spec y x); [subst; congruence|auto].
    + (* assignment *)
      destruct (eval_expr n P F H e) as [[H1 v]| |] eqn:E1;
        pose proof (IHe P G e (b_ty b) G1 F H base PO Te W HO) as R1; rewrite E1 in R1;
        [|contradiction|exact I].
      destruct R1 as [V1 [W1 [HO1 [Pr1 _]]]].
      pose proof (ty_expr_nonref _ _ _ _ _ Te) as Rt.
      pose proof W1 as (_ & _ & _ & Bind & _).
      destruct (Bind _ _ Gx) as [s [ov [Fs [Ws [_ [Ns _]]]]]].
      rewrite Fs, Ws, Wb, Ns, V1, ty_eqb_refl0.
      destruct (wf_write _ _ _ _ _ _ _ v W1 Ns V1 Rt) as [W2 Pr2].
      splits.
      * apply (wf_set_live _ _ _ _ _ b W2 Gx Rt).
        intros s' Fs'. rewrite Fs in Fs'. inversion Fs'; subst s'.
        exists (b_ty b), v. apply nth_upd_eq. eapply nth_some_lt; eauto.
      * apply heap_ok_upd; auto. intros v' E; inversion E; subst; auto.
      * eapply preserve_trans; eauto.
      * auto.
    + (* expression statement *)
      destruct (eval_expr n P F H e) as [[H1 v]| |] eqn:E1;
        pose proof (IHe P G e t G1 F H base PO Te W HO) as R1; rewrite E1 in R1;
        [|contradiction|exact I].
      destruct R1 as [V1 [W1 [HO1 [Pr1 _]]]]. splits; auto.
    + (* sequence *)
      destruct (eval_stmt n P F H s1) as [[F1 H1]| |] eqn:E1;
        pose proof (IHs P G s1 G1 F H base PO T1 W HO) as R1; rewrite E1 in R1;
        [|contradiction|exact I].
      destruct R1 as [W1 [HO1 [Pr1 FF1]]].
      pose proof (IHs P G1 s2 G2 F1 H1 base PO T2 W1 HO1) as R2.
      destruct (eval_stmt n P F1 H1 s2) as [[F2 H2]| |]; [|contradiction|exact I].
      destruct R2 as [W2 [HO2 [Pr2 FF2]]].
      splits; eauto using preserve_trans.
    + (* if: the arm's slots die at its end *)
      destruct (eval_expr n P F H c) as [[H1 v]| |] eqn:E1;
        pose proof (IHe P G c TBool G0 F H base PO Tc W HO) as R1; rewrite E1 in R1;
        [|contradiction|exact I].
      destruct R1 as [V1 [W1 [HO1 [Pr1 _]]]].
      destruct (val_ty_bool _ V1) as [bb ->].
      assert (Arm : forall s' Gi, ty_stmt P G0 s' Gi ->
                    (forall y, live_in (join G0 G1 G2) y = true -> live_in Gi y = true) ->
                    (forall y, incl (srcs_in Gi y) (union_names (srcs_in G1 y) (srcs_in G2 y))) ->
                    match eval_stmt n P F H1 s' with
                    | Ok (_, H2) => wf_frame (join G0 G1 G2) F (kill_from (length H1) H2) base /\
                                    heap_ok (kill_from (length H1) H2) /\
                                    preserve base H (kill_from (length H1) H2)
                    | Wrong => False
                    | Timeout => True
                    end).
      { intros s' Gi Ti Li Si.
        pose proof (IHs P G0 s' Gi F H1 base PO Ti W1 HO1) as R.
        destruct (eval_stmt n P F H1 s') as [[Fi H2]| |]; [|contradiction|exact I].
        destruct R as [Wi [HOi [Pri FFi]]].
        destruct (wf_restore G0 F H1 H2 base Gi Fi (join G0 G1 G2) (length H1)) as [Wr Prr];
          auto.
        - intros y N. rewrite lookup_join in N. destruct (lookup y G0); [discriminate|auto].
        - intros y b' J. pose proof J as J'. rewrite lookup_join in J.
          destruct (lookup y G0) as [b|] eqn:G0y; [|discriminate].
          simpl in J. inversion J; subst b'. exists b. simpl.
          split; [auto|]. split; [auto|]. split; [rewrite rekind_twice; auto|].
          intros Lv. pose proof (Li y) as Ly. unfold live_in in Ly. rewrite J' in Ly.
          specialize (Ly Lv). destruct (lookup y Gi) as [bi|] eqn:Giy; [|discriminate].
          destruct (ty_stmt_keeps _ _ _ _ Ti _ _ G0y) as [b2 [Giy2 [Tk2 Kk2]]].
          rewrite Giy in Giy2. inversion Giy2; subst b2.
          exists bi. split; [auto|]. split; [auto|]. split; [auto|]. split.
          + apply srcs_rekind_incl; auto. pose proof (Si y) as S. unfold srcs_in in S at 1.
            rewrite Giy in S. exact S.
          + intros z Iz. apply in_srcs_rekind in Iz. simpl in Lv.
            apply andb_prop in Lv. destruct Lv as [_ Fa].
            rewrite forallb_forall in Fa. apply Fa; auto.
        - splits; auto using heap_ok_kill. eapply preserve_trans; eauto. }
      assert (LJ : forall y, live_in (join G0 G1 G2) y = true ->
                     live_in G1 y = true /\ live_in G2 y = true).
      { intros y L. unfold live_in in L. rewrite lookup_join in L.
        destruct (lookup y G0); simpl in L; [|discriminate].
        apply andb_prop in L. destruct L as [L _]. apply andb_prop; exact L. }
      destruct bb.
      * pose proof (Arm s1 G1 T1 (fun y Ly => proj1 (LJ y Ly))
                      (fun y => incl_appl _ (incl_refl _))) as A. simpl.
        destruct (eval_stmt n P F H1 s1) as [[F2 H2]| |]; [|exact A|exact I].
        destruct A as [W2 [HO2 Pr2]]. simpl. splits; auto.
      * pose proof (Arm s2 G2 T2 (fun y Ly => proj2 (LJ y Ly))
                      (fun y => union_names_r _ _)) as A. simpl.
        destruct (eval_stmt n P F H1 s2) as [[F2 H2]| |]; [|exact A|exact I].
        destruct A as [W2 [HO2 Pr2]]. simpl. splits; auto.
    + (* while: every pass starts from the loop invariant Gi *)
      pose proof (wf_weaken _ _ _ _ _ W Wk) as Wi.
      destruct (eval_expr n P F H c) as [[H1 v]| |] eqn:E1;
        pose proof (IHe P Gi c TBool Gi F H base PO Tc Wi HO) as R1; rewrite E1 in R1;
        [|contradiction|exact I].
      destruct R1 as [V1 [W1 [HO1 [Pr1 _]]]].
      destruct (val_ty_bool _ V1) as [bb ->]. destruct bb.
      * destruct (eval_stmt n P F H1 body) as [[Fb H2]| |] eqn:EB;
          pose proof (IHs P Gi body G1 F H1 base PO Tb W1 HO1) as RB; rewrite EB in RB;
          [|contradiction|exact I].
        destruct RB as [WB [HOB [PrB FFB]]].
        destruct (wf_restore Gi F H1 H2 base G1 Fb Gi (length H1)) as [W2 Pr2]; auto.
        { intros y b' Gy. exists b'. split; [auto|]. split; [auto|]. split; [auto|].
          intros Lv. destruct (Le _ _ Gy Lv) as [[b1 [G1y [L1 I1]]] Dm].
          destruct (ty_stmt_keeps _ _ _ _ Tb _ _ Gy) as [b2 [G1y2 [T2 _]]].
          rewrite G1y in G1y2. inversion G1y2; subst b2.
          exists b1. splits; auto. }
        pose proof (IHs P Gi (SWhile c body) Gi F (kill_from (length H1) H2) base PO
                      (TS_While P Gi Gi G1 c body (ctx_weaker_refl Gi) Tc Tb Le)
                      W2 (heap_ok_kill _ _ HOB)) as RW.
        destruct (eval_stmt n P F (kill_from (length H1) H2) (SWhile c body))
          as [[F3 H3]| |]; [|contradiction|exact I].
        destruct RW as [W3 [HO3 [Pr3 FF3]]].
        splits; eauto using preserve_trans.
      * splits; auto.
    + (* let of a loan *)
      destruct (rexpr_safe _ _ _ _ _ _ _ _ Tr W HO) as
        [H1 [v [mm [t' [Ev [Et [Vt [W1 [HO1 [Pr1 Ln]]]]]]]]]].
      rewrite Ev.
      pose proof W as (_ & _ & Dom & _).
      pose proof (Dom _ Nx) as Fx.
      pose proof (ty_rexpr_dom _ _ _ _ _ Tr _ Nx) as Nx1.
      splits.
      * pose proof (wf_let_gen G1 F H1 base x (KRef m Sr) t v W1 Nx1 eq_refl Vt) as WL.
        rewrite Vt. destruct m; apply WL; intros mm' t'' E; rewrite E in Et;
          inversion Et; subst; exact Ln.
      * apply heap_ok_app; auto.
      * eapply preserve_trans; eauto using preserve_app.
      * intros y sl Fy. simpl. destruct (String.eqb_spec y x); [subst; congruence|auto].
    + (* rebind a loan local *)
      destruct (rexpr_safe _ _ _ _ _ _ _ _ Tr W HO) as
        [H1 [v [mm [t' [Ev [Et [Vt [W1 [HO1 [Pr1 Ln]]]]]]]]]].
      rewrite Ev.
      pose proof W1 as (_ & _ & _ & Bind & _).
      destruct (Bind _ _ Gx) as [s [ov [Fs [Ws [_ [Ns _]]]]]].
      rewrite Kb in Ws. simpl in Ws.
      rewrite Fs, Ws, Ns, Tb, Vt, ty_eqb_refl0.
      assert (Tb' : b_ty b = TRef mm t') by congruence.
      destruct (wf_setref _ _ _ _ _ _ _ _ _ _ _ _ _ W1 Gx Tb' Kb Fs Ln) as [W2 Pr2].
      rewrite Et. splits; auto.
      * apply heap_ok_upd; auto. intros v' E; inversion E; subst; congruence.
      * eapply preserve_trans; eauto.
    + (* store through a `lend mut` loan *)
      destruct (eval_expr n P F H e) as [[H1 v]| |] eqn:E1;
        pose proof (IHe P G e t G1 F H base PO Te W HO) as R1; rewrite E1 in R1;
        [|contradiction|exact I].
      destruct R1 as [V1 [W1 [HO1 [Pr1 _]]]].
      pose proof W1 as (_ & _ & _ & _ & _ & Rf).
      destruct (Rf _ _ _ _ Gx Lx Tb) as [s [y [sy [v0 [Fs [Ns [Iy [Fy [Ny [Rt Wy]]]]]]]]]].
      rewrite Fs, Ns, Ny, V1, ty_eqb_refl0.
      destruct (wf_write _ _ _ _ _ _ _ v W1 Ny V1 Rt) as [W2 Pr2].
      splits; auto.
      * apply heap_ok_upd; auto. intros v' E; inversion E; subst; auto.
      * eapply preserve_trans; eauto.
    + (* end a binding *)
      pose proof W as (_ & _ & _ & Bind & _).
      destruct (Bind _ _ Gx) as [s [ov [Fs [_ [Ms [Ns _]]]]]].
      rewrite Fs, Ms, Mx, Ns.
      destruct (wf_move _ _ _ _ _ _ _ _ _ W Gx Mx Lo Fs Ns) as [W' Pr].
      splits; auto.
      apply heap_ok_upd; auto. intros v' E; discriminate.
Qed.

(* ------------------------------------------------------------------ *)
(* The headline theorem                                                *)
(* ------------------------------------------------------------------ *)

(* A program whose tasks all pass the rules, with a `main()` that takes
   no parameters, never goes wrong, whatever the fuel. *)
Theorem kernel_sound : forall P tmain n,
  program_ok P ->
  lookup "main"%string P = Some tmain -> t_params tmain = [] ->
  run n P <> Wrong.
Proof.
  intros P tmain n PO Pm Np. unfold run.
  assert (Rr : is_ref (t_ret_ty tmain) = false).
  { destruct (PO _ _ Pm) as [_ [_ [G1 [G2 [_ Tr]]]]]. eapply ty_expr_nonref; eauto. }
  assert (T : ty_expr P [] (ECall "main"%string ANil) (t_ret_ty tmain) []).
  { eapply T_Call; eauto.
    - rewrite Np. constructor.
    - split; simpl; intros; contradiction. }
  assert (W : wf_frame [] [] [] 0).
  { split; [simpl; lia|]. split; [constructor|]. split; [auto|].
    split; [intros; simpl in *; discriminate|].
    split; intros; simpl in *; discriminate. }
  assert (HO : heap_ok []) by (intros l t v N; destruct l; discriminate).
  pose proof (proj1 (safe_all n) P [] _ _ [] [] [] 0 PO T W HO) as R.
  destruct (eval_expr n P [] [] (ECall "main"%string ANil)) as [[H v]| |];
    [discriminate|contradiction|discriminate].
Qed.
