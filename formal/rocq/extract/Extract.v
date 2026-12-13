(* Extract the proven Kernel FREAK checker and interpreter to OCaml.

   kernel.ml/.mli come out of this file. kcheck.ml (hand-written) reads a
   program in the s-expression form that tools/fk2kernel.py prints and runs
   check_program on it, so its verdict is the one check_program_sound
   covers. The only trusted additions are the standard extraction mappings
   below: Coq strings become OCaml strings and Z becomes OCaml int. *)
From Coq Require Import Extraction.
From Coq Require Import ExtrOcamlBasic ExtrOcamlNativeString ExtrOcamlZInt.
From FreakKernel Require Import Syntax Semantics Checker.

Extraction Language OCaml.
Extraction "kernel.ml" check_program run.
