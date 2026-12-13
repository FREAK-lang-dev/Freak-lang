(* ===================================================================
   Kernel FREAK: soundness of the ownership rules
   ===================================================================
   Main result, [kernel_sound]: if every task of a program passes the
   rules in Typing.v, then running it never ends in [Wrong], for any
   amount of fuel. The interpreter in Semantics.v returns [Wrong] on a
   read of a moved slot, a write through a fixed or lend binding, a
   move out of a lend, an aliased lend mut at task entry, or a type
   mismatch, so each of those is ruled out for accepted programs. *)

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

Lemma lookup_join G0 G1 G2 x :
  lookup x (join G0 G1 G2) =
  option_map (fun b => with_live b (live_in G1 x && live_in G2 x)) (lookup x G0).
Proof.
  induction G0 as [|[z b] r IH]; simpl; auto.
  destruct (String.eqb_spec x z); subst; simpl; auto.
Qed.

Scheme ty_expr_mut := Induction for ty_expr Sort Prop
with ty_args_mut := Induction for ty_args Sort Prop.

(* Typing an expression only changes liveness: types and kinds stay. *)
Definition keeps_shape (G G' : ctx) : Prop :=
  forall x b, lookup x G = Some b ->
    exists b', lookup x G' = Some b' /\ b_ty b' = b_ty b /\ b_kind b' = b_kind b.

Lemma keeps_shape_refl G : keeps_shape G G.
Proof. intros x b E; exists b; auto. Qed.

Lemma keeps_shape_trans G1 G2 G3 :
  keeps_shape G1 G2 -> keeps_shape G2 G3 -> keeps_shape G1 G3.
Proof.
  intros A B x b E. destruct (A _ _ E) as [b2 [E2 [T2 K2]]].
  destruct (B _ _ E2) as [b3 [E3 [T3 K3]]]. exists b3; split; [auto|split; congruence].
Qed.

Lemma keeps_shape_set_live_to l G x : keeps_shape G (set_live_to l G x).
Proof.
  intros y b E. rewrite lookup_set_live_to.
  destruct (String.eqb y x); [rewrite E; simpl|]; eexists; eauto.
Qed.

Lemma ty_expr_shape P :
  (forall G e t G', ty_expr P G e t G' -> keeps_shape G G') /\
  (forall G a ps G' L, ty_args P G a ps G' L -> keeps_shape G G').
Proof.
  split.
  - apply (ty_expr_mut P (fun G _ _ G' _ => keeps_shape G G')
                         (fun G _ _ G' _ _ => keeps_shape G G'));
      intros; try apply keeps_shape_set_live_to;
      eauto using keeps_shape_refl, keeps_shape_trans.
  - apply (ty_args_mut P (fun G _ _ G' _ => keeps_shape G G')
                         (fun G _ _ G' _ _ => keeps_shape G G'));
      intros; try apply keeps_shape_set_live_to;
      eauto using keeps_shape_refl, keeps_shape_trans.
Qed.

(* ------------------------------------------------------------------ *)
(* The runtime invariant                                               *)
(* ------------------------------------------------------------------ *)

(* Every stored value has its slot's type. *)
Definition heap_ok (H : heap) : Prop :=
  forall l t v, nth_error H l = Some (t, Some v) -> val_ty v = t.

(* A frame matches a context: each binding has a slot with the right
   permissions and type, a live binding's slot holds a value, owned
   slots sit at or above [base] (the heap size when this task was
   entered), and an exclusive slot is reached by one binding only. *)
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
      count_occ Nat.eq_dec (frame_locs F) (s_loc s) = 1).

(* How the heap may change while a task runs: slots never disappear or
   change type, and slots below [base] (the callers' slots) that hold a
   value still hold one. *)
Definition preserve (base : nat) (H H' : heap) : Prop :=
  forall l t ov, nth_error H l = Some (t, ov) ->
    exists ov', nth_error H' l = Some (t, ov') /\ (l < base -> ov <> None -> ov' <> None).

Lemma preserve_refl b H : preserve b H H.
Proof. intros l t ov E. exists ov; auto. Qed.

Lemma preserve_trans b H1 H2 H3 :
  preserve b H1 H2 -> preserve b H2 H3 -> preserve b H1 H3.
Proof.
  intros A B l t ov E. destruct (A _ _ _ E) as [o2 [E2 L2]].
  destruct (B _ _ _ E2) as [o3 [E3 L3]]. exists o3; split; auto.
Qed.

Lemma preserve_weaken b b' H H' : b' <= b -> preserve b H H' -> preserve b' H H'.
Proof.
  intros Le A l t ov E. destruct (A _ _ _ E) as [o [E' L]]. exists o; split; auto.
  intros; apply L; auto; lia.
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

Lemma wf_lookup_F G F H base x s :
  wf_frame G F H base -> lookup x F = Some s ->
  exists b ov, lookup x G = Some b /\ nth_error H (s_loc s) = Some (b_ty b, ov) /\
    s_writable s = writable (b_kind b) /\ s_movable s = movable (b_kind b) /\
    (b_live b = true -> ov <> None) /\ (movable (b_kind b) = true -> base <= s_loc s).
Proof.
  intros (Hb & ND & Dom & Bind & Al) E.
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
  intros W Ex Ey N X E. destruct W as (_ & _ & _ & _ & Al).
  pose proof (Al _ _ Ex X) as C.
  pose proof (two_entries_count F x y sx sy (lookup_in _ _ _ Ex) (lookup_in _ _ _ Ey) N E).
  lia.
Qed.

(* A callee run cannot hurt the caller's frame. *)
Lemma wf_preserve G F H H' base :
  wf_frame G F H base -> preserve (length H) H H' -> wf_frame G F H' base.
Proof.
  intros W Pr. pose proof (preserve_length _ _ _ Pr) as Len.
  destruct W as (Hb & ND & Dom & Bind & Al).
  split; [lia|]. split; [auto|]. split; [auto|]. split; [|auto].
  intros x b Gx. destruct (Bind _ _ Gx) as [s [ov [Fs [Wr [Mv [N [L B]]]]]]].
  destruct (Pr _ _ _ N) as [ov' [N' L']].
  exists s, ov'. repeat split; auto.
  intros Lv. apply L'; auto. eapply nth_some_lt; eauto.
Qed.

(* ------------------------------------------------------------------ *)
(* Entering a task                                                     *)
(* ------------------------------------------------------------------ *)

(* What evaluated arguments look like, next to the parameters they feed
   and the names they lend. *)
Inductive args_rel (G : ctx) (F : frame) : list param -> list aval -> lent -> Prop :=
| AR_Nil : args_rel G F [] [] []
| AR_Val p ps v avs L :
    p_mode p = ByVal -> val_ty v = p_ty p ->
    args_rel G F ps avs L -> args_rel G F (p :: ps) (AV v :: avs) L
| AR_Lend p ps x b s avs L :
    p_mode p = Lend -> lookup x G = Some b -> b_ty b = p_ty p ->
    lookup x F = Some s ->
    args_rel G F ps avs L -> args_rel G F (p :: ps) (AL (s_loc s) :: avs) ((false, x) :: L)
| AR_LendMut p ps x b s avs L :
    p_mode p = LendMut -> lookup x G = Some b -> b_ty b = p_ty p ->
    writable (b_kind b) = true -> lookup x F = Some s ->
    args_rel G F ps avs L -> args_rel G F (p :: ps) (ALM (s_loc s) :: avs) ((true, x) :: L).

Lemma args_rel_writable G F H base ps avs L :
  args_rel G F ps avs L -> wf_frame G F H base ->
  forall y s, In (true, y) L -> lookup y F = Some s -> s_writable s = true.
Proof.
  intros R W. induction R; intros y s0 I E; simpl in I; try contradiction;
    try (destruct I as [I|I]; [discriminate|]); eauto.
  destruct I as [I|I]; eauto. inversion I; subst.
  destruct (wf_lookup_F _ _ _ _ _ _ W E) as [b' [ov [Gy [_ [Wr _]]]]].
  rewrite H1 in Gy; inversion Gy; subst. congruence.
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

Lemma count_tail_one (L : lent) m x y :
  count_occ String.string_dec (map snd ((m, x) :: L)) y = 1 -> In y (map snd L) -> x <> y.
Proof.
  simpl. intros C I E. subst. destruct (String.string_dec y y); [|congruence].
  apply (count_occ_In String.string_dec) in I. lia.
Qed.

Lemma count_head_one (L : lent) m x y :
  count_occ String.string_dec (map snd ((m, x) :: L)) x = 1 -> In y (map snd L) -> x <> y.
Proof.
  simpl. intros C I E. subst. destruct (String.string_dec y y); [|congruence].
  apply (count_occ_In String.string_dec) in I. lia.
Qed.

Lemma count_tail (L : lent) a y :
  In (true, y) L -> count_occ String.string_dec (map snd (a :: L)) y = 1 ->
  count_occ String.string_dec (map snd L) y = 1.
Proof.
  intros I C. simpl in C. assert (In y (map snd L)) by (apply in_map_iff; exists (true, y); auto).
  apply (count_occ_In String.string_dec) in H.
  destruct (String.string_dec (snd a) y); lia.
Qed.

Lemma bind_gen G F H1 base ps avs L :
  args_rel G F ps avs L -> wf_frame G F H1 base ->
  (forall m x, In (m, x) L -> live_in G x = true) ->
  (forall x, In (true, x) L -> count_occ String.string_dec (map snd L) x = 1) ->
  (forall y s, In (true, y) L -> lookup y F = Some s -> s_writable s = true) ->
  forall Hc, (forall l c, nth_error H1 l = Some c -> nth_error Hc l = Some c) ->
  length H1 <= length Hc -> heap_ok Hc ->
  exists Fc H2,
    bind_params ps avs Hc = Some (Fc, H2) /\
    (exists cs, H2 = Hc ++ cs) /\ heap_ok H2 /\
    map fst Fc = map p_name ps /\
    uniq_frame Fc /\
    (forall e, In e Fc ->
       (s_movable (snd e) = true /\ length Hc <= s_loc (snd e)) \/
       (s_movable (snd e) = false /\ exists m y s,
          In (m, y) L /\ lookup y F = Some s /\ s_loc s = s_loc (snd e) /\
          s_writable (snd e) = m)) /\
    (forall x b, lookup x (params_ctx ps) = Some b -> exists s v,
        lookup x Fc = Some s /\ s_writable s = writable (b_kind b) /\
        s_movable s = movable (b_kind b) /\
        nth_error H2 (s_loc s) = Some (b_ty b, Some v) /\
        (movable (b_kind b) = true -> length Hc <= s_loc s)).
Proof.
  intros R W.
  induction R as [|p ps v avs L Hm Hv R IHR
                 |p ps x b s avs L Hm Gb Tb Fx R IHR
                 |p ps x b s avs L Hm Gb Tb Wb Fx R IHR];
    intros HL HC HW Hc Pre Len HO.
  - exists [], Hc. simpl. repeat split; auto.
    + exists []. rewrite app_nil_r; auto.
    + constructor.
    + intros e [].
    + intros x b E; discriminate.
  - (* by value: a fresh owned slot *)
    destruct (IHR HL HC HW (Hc ++ [(p_ty p, Some v)])) as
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
        destruct (Cl e Ie) as [[_ Ge]|[_ [m [y [s [_ [Fy [Ls _]]]]]]]]; [lia|].
        pose proof (wf_loc_lt _ _ _ _ _ _ W Fy). lia.
      * intros y s' I _. destruct (Cl _ I) as [[_ Ge]|[_ [m [z [s [_ [Fz [Ls _]]]]]]]];
          simpl in *; [lia|]. pose proof (wf_loc_lt _ _ _ _ _ _ W Fz). lia.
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
  - (* lend: the caller's slot, shared *)
    destruct (wf_lookup_F _ _ _ _ _ _ W Fx) as [b' [ov [Gx [N [Wr [Mv [Lv _]]]]]]].
    rewrite Gb in Gx; inversion Gx; subst b'.
    assert (Live : b_live b = true).
    { pose proof (HL false x (or_introl eq_refl)) as LI. unfold live_in in LI.
      rewrite Gb in LI. auto. }
    destruct ov as [v0|]; [|exfalso; apply (Lv Live); auto].
    destruct (IHR (fun m y I => HL m y (or_intror I))
                  (fun y I => count_tail _ _ _ I (HC y (or_intror I)))
                  (fun y s I => HW y s (or_intror I)) Hc Pre Len HO) as
      [Fc [H2 [B [[cs Ecs] [HO2 [Nm [U [Cl Pm]]]]]]]].
    exists ((p_name p, mkSlot (s_loc s) false false) :: Fc), H2.
    simpl. rewrite Hm. rewrite (Pre _ _ N). unfold ty_eqb.
    destruct (ty_eq_dec (b_ty b) (p_ty p)) as [TyEq|TyNe]; [|congruence]. rewrite B.
    pose proof (nth_some_lt _ _ _ N) as LtN.
    split; [auto|]. split; [exists cs; auto|]. split; [auto|].
    split; [simpl; rewrite Nm; auto|]. split.
    + constructor; [simpl; discriminate|..|auto].
      intros y s' I X. simpl.
      destruct (Cl _ I) as [[_ Ge]|[Mf [m [z [sz [Iz [Fz [Ls Wm]]]]]]]]; simpl in *; [lia|].
      unfold slot_exclusive in X. rewrite Mf, orb_false_r in X.
      assert (Em : m = true) by congruence. rewrite Em in Iz.
      assert (Nzx : x <> z).
      { apply (count_tail_one L false x z (HC z (or_intror Iz))).
        apply in_map_iff; exists (true, z); auto. }
      rewrite <- Ls. intros E. symmetry in E.
      apply (wf_distinct _ _ _ _ _ _ _ _ W Fz Fx); auto.
      unfold slot_exclusive. rewrite (HW z sz (or_intror Iz) Fz). auto.
    + split.
      * intros e [E|I]; [subst; right; simpl; split; auto; exists false, x, s; auto|].
        destruct (Cl e I) as [L1|[M [m [y [s1 [I1 R1]]]]]]; [left; auto|].
        right; split; auto. exists m, y, s1; split; [right|]; auto.
      * intros y b' Py. unfold params_ctx in Py; simpl in Py.
        revert Py; destruct (String.eqb_spec y (p_name p)); intros Py.
        -- inversion Py; subst; simpl. try rewrite Hm. exists (mkSlot (s_loc s) false false), v0.
           simpl. repeat split; auto; try discriminate. try rewrite Ecs.
           rewrite nth_error_app1; [|lia]. rewrite (Pre _ _ N). rewrite Tb; auto.
        -- apply Pm; auto.
  - (* lend mut: the caller's slot, exclusive *)
    destruct (wf_lookup_F _ _ _ _ _ _ W Fx) as [b' [ov [Gx [N [Wr [Mv [Lv _]]]]]]].
    rewrite Gb in Gx; inversion Gx; subst b'.
    assert (Live : b_live b = true).
    { pose proof (HL true x (or_introl eq_refl)) as LI. unfold live_in in LI.
      rewrite Gb in LI. auto. }
    destruct ov as [v0|]; [|exfalso; apply (Lv Live); auto].
    destruct (IHR (fun m y I => HL m y (or_intror I))
                  (fun y I => count_tail _ _ _ I (HC y (or_intror I)))
                  (fun y s I => HW y s (or_intror I)) Hc Pre Len HO) as
      [Fc [H2' [B [[cs Ecs] [HO2 [Nm [U [Cl Pm]]]]]]]].
    exists ((p_name p, mkSlot (s_loc s) true false) :: Fc), H2'.
    simpl. rewrite Hm. rewrite (Pre _ _ N). unfold ty_eqb.
    destruct (ty_eq_dec (b_ty b) (p_ty p)) as [TyEq|TyNe]; [|congruence]. rewrite B.
    pose proof (nth_some_lt _ _ _ N) as LtN.
    assert (Xs : slot_exclusive s = true) by (unfold slot_exclusive; rewrite Wr, Wb; auto).
    assert (Away : forall e, In e Fc -> s_loc (snd e) <> s_loc s).
    { intros e I. destruct (Cl _ I) as [[_ Ge]|[Mf [m [z [sz [Iz [Fz [Ls Wm]]]]]]]]; [lia|].
      rewrite <- Ls. intros E.
      assert (Nzx : x <> z).
      { apply (count_head_one L true x z (HC x (or_introl eq_refl))).
        apply in_map_iff; exists (m, z); auto. }
      apply (wf_distinct _ _ _ _ _ _ _ _ W Fx Fz Nzx Xs). auto. }
    split; [auto|]. split; [exists cs; auto|]. split; [auto|].
    split; [simpl; rewrite Nm; auto|]. split.
    + constructor; [|intros y s' I _; apply (Away (y, s') I)|auto].
      simpl. intros _ I. apply in_map_iff in I. destruct I as [e [Le Ie]].
      apply (Away e Ie); auto.
    + split.
      * intros e [E|I]; [subst; right; simpl; split; auto; exists true, x, s; auto|].
        destruct (Cl e I) as [L1|[M [m [y [s1 [I1 R1]]]]]]; [left; auto|].
        right; split; auto. exists m, y, s1; split; [right|]; auto.
      * intros y b' Py. unfold params_ctx in Py; simpl in Py.
        revert Py; destruct (String.eqb_spec y (p_name p)); intros Py.
        -- inversion Py; subst; simpl. try rewrite Hm. exists (mkSlot (s_loc s) true false), v0.
           simpl. repeat split; auto; try discriminate. try rewrite Ecs.
           rewrite nth_error_app1; [|lia]. rewrite (Pre _ _ N). rewrite Tb; auto.
        -- apply Pm; auto.
Qed.

Lemma params_ctx_names ps : map fst (params_ctx ps) = map p_name ps.
Proof. unfold params_ctx. rewrite map_map. simpl. auto. Qed.

(* Entering a task with arguments the rules accepted: the callee frame
   is built, passes the alias check, and matches the parameters. *)
Lemma enter_task G F H1 base ps avs L :
  args_rel G F ps avs L -> wf_frame G F H1 base -> heap_ok H1 ->
  lent_ok G L -> NoDup (map p_name ps) ->
  exists Fc H2,
    bind_params ps avs H1 = Some (Fc, H2) /\ frame_unique Fc = true /\
    wf_frame (params_ctx ps) Fc H2 (length H1) /\ heap_ok H2 /\
    (exists cs, H2 = H1 ++ cs).
Proof.
  intros R W HO [HL HC] ND.
  destruct (bind_gen G F H1 base ps avs L R W HL HC
              (args_rel_writable G F H1 base ps avs L R W) H1 (fun l c N => N)
              (le_n _) HO) as [Fc [H2 [B [[cs Ecs] [HO2 [Nm [U [Cl Pm]]]]]]]].
  exists Fc, H2. split; [auto|]. split; [apply uniq_unique; auto|].
  split; [|split; [auto|exists cs; auto]].
  subst H2. split; [rewrite app_length; lia|].
  split; [rewrite Nm; auto|]. split.
  - intros x N. apply (lookup_same_keys x (params_ctx ps) Fc); auto.
    rewrite params_ctx_names, Nm; auto.
  - split.
    + intros x b Px. destruct (Pm _ _ Px) as [s [v [Fs [Wr [Mv [N Ge]]]]]].
      exists s, (Some v). repeat split; auto; discriminate.
    + intros x s Fs X. pose proof (uniq_count Fc U (x, s) (lookup_in _ _ _ Fs) X). auto.
Qed.

Lemma wf_move G F H base x b s t v :
  wf_frame G F H base -> lookup x G = Some b -> movable (b_kind b) = true ->
  lookup x F = Some s -> nth_error H (s_loc s) = Some (t, Some v) ->
  wf_frame (set_moved G x) F (upd H (s_loc s) (t, None)) base /\
  preserve base H (upd H (s_loc s) (t, None)).
Proof.
  intros W Gx Mx Fx N.
  pose proof W as (Hb & ND & Dom & Bind & Al).
  destruct (Bind _ _ Gx) as [s0 [ov [Fs0 [Wr0 [Mv0 [N0 [L0 B0]]]]]]].
  rewrite Fx in Fs0; inversion Fs0; subst s0.
  rewrite N in N0; inversion N0; subst t ov.
  assert (Xs : slot_exclusive s = true) by (unfold slot_exclusive; rewrite Mv0, Mx, orb_true_r; auto).
  assert (Lt : s_loc s < length H) by (eapply nth_some_lt; eauto).
  split.
  - split; [rewrite length_upd; auto|]. split; [auto|]. split.
    + intros y Ny. apply Dom. unfold set_moved in Ny. rewrite lookup_set_live_to in Ny.
      destruct (String.eqb y x); [destruct (lookup y G); [discriminate|auto]|auto].
    + split; [|auto].
      intros y b' Gy. unfold set_moved in Gy. rewrite lookup_set_live_to in Gy.
      destruct (String.eqb_spec y x) as [E|E].
      * subst y. rewrite Gx in Gy. simpl in Gy. inversion Gy; subst b'. simpl.
        exists s, None. repeat split; auto. rewrite nth_upd_eq; auto.
        intros D; discriminate.
      * destruct (Bind _ _ Gy) as [sy [ovy [Fy [Wy [My [Ny [Ly By]]]]]]].
        exists sy, ovy. repeat split; auto.
        rewrite nth_upd_neq; auto.
        apply (wf_distinct _ _ _ _ _ _ _ _ W Fx Fy); auto.
  - intros l t' ov' E. destruct (Nat.eq_dec (s_loc s) l) as [El|El].
    + subst l. rewrite N in E; inversion E; subst. exists None. split.
      * rewrite nth_upd_eq; auto.
      * intros Lb. pose proof (B0 Mx). lia.
    + exists ov'. rewrite nth_upd_neq; auto.
Qed.

Lemma wf_write G F H base l t ov v :
  wf_frame G F H base -> nth_error H l = Some (t, ov) -> val_ty v = t ->
  wf_frame G F (upd H l (t, Some v)) base /\ preserve base H (upd H l (t, Some v)).
Proof.
  intros W N Tv. pose proof W as (Hb & ND & Dom & Bind & Al).
  assert (Lt : l < length H) by (eapply nth_some_lt; eauto).
  split.
  - split; [rewrite length_upd; auto|]. split; [auto|]. split; [auto|]. split; [|auto].
    intros y b Gy. destruct (Bind _ _ Gy) as [sy [ovy [Fy [Wy [My [Ny [Ly By]]]]]]].
    destruct (Nat.eq_dec l (s_loc sy)) as [E|E].
    + subst l. rewrite N in Ny; inversion Ny; subst.
      exists sy, (Some v). repeat split; auto; [|discriminate].
      rewrite nth_upd_eq; auto.
    + exists sy, ovy. repeat split; auto. rewrite nth_upd_neq; auto.
  - intros l' t' ov' E. destruct (Nat.eq_dec l l') as [El|El].
    + subst l'. rewrite N in E; inversion E; subst. exists (Some v).
      rewrite nth_upd_eq; auto. split; auto; discriminate.
    + exists ov'. rewrite nth_upd_neq; auto.
Qed.

Lemma wf_set_live G F H base x b :
  wf_frame G F H base -> lookup x G = Some b ->
  (forall s, lookup x F = Some s -> exists t v, nth_error H (s_loc s) = Some (t, Some v)) ->
  wf_frame (set_live G x) F H base.
Proof.
  intros W Gx V. pose proof W as (Hb & ND & Dom & Bind & Al).
  split; [auto|]. split; [auto|]. split.
  - intros y Ny. apply Dom. unfold set_live in Ny. rewrite lookup_set_live_to in Ny.
    destruct (String.eqb y x); [destruct (lookup y G); [discriminate|auto]|auto].
  - split; [|auto]. intros y b' Gy. unfold set_live in Gy. rewrite lookup_set_live_to in Gy.
    destruct (String.eqb_spec y x) as [E|E].
    + subst y. rewrite Gx in Gy. simpl in Gy. inversion Gy; subst b'. simpl.
      destruct (Bind _ _ Gx) as [s [ov [Fs [Ws [Ms [Ns [Ls Bs]]]]]]].
      destruct (V _ Fs) as [t [v Nv]]. rewrite Nv in Ns; inversion Ns; subst.
      exists s, (Some v). repeat split; auto; discriminate.
    + apply Bind; auto.
Qed.

Lemma wf_let G F H base x m v :
  wf_frame G F H base -> lookup x F = None ->
  wf_frame ((x, mkBinding (val_ty v) (KOwn m) true) :: G)
           ((x, mkSlot (length H) (match m with Mut => true | Fixed => false end) true) :: F)
           (H ++ [(val_ty v, Some v)]) base.
Proof.
  intros W Fx. pose proof W as (Hb & ND & Dom & Bind & Al).
  assert (NotIn : ~ In (length H) (frame_locs F)).
  { intros I. apply in_map_iff in I. destruct I as [[y s] [E I]]. simpl in E.
    pose proof (wf_in_lt _ _ _ _ _ _ W I). lia. }
  split; [rewrite app_length; lia|]. split.
  { simpl. constructor; auto. apply lookup_none_notin; auto. }
  split.
  { intros y. simpl. destruct (String.eqb y x); [discriminate|auto]. }
  split.
  - intros y b. simpl. destruct (String.eqb_spec y x) as [E|E].
    + intros Eb; inversion Eb; subst. simpl.
      assert (NE : nth_error (H ++ [(val_ty v, Some v)]) (length H) = Some (val_ty v, Some v))
        by (rewrite nth_error_app2; [rewrite Nat.sub_diag; auto|lia]).
      exists (mkSlot (length H) (match m with Mut => true | Fixed => false end) true), (Some v).
      simpl. destruct m; repeat split; auto; discriminate.
    + intros Gy. destruct (Bind _ _ Gy) as [s [ov [Fs [Ws [Ms [Ns [Ls Bs]]]]]]].
      exists s, ov. repeat split; auto.
      rewrite nth_error_app1; auto. eapply nth_some_lt; eauto.
  - intros y s. simpl. destruct (String.eqb_spec y x) as [E|E].
    + intros Es _; inversion Es; subst. simpl.
      destruct (Nat.eq_dec (length H) (length H)); [|congruence].
      rewrite (proj1 (count_occ_not_In _ _ _) NotIn). auto.
    + intros Fy X. simpl. pose proof (wf_loc_lt _ _ _ _ _ _ W Fy).
      destruct (Nat.eq_dec (length H) (s_loc s)); [lia|]. apply (Al y s Fy X).
Qed.

(* After a block (an if arm or a loop body) the outer frame comes back.
   Its slots kept their types; a binding is live afterwards only if the
   block left it live. *)
Lemma wf_restore G0 F H H' base Gi Fi G' :
  wf_frame G0 F H base -> preserve base H H' ->
  wf_frame Gi Fi H' base ->
  (forall y s, lookup y F = Some s -> lookup y Fi = Some s) ->
  (forall y, lookup y G' = None -> lookup y G0 = None) ->
  (forall y b', lookup y G' = Some b' -> exists b, lookup y G0 = Some b /\
      b_ty b' = b_ty b /\ b_kind b' = b_kind b /\
      (b_live b' = true -> live_in Gi y = true)) ->
  wf_frame G' F H' base.
Proof.
  intros W Pr Wi FF D0 B0.
  pose proof W as (Hb & ND & Dom & Bind & Al).
  pose proof Wi as (Hbi & NDi & Domi & Bindi & Ali).
  split; [lia|]. split; [auto|]. split; [intros y Ny; apply Dom, D0; auto|].
  split; [|auto].
  intros y b' Gy'. destruct (B0 _ _ Gy') as [b [Gy [Tb [Kb Lb]]]].
  destruct (Bind _ _ Gy) as [s [ov [Fs [Ws [Ms [Ns [Ls Bs]]]]]]].
  destruct (Pr _ _ _ Ns) as [ov' [Ns' _]].
  exists s, ov'. rewrite Tb, Kb. repeat split; auto.
  intros Lv. specialize (Lb Lv). unfold live_in in Lb.
  destruct (lookup y Gi) as [bi|] eqn:Gi_y; [|discriminate].
  destruct (Bindi _ _ Gi_y) as [si [ovi [Fsi [_ [_ [Nsi [Lsi _]]]]]]].
  rewrite (FF _ _ Fs) in Fsi. inversion Fsi; subst si.
  rewrite Ns' in Nsi. inversion Nsi; subst. auto.
Qed.

Lemma ctx_weaker_refl G : ctx_weaker G G.
Proof.
  split; [auto|]. intros y b' E. exists b'. repeat split; auto.
  intros L. unfold live_in. rewrite E. auto.
Qed.

(* ------------------------------------------------------------------ *)
(* The main induction, on fuel                                         *)
(* ------------------------------------------------------------------ *)

Definition expr_safe (n : nat) : Prop :=
  forall P G e t G' F H base,
    program_ok P -> ty_expr P G e t G' -> wf_frame G F H base -> heap_ok H ->
    match eval_expr n P F H e with
    | Ok (H', v) => val_ty v = t /\ wf_frame G' F H' base /\ heap_ok H' /\ preserve base H H'
    | Wrong => False
    | Timeout => True
    end.

Definition args_safe (n : nat) : Prop :=
  forall P G a ps G' L F H base,
    program_ok P -> ty_args P G a ps G' L -> wf_frame G F H base -> heap_ok H ->
    match eval_args n P F H a with
    | Ok (H', avs) => wf_frame G' F H' base /\ heap_ok H' /\ preserve base H H' /\
                      args_rel G' F ps avs L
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

Lemma ty_eqb_refl t : ty_eqb t t = true.
Proof. unfold ty_eqb. destruct (ty_eq_dec t t); congruence. Qed.

(* Split only the top-level conjunctions of the goal, never the
   invariants defined above. *)
Ltac splits := repeat match goal with |- _ /\ _ => split end.

Theorem safe_all : forall n, expr_safe n /\ args_safe n /\ stmt_safe n.
Proof.
  induction n as [|n [IHe [IHa IHs]]].
  { split; [|split]; unfold expr_safe, args_safe, stmt_safe; intros; simpl; exact I. }
  split; [|split].
  (* ---------------- expressions ---------------- *)
  - intros P G e t G' F H base PO T W HO.
    destruct T as [G z|G b|G s|G x b Gx Lx Cx|G x b Gx Lx Cx Mx|G x b Gx Lx Tx
                  |G G1 G2 op e1 e2 T1 T2|G G' f tk a L Pf TA LO]; simpl.
    + splits; auto using preserve_refl.
    + splits; auto using preserve_refl.
    + splits; auto using preserve_refl.
    + (* copy *)
      pose proof W as (_ & _ & _ & Bind & _).
      destruct (Bind _ _ Gx) as [s [ov [Fs [_ [_ [Ns [Ls _]]]]]]].
      rewrite Fs, Ns. destruct ov as [v|]; [|exfalso; apply (Ls Lx); auto].
      rewrite Cx. splits; eauto using preserve_refl.
    + (* move *)
      pose proof W as (_ & _ & _ & Bind & _).
      destruct (Bind _ _ Gx) as [s [ov [Fs [_ [Ms [Ns [Ls _]]]]]]].
      rewrite Fs, Ns. destruct ov as [v|]; [|exfalso; apply (Ls Lx); auto].
      rewrite Cx, Ms, Mx.
      destruct (wf_move _ _ _ _ _ _ _ _ _ W Gx Mx Fs Ns) as [W' Pr].
      splits; eauto.
      apply heap_ok_upd; auto. intros v' E; discriminate.
    + (* length *)
      pose proof W as (_ & _ & _ & Bind & _).
      destruct (Bind _ _ Gx) as [s [ov [Fs [_ [_ [Ns [Ls _]]]]]]].
      rewrite Fs, Ns. destruct ov as [v|]; [|exfalso; apply (Ls Lx); auto].
      rewrite Tx in Ns. destruct (val_ty_word v (HO _ _ _ Ns)) as [w Ew]; subst v.
      splits; auto using preserve_refl.
    + (* binary operator *)
      destruct (eval_expr n P F H e1) as [[H1 v1]| |] eqn:E1;
        pose proof (IHe P G e1 TInt G1 F H base PO T1 W HO) as R1; rewrite E1 in R1;
        [|contradiction|exact I].
      destruct R1 as [V1 [W1 [HO1 Pr1]]].
      destruct (eval_expr n P F H1 e2) as [[H2 v2]| |] eqn:E2;
        pose proof (IHe P G1 e2 TInt G2 F H1 base PO T2 W1 HO1) as R2; rewrite E2 in R2;
        [|contradiction|exact I].
      destruct R2 as [V2 [W2 [HO2 Pr2]]].
      destruct (val_ty_int _ V1) as [i1 ->]. destruct (val_ty_int _ V2) as [i2 ->].
      destruct op; simpl; splits; eauto using preserve_trans.
    + (* call *)
      rewrite Pf.
      destruct (eval_args n P F H a) as [[H1 avs]| |] eqn:EA;
        pose proof (IHa P G a (t_params tk) G' L F H base PO TA W HO) as RA; rewrite EA in RA;
        [|contradiction|exact I].
      destruct RA as [W1 [HO1 [Pr1 AR]]].
      destruct (PO f tk Pf) as [ND [Gb [Gr [Tb Tr]]]].
      destruct (enter_task _ _ _ _ _ _ _ AR W1 HO1 LO ND) as
        [Fc [H2 [B [U [Wc [HO2 [cs Ecs]]]]]]].
      rewrite B, U.
      destruct (eval_stmt n P Fc H2 (t_body tk)) as [[Fc' H3]| |] eqn:ES;
        pose proof (IHs P _ _ _ Fc H2 (length H1) PO Tb Wc HO2) as RS; rewrite ES in RS;
        [|contradiction|exact I].
      destruct RS as [W3 [HO3 [Pr3 _]]].
      destruct (eval_expr n P Fc' H3 (t_ret tk)) as [[H4 v]| |] eqn:ER;
        pose proof (IHe P _ _ _ _ Fc' H3 (length H1) PO Tr W3 HO3) as RR; rewrite ER in RR;
        [|contradiction|exact I].
      destruct RR as [V4 [W4 [HO4 Pr4]]].
      rewrite V4, ty_eqb_refl.
      assert (PrC : preserve (length H1) H1 H4).
      { subst H2. eapply preserve_trans; [apply preserve_app|].
        eapply preserve_trans; eauto. }
      pose proof W1 as (Hb1 & _).
      splits; auto.
      * apply (wf_preserve _ _ _ _ _ W1 PrC).
      * eapply preserve_trans; [exact Pr1|]. eapply preserve_weaken; eauto.
  (* ---------------- arguments ---------------- *)
  - intros P G a ps G' L F H base PO T W HO.
    destruct T as [G|G G1 G2 e p ps rest L Hm Te Tr|G G2 x b p ps rest L Hm Gx Tb Tr
                  |G G2 x b p ps rest L Hm Gx Tb Wb Tr]; simpl.
    + splits; auto using preserve_refl. constructor.
    + destruct (eval_expr n P F H e) as [[H1 v]| |] eqn:E1;
        pose proof (IHe P G e (p_ty p) G1 F H base PO Te W HO) as R1; rewrite E1 in R1;
        [|contradiction|exact I].
      destruct R1 as [V1 [W1 [HO1 Pr1]]].
      destruct (eval_args n P F H1 rest) as [[H2 avs]| |] eqn:E2;
        pose proof (IHa P G1 rest ps G2 L F H1 base PO Tr W1 HO1) as R2; rewrite E2 in R2;
        [|contradiction|exact I].
      destruct R2 as [W2 [HO2 [Pr2 AR]]].
      splits; eauto using preserve_trans. constructor; auto.
    + pose proof W as (_ & _ & _ & Bind & _).
      destruct (Bind _ _ Gx) as [s [ov [Fs _]]]. rewrite Fs.
      destruct (eval_args n P F H rest) as [[H2 avs]| |] eqn:E2;
        pose proof (IHa P G rest ps G2 L F H base PO Tr W HO) as R2; rewrite E2 in R2;
        [|contradiction|exact I].
      destruct R2 as [W2 [HO2 [Pr2 AR]]].
      destruct (proj2 (ty_expr_shape P) _ _ _ _ _ Tr _ _ Gx) as [b' [Gx' [Tb' Kb']]].
      splits; auto. eapply AR_Lend; eauto. congruence.
    + pose proof W as (_ & _ & _ & Bind & _).
      destruct (Bind _ _ Gx) as [s [ov [Fs [Ws _]]]]. rewrite Fs, Ws, Wb.
      destruct (eval_args n P F H rest) as [[H2 avs]| |] eqn:E2;
        pose proof (IHa P G rest ps G2 L F H base PO Tr W HO) as R2; rewrite E2 in R2;
        [|contradiction|exact I].
      destruct R2 as [W2 [HO2 [Pr2 AR]]].
      destruct (proj2 (ty_expr_shape P) _ _ _ _ _ Tr _ _ Gx) as [b' [Gx' [Tb' Kb']]].
      splits; auto. eapply AR_LendMut; eauto; congruence.
  (* ---------------- statements ---------------- *)
  - intros P G s G' F H base PO T W HO.
    destruct T as [G|G G1 m x e t Nx Te|G G1 x e b Te Gx Wb|G G1 e t Te
                  |G G1 G2 s1 s2 T1 T2|G G0 G1 G2 c s1 s2 Tc T1 T2|G Gi G1 c body Wk Tc Tb Le];
      simpl.
    + splits; auto using preserve_refl.
    + (* let *)
      destruct (eval_expr n P F H e) as [[H1 v]| |] eqn:E1;
        pose proof (IHe P G e t G1 F H base PO Te W HO) as R1; rewrite E1 in R1;
        [|contradiction|exact I].
      destruct R1 as [V1 [W1 [HO1 Pr1]]].
      pose proof W as (_ & _ & Dom & _).
      pose proof (Dom _ Nx) as Fx. subst t.
      splits.
      * apply wf_let; auto.
      * apply heap_ok_app; auto.
      * eapply preserve_trans; eauto using preserve_app.
      * intros y sl Fy. simpl. destruct (String.eqb_spec y x); [subst; congruence|auto].
    + (* assignment *)
      destruct (eval_expr n P F H e) as [[H1 v]| |] eqn:E1;
        pose proof (IHe P G e (b_ty b) G1 F H base PO Te W HO) as R1; rewrite E1 in R1;
        [|contradiction|exact I].
      destruct R1 as [V1 [W1 [HO1 Pr1]]].
      pose proof W1 as (_ & _ & _ & Bind & _).
      destruct (Bind _ _ Gx) as [s [ov [Fs [Ws [_ [Ns _]]]]]].
      rewrite Fs, Ws, Wb, Ns, V1, ty_eqb_refl.
      destruct (wf_write _ _ _ _ _ _ _ v W1 Ns V1) as [W2 Pr2].
      splits.
      * apply (wf_set_live _ _ _ _ _ b W2 Gx).
        intros s' Fs'. rewrite Fs in Fs'. inversion Fs'; subst s'.
        exists (b_ty b), v. apply nth_upd_eq. eapply nth_some_lt; eauto.
      * apply heap_ok_upd; auto. intros v' E; inversion E; subst; auto.
      * eapply preserve_trans; eauto.
      * auto.
    + (* expression statement *)
      destruct (eval_expr n P F H e) as [[H1 v]| |] eqn:E1;
        pose proof (IHe P G e t G1 F H base PO Te W HO) as R1; rewrite E1 in R1;
        [|contradiction|exact I].
      destruct R1 as [V1 [W1 [HO1 Pr1]]]. splits; auto.
    + (* sequence *)
      destruct (eval_stmt n P F H s1) as [[F1 H1]| |] eqn:E1;
        pose proof (IHs P G s1 G1 F H base PO T1 W HO) as R1; rewrite E1 in R1;
        [|contradiction|exact I].
      destruct R1 as [W1 [HO1 [Pr1 FF1]]].
      pose proof (IHs P G1 s2 G2 F1 H1 base PO T2 W1 HO1) as R2.
      destruct (eval_stmt n P F1 H1 s2) as [[F2 H2]| |]; [|contradiction|exact I].
      destruct R2 as [W2 [HO2 [Pr2 FF2]]].
      splits; eauto using preserve_trans.
    + (* if *)
      destruct (eval_expr n P F H c) as [[H1 v]| |] eqn:E1;
        pose proof (IHe P G c TBool G0 F H base PO Tc W HO) as R1; rewrite E1 in R1;
        [|contradiction|exact I].
      destruct R1 as [V1 [W1 [HO1 Pr1]]].
      destruct (val_ty_bool _ V1) as [bb ->].
      assert (Arm : forall s' Gi, ty_stmt P G0 s' Gi ->
                    (forall y, live_in (join G0 G1 G2) y = true -> live_in Gi y = true) ->
                    match eval_stmt n P F H1 s' with
                    | Ok (_, H2) => wf_frame (join G0 G1 G2) F H2 base /\ heap_ok H2 /\
                                    preserve base H H2
                    | Wrong => False
                    | Timeout => True
                    end).
      { intros s' Gi Ti Li.
        pose proof (IHs P G0 s' Gi F H1 base PO Ti W1 HO1) as R.
        destruct (eval_stmt n P F H1 s') as [[Fi H2]| |]; [|contradiction|exact I].
        destruct R as [Wi [HOi [Pri FFi]]].
        splits; eauto using preserve_trans.
        apply (wf_restore G0 F H1 H2 base Gi Fi); auto.
        - intros y N. rewrite lookup_join in N. destruct (lookup y G0); [discriminate|auto].
        - intros y b' J. pose proof J as J'. rewrite lookup_join in J.
          destruct (lookup y G0) as [b|] eqn:G0y; [|discriminate].
          simpl in J. inversion J; subst b'. exists b. simpl. splits; auto.
          intros L1. apply Li. unfold live_in. rewrite J'. simpl. auto. }
      assert (LJ : forall y, live_in (join G0 G1 G2) y = true ->
                     live_in G1 y = true /\ live_in G2 y = true).
      { intros y L. unfold live_in in L. rewrite lookup_join in L.
        destruct (lookup y G0); simpl in L; [apply andb_prop; exact L|discriminate]. }
      destruct bb.
      * pose proof (Arm s1 G1 T1 (fun y Ly => proj1 (LJ y Ly))) as A. simpl.
        destruct (eval_stmt n P F H1 s1) as [[F2 H2]| |]; [|exact A|exact I].
        destruct A as [W2 [HO2 Pr2]]. simpl. splits; auto.
      * pose proof (Arm s2 G2 T2 (fun y Ly => proj2 (LJ y Ly))) as A. simpl.
        destruct (eval_stmt n P F H1 s2) as [[F2 H2]| |]; [|exact A|exact I].
        destruct A as [W2 [HO2 Pr2]]. simpl. splits; auto.
    + (* while: every pass starts from the loop invariant Gi *)
      assert (Wi : wf_frame Gi F H base).
      { destruct Wk as [Dk Bk].
        apply (wf_restore G F H H base G F Gi); auto using preserve_refl. }
      destruct (eval_expr n P F H c) as [[H1 v]| |] eqn:E1;
        pose proof (IHe P Gi c TBool Gi F H base PO Tc Wi HO) as R1; rewrite E1 in R1;
        [|contradiction|exact I].
      destruct R1 as [V1 [W1 [HO1 Pr1]]].
      destruct (val_ty_bool _ V1) as [bb ->]. destruct bb.
      * destruct (eval_stmt n P F H1 body) as [[Fb H2]| |] eqn:EB;
          pose proof (IHs P Gi body G1 F H1 base PO Tb W1 HO1) as RB; rewrite EB in RB;
          [|contradiction|exact I].
        destruct RB as [WB [HOB [PrB FFB]]].
        assert (W2 : wf_frame Gi F H2 base).
        { apply (wf_restore Gi F H1 H2 base G1 Fb); auto.
          intros y b' Gy. exists b'. splits; auto.
          intros Lv. destruct (Le _ _ Gy Lv) as [b1 [G1y L1]].
          unfold live_in. rewrite G1y. auto. }
        pose proof (IHs P Gi (SWhile c body) Gi F H2 base PO
                      (TS_While P Gi Gi G1 c body (ctx_weaker_refl Gi) Tc Tb Le)
                      W2 HOB) as RW.
        destruct (eval_stmt n P F H2 (SWhile c body)) as [[F3 H3]| |]; [|contradiction|exact I].
        destruct RW as [W3 [HO3 [Pr3 FF3]]].
        splits; eauto using preserve_trans.
      * splits; auto.
Qed.

(* ------------------------------------------------------------------ *)
(* The headline theorems                                               *)
(* ------------------------------------------------------------------ *)

(* A program whose tasks all pass the rules, with a `main()` that takes
   no parameters, never goes wrong, whatever the fuel. *)
Theorem kernel_sound : forall P tmain n,
  program_ok P ->
  lookup "main"%string P = Some tmain -> t_params tmain = [] ->
  run n P <> Wrong.
Proof.
  intros P tmain n PO Pm Np. unfold run.
  assert (T : ty_expr P [] (ECall "main"%string ANil) (t_ret_ty tmain) []).
  { eapply T_Call; eauto.
    - rewrite Np. constructor.
    - split; simpl; intros; contradiction. }
  assert (W : wf_frame [] [] [] 0).
  { split; [simpl; lia|]. split; [constructor|]. split; [auto|].
    split; intros; simpl in *; discriminate. }
  assert (HO : heap_ok []) by (intros l t v N; destruct l; discriminate).
  pose proof (proj1 (safe_all n) P [] _ _ [] [] [] 0 PO T W HO) as R.
  destruct (eval_expr n P [] [] (ECall "main"%string ANil)) as [[H v]| |];
    [discriminate|contradiction|discriminate].
Qed.
