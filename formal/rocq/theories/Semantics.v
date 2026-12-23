(* ===================================================================
   Kernel FREAK: an instrumented reference interpreter
   ===================================================================
   Memory is a heap of slots. Each slot keeps the type it was created
   with and either a value or the moved marker (None). A frame maps each
   binding name to a slot plus the two permissions the binding carries:
   may it be written, and may it be moved out of.

   A `lend` or `lend mut` argument passes the caller's slot itself, so
   aliasing in this model is real. Every unsafe step ends the run in
   [Wrong]:
   - reading or lending a moved slot (use after move),
   - writing through a binding that is not writable (fixed pilot, lend),
   - moving out of a lent binding,
   - entering a task whose frame holds a writable or owning slot that
     another of its bindings also reaches (aliased lend mut),
   - any type mismatch,
   - reading or writing through a loan whose slot was moved or whose
     block has ended (a dangling loan, issue #324's class): when a
     block (an if arm, a loop pass) ends, every slot it created is
     marked dead, so a loan that outlives its source points at a dead
     slot.
   Fuel bounds every run, so [Timeout] means "ran out of fuel", never
   an error. *)

From Coq Require Import String ZArith List Bool Arith.
From FreakKernel Require Import Syntax.
Import ListNotations.

Definition cell : Type := (ty * option val)%type.
Definition heap : Type := list cell.

Record slot : Type := mkSlot {
  s_loc : nat;
  s_writable : bool;
  s_movable : bool
}.

Definition frame : Type := list (name * slot).

Inductive res (A : Type) : Type :=
| Ok (a : A)
| Wrong
| Timeout.
Arguments Ok {A} a.
Arguments Wrong {A}.
Arguments Timeout {A}.

(* Argument values, after the arguments are evaluated. *)
Inductive aval : Type :=
| AV (v : val)       (* by value *)
| AL (l : nat)       (* lend: the caller's slot *)
| ALM (l : nat).     (* lend mut: the caller's slot *)

Fixpoint upd (H : heap) (l : nat) (c : cell) : heap :=
  match H, l with
  | [], _ => []
  | _ :: r, 0 => c :: r
  | d :: r, S l' => d :: upd r l' c
  end.

Definition eval_bin (op : binop) (v1 v2 : val) : res val :=
  match op, v1, v2 with
  | Add, VInt a, VInt b => Ok (VInt (a + b))
  | Sub, VInt a, VInt b => Ok (VInt (a - b))
  | Lt, VInt a, VInt b => Ok (VBool (Z.ltb a b))
  | Eq, VInt a, VInt b => Ok (VBool (Z.eqb a b))
  | _, _, _ => Wrong
  end.

(* The end of a block: every slot at or above n (the heap size when the
   block started) dies. Slots keep their types, so a dangling loan still
   points at a slot of the right type, but it holds no value. *)
Definition kill_from (n : nat) (H : heap) : heap :=
  firstn n H ++ map (fun c : cell => (fst c, None)) (skipn n H).

(* The value a loan right-hand side makes. *)
Definition eval_rexpr (F : frame) (H : heap) (r : rexpr) : res (heap * val) :=
  match r with
  | RLend y =>
      match lookup y F with
      | Some s =>
          match nth_error H (s_loc s) with
          | Some (t, Some _) => Ok (H, VRef false t (s_loc s))
          | _ => Wrong
          end
      | None => Wrong
      end
  | RLendMut y =>
      match lookup y F with
      | Some s =>
          if s_writable s then
            match nth_error H (s_loc s) with
            | Some (t, Some _) => Ok (H, VRef true t (s_loc s))
            | _ => Wrong
            end
          else Wrong
      | None => Wrong
      end
  | RVar y =>
      match lookup y F with
      | Some s =>
          match nth_error H (s_loc s) with
          | Some (t, Some (VRef false t' l)) => Ok (H, VRef false t' l)
          | Some (t, Some (VRef true t' l)) =>
              if s_movable s then Ok (upd H (s_loc s) (t, None), VRef true t' l)
              else Wrong
          | _ => Wrong
          end
      | None => Wrong
      end
  end.

(* A slot is exclusive when its binding may write or move through it. *)
Definition slot_exclusive (s : slot) : bool := s_writable s || s_movable s.

Definition frame_locs (F : frame) : list nat := map (fun e => s_loc (snd e)) F.

(* The entry check for a callee frame: an exclusive slot is reached by
   exactly one binding. Two `lend` bindings may share a slot. *)
Definition frame_unique (F : frame) : bool :=
  forallb (fun e =>
    if slot_exclusive (snd e)
    then Nat.eqb (count_occ Nat.eq_dec (frame_locs F) (s_loc (snd e))) 1
    else true) F.

(* Build the callee frame. By-value parameters get fresh slots (they are
   bindings the callee owns and, as in V4, may reassign like a plain
   `pilot`); lends reuse the caller's slot, which must hold a value of the
   parameter's type. *)
Fixpoint bind_params (ps : list param) (avs : list aval) (H : heap)
  : option (frame * heap) :=
  match ps, avs with
  | [], [] => Some ([], H)
  | p :: ps', av :: avs' =>
      match p_mode p, av with
      | ByVal, AV v =>
          if ty_eqb (val_ty v) (p_ty p) then
            let l := length H in
            match bind_params ps' avs' (H ++ [(p_ty p, Some v)]) with
            | Some (F, H') => Some ((p_name p, mkSlot l true true) :: F, H')
            | None => None
            end
          else None
      | Lend, AL l =>
          match nth_error H l with
          | Some (t, Some _) =>
              if ty_eqb t (p_ty p) then
                match bind_params ps' avs' H with
                | Some (F, H') => Some ((p_name p, mkSlot l false false) :: F, H')
                | None => None
                end
              else None
          | _ => None
          end
      | LendMut, ALM l =>
          match nth_error H l with
          | Some (t, Some _) =>
              if ty_eqb t (p_ty p) then
                match bind_params ps' avs' H with
                | Some (F, H') => Some ((p_name p, mkSlot l true false) :: F, H')
                | None => None
                end
              else None
          | _ => None
          end
      | _, _ => None
      end
  | _, _ => None
  end.

Fixpoint eval_expr (n : nat) (P : program) (F : frame) (H : heap) (e : expr)
  : res (heap * val) :=
  match n with
  | 0 => Timeout
  | S n' =>
    match e with
    | EInt z => Ok (H, VInt z)
    | EBool b => Ok (H, VBool b)
    | EWord s => Ok (H, VWord s)
    | EVar x =>
        match lookup x F with
        | None => Wrong
        | Some s =>
            match nth_error H (s_loc s) with
            | Some (t, Some v) =>
                if is_copy t then Ok (H, v)
                else if s_movable s then Ok (upd H (s_loc s) (t, None), v)
                else Wrong
            | _ => Wrong
            end
        end
    | ELen x =>
        match lookup x F with
        | None => Wrong
        | Some s =>
            match nth_error H (s_loc s) with
            | Some (_, Some (VWord w)) => Ok (H, VInt (Z.of_nat (String.length w)))
            | Some (_, Some (VRef _ _ l)) =>
                match nth_error H l with
                | Some (_, Some (VWord w)) => Ok (H, VInt (Z.of_nat (String.length w)))
                | _ => Wrong
                end
            | _ => Wrong
            end
        end
    | EDeref x =>
        match lookup x F with
        | None => Wrong
        | Some s =>
            match nth_error H (s_loc s) with
            | Some (_, Some (VRef _ _ l)) =>
                match nth_error H l with
                | Some (t, Some v) => if is_copy t then Ok (H, v) else Wrong
                | _ => Wrong
                end
            | _ => Wrong
            end
        end
    | EBin op e1 e2 =>
        match eval_expr n' P F H e1 with
        | Ok (H1, v1) =>
            match eval_expr n' P F H1 e2 with
            | Ok (H2, v2) =>
                match eval_bin op v1 v2 with
                | Ok v => Ok (H2, v)
                | Wrong => Wrong
                | Timeout => Timeout
                end
            | Wrong => Wrong
            | Timeout => Timeout
            end
        | Wrong => Wrong
        | Timeout => Timeout
        end
    | ECall f a =>
        match lookup f P with
        | None => Wrong
        | Some t =>
            match eval_args n' P F H a with
            | Ok (H1, avs) =>
                match bind_params (t_params t) avs H1 with
                | None => Wrong
                | Some (Fc, H2) =>
                    if frame_unique Fc then
                      match eval_stmt n' P Fc H2 (t_body t) with
                      | Ok (Fc', H3) =>
                          match eval_expr n' P Fc' H3 (t_ret t) with
                          | Ok (H4, v) =>
                              if ty_eqb (val_ty v) (t_ret_ty t) then Ok (H4, v)
                              else Wrong
                          | Wrong => Wrong
                          | Timeout => Timeout
                          end
                      | Wrong => Wrong
                      | Timeout => Timeout
                      end
                    else Wrong
                end
            | Wrong => Wrong
            | Timeout => Timeout
            end
        end
    end
  end

with eval_args (n : nat) (P : program) (F : frame) (H : heap) (a : args)
  : res (heap * list aval) :=
  match n with
  | 0 => Timeout
  | S n' =>
    match a with
    | ANil => Ok (H, [])
    | AVal e rest =>
        match eval_expr n' P F H e with
        | Ok (H1, v) =>
            match eval_args n' P F H1 rest with
            | Ok (H2, avs) => Ok (H2, AV v :: avs)
            | Wrong => Wrong
            | Timeout => Timeout
            end
        | Wrong => Wrong
        | Timeout => Timeout
        end
    | ALend x rest =>
        (* Lending a local that holds a loan passes the loan's slot on. *)
        match lookup x F with
        | None => Wrong
        | Some s =>
            let l := match nth_error H (s_loc s) with
                     | Some (_, Some (VRef _ _ l')) => l'
                     | _ => s_loc s
                     end in
            match eval_args n' P F H rest with
            | Ok (H2, avs) => Ok (H2, AL l :: avs)
            | Wrong => Wrong
            | Timeout => Timeout
            end
        end
    | ALendMut x rest =>
        match lookup x F with
        | None => Wrong
        | Some s =>
            match nth_error H (s_loc s) with
            | Some (_, Some (VRef m _ l)) =>
                if m then
                  match eval_args n' P F H rest with
                  | Ok (H2, avs) => Ok (H2, ALM l :: avs)
                  | Wrong => Wrong
                  | Timeout => Timeout
                  end
                else Wrong
            | _ =>
                if s_writable s then
                  match eval_args n' P F H rest with
                  | Ok (H2, avs) => Ok (H2, ALM (s_loc s) :: avs)
                  | Wrong => Wrong
                  | Timeout => Timeout
                  end
                else Wrong
            end
        end
    end
  end

with eval_stmt (n : nat) (P : program) (F : frame) (H : heap) (s : stmt)
  : res (frame * heap) :=
  match n with
  | 0 => Timeout
  | S n' =>
    match s with
    | SSkip => Ok (F, H)
    | SLet m x e =>
        match eval_expr n' P F H e with
        | Ok (H1, v) =>
            let w := match m with Mut => true | Fixed => false end in
            Ok ((x, mkSlot (length H1) w true) :: F, H1 ++ [(val_ty v, Some v)])
        | Wrong => Wrong
        | Timeout => Timeout
        end
    | SAssign x e =>
        match eval_expr n' P F H e with
        | Ok (H1, v) =>
            match lookup x F with
            | None => Wrong
            | Some sl =>
                if s_writable sl then
                  match nth_error H1 (s_loc sl) with
                  | Some (t, _) =>
                      if ty_eqb t (val_ty v) then Ok (F, upd H1 (s_loc sl) (t, Some v))
                      else Wrong
                  | None => Wrong
                  end
                else Wrong
            end
        | Wrong => Wrong
        | Timeout => Timeout
        end
    | SExpr e =>
        match eval_expr n' P F H e with
        | Ok (H1, _) => Ok (F, H1)
        | Wrong => Wrong
        | Timeout => Timeout
        end
    | SSeq s1 s2 =>
        match eval_stmt n' P F H s1 with
        | Ok (F1, H1) => eval_stmt n' P F1 H1 s2
        | Wrong => Wrong
        | Timeout => Timeout
        end
    | SIf c s1 s2 =>
        match eval_expr n' P F H c with
        | Ok (H1, VBool b) =>
            match eval_stmt n' P F H1 (if b then s1 else s2) with
            | Ok (_, H2) => Ok (F, kill_from (length H1) H2)  (* branch locals die *)
            | Wrong => Wrong
            | Timeout => Timeout
            end
        | Ok _ => Wrong
        | Wrong => Wrong
        | Timeout => Timeout
        end
    | SWhile c body =>
        match eval_expr n' P F H c with
        | Ok (H1, VBool true) =>
            match eval_stmt n' P F H1 body with
            | Ok (_, H2) => eval_stmt n' P F (kill_from (length H1) H2) (SWhile c body)
            | Wrong => Wrong
            | Timeout => Timeout
            end
        | Ok (H1, VBool false) => Ok (F, H1)
        | Ok _ => Wrong
        | Wrong => Wrong
        | Timeout => Timeout
        end
    | SLetRef m x r =>
        match eval_rexpr F H r with
        | Ok (H1, v) =>
            let w := match m with Mut => true | Fixed => false end in
            Ok ((x, mkSlot (length H1) w true) :: F, H1 ++ [(val_ty v, Some v)])
        | Wrong => Wrong
        | Timeout => Timeout
        end
    | SSetRef x r =>
        match eval_rexpr F H r with
        | Ok (H1, v) =>
            match lookup x F with
            | None => Wrong
            | Some sl =>
                if s_writable sl then
                  match nth_error H1 (s_loc sl) with
                  | Some (t, _) =>
                      if ty_eqb t (val_ty v) then Ok (F, upd H1 (s_loc sl) (t, Some v))
                      else Wrong
                  | None => Wrong
                  end
                else Wrong
            end
        | Wrong => Wrong
        | Timeout => Timeout
        end
    | SStore x e =>
        match eval_expr n' P F H e with
        | Ok (H1, v) =>
            match lookup x F with
            | None => Wrong
            | Some sl =>
                match nth_error H1 (s_loc sl) with
                | Some (_, Some (VRef true _ l)) =>
                    match nth_error H1 l with
                    | Some (t, Some _) =>
                        if ty_eqb t (val_ty v) then Ok (F, upd H1 l (t, Some v))
                        else Wrong
                    | _ => Wrong
                    end
                | _ => Wrong
                end
            end
        | Wrong => Wrong
        | Timeout => Timeout
        end
    | SEnd x =>
        match lookup x F with
        | None => Wrong
        | Some sl =>
            if s_movable sl then
              match nth_error H (s_loc sl) with
              | Some (t, _) => Ok (F, upd H (s_loc sl) (t, None))
              | None => Wrong
              end
            else Wrong
        end
    end
  end.

(* Run a program: call `main()` with an empty heap. *)
Definition run (n : nat) (P : program) : res (heap * val) :=
  eval_expr n P [] [] (ECall "main"%string ANil).
