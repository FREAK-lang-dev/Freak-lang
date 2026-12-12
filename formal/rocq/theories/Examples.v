(* ===================================================================
   Kernel FREAK: cases from tests/v4_safety
   ===================================================================
   Each program mirrors a case in tests/v4_safety/cases (named in its
   comment), with shapes replaced by int or word. Accepted programs are
   checked by [check_program], so [checked_never_wrong] covers them, and
   their result is computed. Rejected programs are refused by
   [check_program], and each one really does go wrong when run: the
   rule it breaks is not decoration. [kernel_sound] then proves that no
   typing derivation exists for them at all. *)

From Coq Require Import String ZArith List.
From FreakKernel Require Import Syntax Semantics Typing Soundness Checker.
Import ListNotations.
Open Scope string_scope.
Open Scope Z_scope.

Definition main_task (body : stmt) (ret : expr) : task := mkTask [] body ret TInt.

Definition call (f : name) (a : args) : expr := ECall f a.

(* task eat(w: word) -> int { give back 0 } *)
Definition eat : task := mkTask [mkParam ByVal "w" TWord] SSkip (EInt 0) TInt.

(* A program the rules reject can never be proven well-typed. *)
Lemma rejected_by_soundness P tmain :
  lookup "main" P = Some tmain -> t_params tmain = [] ->
  run 1000 P = Wrong -> ~ program_ok P.
Proof. intros M N R PO. apply (kernel_sound P tmain 1000 PO M N R). Qed.

(* ----------------------------- accepted ----------------------------- *)

(* borrowck_lends/two_shared_lends, aliased_shared_args:
   any number of shared lends at once. *)
Definition both_shared : task :=
  mkTask [mkParam Lend "a" TInt; mkParam Lend "b" TInt] SSkip
         (EBin Add (EVar "a") (EVar "b")) TInt.
Definition two_shared_lends : program :=
  [("both", both_shared);
   ("main", main_task (SLet Mut "a" (EInt 4)) (call "both" (ALend "a" (ALend "a" ANil))))].
Example two_shared_lends_checks : check_program two_shared_lends = true.
Proof. vm_compute. reflexivity. Qed.
Example two_shared_lends_runs : run 100 two_shared_lends = Ok ([(TInt, Some (VInt 4))], VInt 8).
Proof. vm_compute. reflexivity. Qed.

(* borrowck_lends/sequential_mut_call_lends: call-only lends end at the
   call, so two lend mut calls in one expression are fine. *)
Definition poke : task :=
  mkTask [mkParam LendMut "p" TInt] (SAssign "p" (EBin Add (EVar "p") (EInt 1)))
         (EVar "p") TInt.
Definition sequential_mut_call_lends : program :=
  [("poke", poke);
   ("main", main_task
      (SSeq (SLet Mut "a" (EInt 4))
            (SLet Mut "k" (EBin Add (call "poke" (ALendMut "a" ANil))
                                    (call "poke" (ALendMut "a" ANil)))))
      (EBin Add (EVar "a") (EVar "k")))].
Example sequential_mut_call_lends_checks : check_program sequential_mut_call_lends = true.
Proof. vm_compute. reflexivity. Qed.
Example sequential_mut_call_lends_runs :
  exists H, run 100 sequential_mut_call_lends = Ok (H, VInt 17).
Proof. eexists. vm_compute. reflexivity. Qed.

(* borrowck_moves/branch_move_each_arm: moving on every arm is fine as
   long as nothing reads the binding later. *)
Definition branch_move_each_arm : program :=
  [("eat", eat);
   ("main", main_task
      (SSeq (SLet Mut "a" (EWord "hi"))
            (SIf (EBin Lt (EInt 1) (EInt 2))
                 (SExpr (call "eat" (AVal (EVar "a") ANil)))
                 (SExpr (call "eat" (AVal (EVar "a") ANil)))))
      (EInt 0))].
Example branch_move_each_arm_checks : check_program branch_move_each_arm = true.
Proof. vm_compute. reflexivity. Qed.

(* borrowck_moves/reinit_after_move and loop_move_reinit_each_pass:
   a moved pilot can be given a new value and used again. *)
Definition loop_move_reinit_each_pass : program :=
  [("eat", eat);
   ("main", main_task
      (SSeq (SLet Mut "i" (EInt 0))
      (SSeq (SLet Mut "a" (EWord "hi"))
            (SWhile (EBin Lt (EVar "i") (EInt 3))
               (SSeq (SExpr (call "eat" (AVal (EVar "a") ANil)))
               (SSeq (SAssign "a" (EWord "yo"))
                     (SAssign "i" (EBin Add (EVar "i") (EInt 1))))))))
      (ELen "a"))].
Example loop_move_reinit_each_pass_checks : check_program loop_move_reinit_each_pass = true.
Proof. vm_compute. reflexivity. Qed.
Example loop_move_reinit_each_pass_runs :
  exists H, run 1000 loop_move_reinit_each_pass = Ok (H, VInt 2).
Proof. eexists. vm_compute. reflexivity. Qed.

(* borrowck_moves/copy_int_rebind: Copy values never move (bible 4.1). *)
Definition copy_int_rebind : program :=
  [("main", main_task (SSeq (SLet Mut "x" (EInt 42)) (SLet Mut "y" (EVar "x")))
                      (EBin Add (EVar "x") (EVar "y")))].
Example copy_int_rebind_checks : check_program copy_int_rebind = true.
Proof. vm_compute. reflexivity. Qed.

(* ----------------------------- rejected ----------------------------- *)

(* borrowck_lends/aliased_mut_args: two lend mut of one owner in a call. *)
Definition both_mut : task :=
  mkTask [mkParam LendMut "a" TInt; mkParam LendMut "b" TInt] SSkip (EInt 0) TInt.
Definition aliased_mut_args : program :=
  [("both", both_mut);
   ("main", main_task (SLet Mut "a" (EInt 4)) (call "both" (ALendMut "a" (ALendMut "a" ANil))))].
Example aliased_mut_args_refused : check_program aliased_mut_args = false.
Proof. vm_compute. reflexivity. Qed.
Example aliased_mut_args_goes_wrong : run 1000 aliased_mut_args = Wrong.
Proof. vm_compute. reflexivity. Qed.
Example aliased_mut_args_ill_typed : ~ program_ok aliased_mut_args.
Proof. eapply rejected_by_soundness; [reflexivity|reflexivity|vm_compute; reflexivity]. Qed.

(* borrowck_lends/aliased_shared_and_mut_args: lend and lend mut of one
   owner in a call ("You cannot observe something that is being
   changed."). *)
Definition shared_and_mut : task :=
  mkTask [mkParam Lend "a" TInt; mkParam LendMut "b" TInt] (SAssign "b" (EInt 5))
         (EVar "a") TInt.
Definition aliased_shared_and_mut_args : program :=
  [("both", shared_and_mut);
   ("main", main_task (SLet Mut "a" (EInt 4)) (call "both" (ALend "a" (ALendMut "a" ANil))))].
Example aliased_shared_and_mut_args_refused : check_program aliased_shared_and_mut_args = false.
Proof. vm_compute. reflexivity. Qed.
Example aliased_shared_and_mut_args_goes_wrong : run 1000 aliased_shared_and_mut_args = Wrong.
Proof. vm_compute. reflexivity. Qed.
Example aliased_shared_and_mut_args_ill_typed : ~ program_ok aliased_shared_and_mut_args.
Proof. eapply rejected_by_soundness; [reflexivity|reflexivity|vm_compute; reflexivity]. Qed.

(* borrowck_lends/move_while_borrowed: "Cannot move while borrowed". *)
Definition look_and_eat : task :=
  mkTask [mkParam Lend "p" TWord; mkParam ByVal "w" TWord] SSkip (ELen "p") TInt.
Definition move_while_borrowed : program :=
  [("look_and_eat", look_and_eat);
   ("main", main_task (SLet Mut "a" (EWord "hi"))
                      (call "look_and_eat" (ALend "a" (AVal (EVar "a") ANil))))].
Example move_while_borrowed_refused : check_program move_while_borrowed = false.
Proof. vm_compute. reflexivity. Qed.
Example move_while_borrowed_goes_wrong : run 1000 move_while_borrowed = Wrong.
Proof. vm_compute. reflexivity. Qed.
Example move_while_borrowed_ill_typed : ~ program_ok move_while_borrowed.
Proof. eapply rejected_by_soundness; [reflexivity|reflexivity|vm_compute; reflexivity]. Qed.

(* borrowck_moves/word_use_after_call_move: "Shirogane. You gave this
   away." *)
Definition word_use_after_call_move : program :=
  [("eat", eat);
   ("main", main_task (SSeq (SLet Mut "a" (EWord "hi"))
                            (SExpr (call "eat" (AVal (EVar "a") ANil))))
                      (ELen "a"))].
Example word_use_after_call_move_refused : check_program word_use_after_call_move = false.
Proof. vm_compute. reflexivity. Qed.
Example word_use_after_call_move_goes_wrong : run 1000 word_use_after_call_move = Wrong.
Proof. vm_compute. reflexivity. Qed.

(* borrowck_moves/word_moved_twice. *)
Definition word_moved_twice : program :=
  [("eat", eat);
   ("main", main_task (SSeq (SLet Mut "a" (EWord "hi"))
                       (SSeq (SExpr (call "eat" (AVal (EVar "a") ANil)))
                             (SExpr (call "eat" (AVal (EVar "a") ANil)))))
                      (EInt 0))].
Example word_moved_twice_refused : check_program word_moved_twice = false.
Proof. vm_compute. reflexivity. Qed.
Example word_moved_twice_goes_wrong : run 1000 word_moved_twice = Wrong.
Proof. vm_compute. reflexivity. Qed.

(* borrowck_moves/branch_move_then_use: a move on one arm counts after
   the if. *)
Definition branch_move_then_use : program :=
  [("eat", eat);
   ("main", main_task (SSeq (SLet Mut "a" (EWord "hi"))
                            (SIf (EBin Lt (EInt 1) (EInt 2))
                                 (SExpr (call "eat" (AVal (EVar "a") ANil)))
                                 SSkip))
                      (ELen "a"))].
Example branch_move_then_use_refused : check_program branch_move_then_use = false.
Proof. vm_compute. reflexivity. Qed.
Example branch_move_then_use_goes_wrong : run 1000 branch_move_then_use = Wrong.
Proof. vm_compute. reflexivity. Qed.

(* borrowck_moves/loop_move_repeat: a move in a loop body is a move on
   the next pass too. *)
Definition loop_move_repeat : program :=
  [("eat", eat);
   ("main", main_task
      (SSeq (SLet Mut "i" (EInt 0))
      (SSeq (SLet Mut "a" (EWord "hi"))
            (SWhile (EBin Lt (EVar "i") (EInt 2))
               (SSeq (SExpr (call "eat" (AVal (EVar "a") ANil)))
                     (SAssign "i" (EBin Add (EVar "i") (EInt 1)))))))
      (EInt 0))].
Example loop_move_repeat_refused : check_program loop_move_repeat = false.
Proof. vm_compute. reflexivity. Qed.
Example loop_move_repeat_goes_wrong : run 1000 loop_move_repeat = Wrong.
Proof. vm_compute. reflexivity. Qed.

(* borrowck_lends/mut_lend_of_fixed: "an immutable binding cannot grant
   a mutable lend". *)
Definition mut_lend_of_fixed : program :=
  [("poke", poke);
   ("main", main_task (SLet Fixed "a" (EInt 4)) (call "poke" (ALendMut "a" ANil)))].
Example mut_lend_of_fixed_refused : check_program mut_lend_of_fixed = false.
Proof. vm_compute. reflexivity. Qed.
Example mut_lend_of_fixed_goes_wrong : run 1000 mut_lend_of_fixed = Wrong.
Proof. vm_compute. reflexivity. Qed.

(* mutability: a fixed pilot cannot be assigned. *)
Definition fixed_assign : program :=
  [("main", main_task (SSeq (SLet Fixed "a" (EInt 4)) (SAssign "a" (EInt 5))) (EVar "a"))].
Example fixed_assign_refused : check_program fixed_assign = false.
Proof. vm_compute. reflexivity. Qed.
Example fixed_assign_goes_wrong : run 1000 fixed_assign = Wrong.
Proof. vm_compute. reflexivity. Qed.

(* borrowck_lends/lend_param_write: no writes through a shared lend. *)
Definition poke_shared : task :=
  mkTask [mkParam Lend "p" TInt] (SAssign "p" (EInt 3)) (EVar "p") TInt.
Definition lend_param_write : program :=
  [("poke", poke_shared);
   ("main", main_task (SLet Mut "a" (EInt 1)) (call "poke" (ALend "a" ANil)))].
Example lend_param_write_refused : check_program lend_param_write = false.
Proof. vm_compute. reflexivity. Qed.
Example lend_param_write_goes_wrong : run 1000 lend_param_write = Wrong.
Proof. vm_compute. reflexivity. Qed.

(* borrowck_lends/move_out_of_lend_param: a lent parameter stays owned
   by the caller. *)
Definition peek : task :=
  mkTask [mkParam Lend "w" TWord] SSkip (call "eat" (AVal (EVar "w") ANil)) TInt.
Definition move_out_of_lend_param : program :=
  [("eat", eat); ("peek", peek);
   ("main", main_task (SLet Mut "a" (EWord "hi")) (call "peek" (ALend "a" ANil)))].
Example move_out_of_lend_param_refused : check_program move_out_of_lend_param = false.
Proof. vm_compute. reflexivity. Qed.
Example move_out_of_lend_param_goes_wrong : run 1000 move_out_of_lend_param = Wrong.
Proof. vm_compute. reflexivity. Qed.
