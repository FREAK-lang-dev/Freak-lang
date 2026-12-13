# Kernel FREAK proofs. `make` builds every proof; `make check` also
# fails if any proof is unfinished or a headline theorem rests on an axiom.
#
# Needs Coq 8.18+ or Rocq 9 (`coq_makefile` or `rocq makefile` on PATH).
# On Ubuntu 24.04: sudo apt-get install coq

COQMAKEFILE := $(shell if command -v rocq >/dev/null 2>&1; then echo "rocq makefile"; else echo coq_makefile; fi)
COQC := $(shell if command -v rocq >/dev/null 2>&1; then echo "rocq compile"; else echo coqc; fi)

all: CoqMakefile
	$(MAKE) -f CoqMakefile all

CoqMakefile: _CoqProject
	$(COQMAKEFILE) -f _CoqProject -o CoqMakefile

# An admitted lemma or an extra axiom would make the theorems vacuous.
check: all
	@if grep -nE '(^|[^A-Za-z_])(Admitted|admit)[.]|^[[:space:]]*(#\[[^]]*\][[:space:]]*)?((Local|Global)[[:space:]]+)?(Axioms?|Parameters?|Hypothes[ie]s|Conjecture)[[:space:]]' theories/*.v; then \
	  echo "error: unfinished proof or axiom in formal/rocq/theories"; exit 1; fi
	$(COQC) -R theories FreakKernel Assumptions.v > assumptions.out
	@cat assumptions.out
	@test "$$(grep -c 'Closed under the global context' assumptions.out)" = 3 || \
	  { echo "error: a headline theorem depends on an axiom"; exit 1; }

# The proven checker as a program: extract Checker.check_program and the
# interpreter to OCaml (extract/kernel.ml) and link the kcheck driver.
# Needs ocamlfind + ocamlopt (Ubuntu: ocaml-nox ocaml-findlib).
kcheck: extract/kcheck

extract/kernel.ml: all extract/Extract.v
	cd extract && $(COQC) -R ../theories FreakKernel Extract.v

extract/kcheck: extract/kernel.ml extract/kcheck.ml
	cd extract && ocamlfind ocamlopt -package str kernel.mli kernel.ml kcheck.ml -o kcheck

# Run the proven checker and Meiya side by side on tests/v4_safety.
diff: kcheck
	python3 -u diff/diff_meiya.py --kcheck extract/kcheck

clean:
	if [ -f CoqMakefile ]; then $(MAKE) -f CoqMakefile clean; fi

.PHONY: all check kcheck diff clean
