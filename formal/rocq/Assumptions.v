(* `make check` compiles this file and requires each headline theorem
   to depend on no axiom ("Closed under the global context"). *)
From FreakKernel Require Import Soundness Checker Examples.
Print Assumptions kernel_sound.
Print Assumptions checked_never_wrong.
Print Assumptions Examples.aliased_mut_args_ill_typed.
