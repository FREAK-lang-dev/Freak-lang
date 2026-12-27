#!/usr/bin/env python3
"""Execute generated V4 word programs with both ownership audits enabled.

ASan and UBSan are mandatory by default. --plain adds a portability proof; it
does not substitute for the sanitizer gate. The bootstrap compiler runs once,
and each authored native program is emitted and executed in its own process.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import tempfile


ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src/compiler/v4/tools"))
import build_v4 as build  # noqa: E402


EXPECTED = {
    "owned_words.fk": "café 🐱\ncafé 🐱\ncafé 🐱!\ncafé 🐱!!\ncafé 🐱\n\nA\0B\n-42\ntrue\n12.5\n",
    "owned_word_scopes.fk": "shadow\ninner\nsurvivor\nreplacement\ndefault return cleanup\n",
    "owned_word_return_temporary.fk": "first\nsecond\ntransfer\ntransfer\n",
    "owned_word_aggregates.fk": "6\nada!\nada+\n17\nada+\n21\nx#\n8\n8\nr+++\n3\nsecond\n",
    "temporaries_native.fk": ("1\npq\npq\n2\nx2\n6\nx3\n2\npq!\n<pq>\npqpq\n2\nab\ninner\npq\nc\ntwo!\n2\npq/7\nyes\n3\nab\n"
        "c\npq/4\nmatched\npq\n"),
    "temporaries_order_native.fk": ("make 1\n1\nmake 2\nace n2\nmake 3\nh3\nmake 4\nace n4\nmake 5\nace n5\nb6a7\nnoisy x\nnoisy y\n"
        "x.a8y.\nmake 9\nnoisy z\nmake 10\nn9z.n10\nneg-3\nmake 11\nmake 12\n2\na0b10\na1b11\na2b12\n"
        "p1t4\nnone\nmake 13\n4\ngh\nmake 14\nn14\n"),
    "operand_flow_native.fk": ("at 7\nat 1\nat 0\nyes 1\nyes 0\n5\n10\nat 1\nat 0\np1p0\n7\nat 0\np0!\nnone\nat 7\nat -1\n"
        "none\nat 4\nat 0\nat 6\nat 7\nat 8\nat 0\nat 0\n5\nabw5cdw3\n14\nw9w19\n0\nshown 1\nat 9\n"
        "shown 2\nshown 8\n17\nat 4\nat 2\nabck4k4<3>\nnone\n"),
    "drops_try_native.fk": "positivekeep\nnegative\nnegative\nnegative\n13\none!\nnone\nother\nother\n",
    "drops_native.fk": ("5\n9\n3\n13\n0\nsxxxxx\nh2\n4\ntaken\nrepaired\nl\nr\nsecond\nx1\n12\nmaybe\n3\n3\n"
                        "B\nuno\nnewer\ncd\n1\nrenamed\nreset\n5\n5\n6\n9\n9\n9\n1\n53\n9\nbox\n1\n0\n"),
    "lend_abi_native.fk": ("8\n16\n3\ntrue\ntrue\ntrue\ntrue\ntrue\n7\n13\n14\n14\n28\n20\n-1\n9\n0\n30\n12\n2\n3\nada\n"
                           "4\n0\n6\ngo!!\n4\n14\n29\n29\n100\n6\n18\n4\ngo!!?\n21\n15\n8\n11\n8\nyz\nl0!\nfresher\n7\n"),
    "lists_native.fk": ("4\n6\n10\n14\n304\n0\n5\np0\np1\np2\nextra\nreplaced\nreplaced\np2\n4\ncsolo\n"
                        "one1\ntwo2\nTakeru!\nMeiya!\nSumika!\n10\n14\np0\np1\n3\n2.5\n2\n14\n"),
    "lists_fill_native.fk": ("102\n231\nTakeru Meiya Takeru\nxyxyxy\nkkm1z\nkkm1z\nkkm1z\nab\nw2\npq1\n5\nnn8\n"
                             "3\nw2\nw3\nw2\nreplaced\n2\n2\n2\nt42\nw2\n2\nw7\nm7\n4\n"),
    "lists_nested_native.fk": ("Sumika/Takeru!/Meiya\n5\n5\n2\nKei\n13\nca\n43\n76\n3\nx\ny\nz\nz\nA!\nB!\n4\nkei\n149\n"
                               "0\n4\n15\n-1\n26\n7\n13\n5\nc\n6\nMitsurugi\n"),
    "lists_sums_native.fk": ("5\n206\n311\nagain\nnobody\nnobody\nnobody\nnobody\nheld\n13\nskip\nfound\n"
                             "ok a\nerr 4\nok c\nok c\nE replaced\nE no\nbad\n7\n2\n1014\n0\n104\n4\n"
                             "ok x\nerr 9\nok yz\nlog\nfirst again\n"),
    "maps_native.fk": ("10\n3\nSumika\nTakeru!\n3\n100\n9850\n34\n66\nfalse\n16\n-1\n66\n2\nuno\ntres\n"
                       "none\n6\nk\n1\n2\ntrue\ntrue\nfalse\n1\n20\n4\n"),
    "lend_slots_native.fk": "10\n1\n42\n6\n10\n32\n40\n1\n1\n0\nTakeru\n5\n11\n300\n20\n",
    "lend_slot_stores_native.fk": "40\n30\n72\n13\n5\n6\n1\nMeiya 2\n8\n1\n2\n50\n1\n12\n",
    "maps_control_native.fk": "-1\nside ran\nfalse\ntrue\ntrue\n1\nyes\nnoyes\nside_int ran\n-2\n0\n7\n",
    "shared_native.fk": ("Takemikazuchi\n3\ntrue\nfalse\ntrue\nTakemikazuchi\n108\ntrue\nShiranui\n108\n108\nfalse\n216\n"
                         "Shiranui\n108\nfalse\nGekishin\n9\nfalse\n4\nfalse\n1\nShiranui\n108\nShiranui\n108\n7\nKasumi\n5\nShiranui\n108\n"),
    "shared_fields_native.fk": ("90\n35\n80\n3\nnew-1 lead-40\nswap-7\n5\n2\nleft-2\nslot-9\nempty\n"
                                "kid0 under root\nkid1 under root\n12\ndeep-13\nwrapped\n"),
    "shared_views_native.fk": "3\ninner-3 3\n3\n3\n9\n5\n21\n3\n300\n3\n3\nstart!\nline 1\nline 2\n8\n9\n9\n",
    "shared_sums_native.fk": ("3\nnow 9\nempty\n5\nnick!\nnick!?\nnick!\ncd\n7\nbad x\n8\nbad zz\n4\n1\n-1\n"),
    "sum_methods_native.fk": ("9\n7\n41\nover Yukikaze\nYukikaze#1\nquiet\n11\nno tag for Yukikaze-II\n5\n-1\n3 red\nno hull\n6\n0\n6\n77\n"
                              "Yukikaze-II>new\n12\n12\n0\n"),
    "sum_payloads_native.fk": ("s3\nnone\ns7\nn2\nbad -4\n4\nhi!\n2\nef\ns1\n-\ns2\ns4\n0\np1\nbad0\nb2\nfive!\ngone\nseven\n"),
    "sum_slots_native.fk": "2\n3\nZoe\nnone\nw1\nerr\n5\n5\n0\nsilent\nok\ndeep\nf1\nar\n3\n",
    "sum_recursive_native.fk": "a!\nb!\nc!\n3\nc!\n1\nleaf\nleaf\nleaf\nleaf\n11\n",
    "closures_owned_native.fk": ("w1w2\n1\nxy\n7\n2\n2\n2\n2\nw1\nw9\n2\nw4!\n2\n4\nzero!\nw7abc\n2\nend\nabw1w2\n2\nw2?\n3\nw4\nnewer\n"
                                "w4w3\nw5\n5\nw56\n6\ntw0w1w2\n14\nw9w8\n6\n5\n"),
    "clone_values_native.fk": ("hangar\n21\ncaptain\n3\n2\n3\n6\n13\ndock\nok 3\ncdab\nqr\nqr\nbravo\n3\nxyxy\n4\n4\n0\n"),
    "c_names_native.fk": "<a><bc>\n42\n9\nlocalhost:8080\n9\n",
    "fill_cloneable_native.fk": "122\nclone t1\nclone t1\nt1t1't1'\nclone x1\nclone x1\nx1'x1'\n12\nb1+\n5\ncloned\nclone g1\nclone g1\ng1'\n",
    "when_places_native.fk": ("103\n5\n-1\n3\nLancer1!\n16\n2\nagain blue\nblue\n0\n8\nvhf\nHive8\n"),
    "shared_dyn_native.fk": "ok 15\nicon\nbutton ok\nbutton made\nbutton ok\n41\n56\npanel root 71\n71\nbusy\n11671\nbutton ok\nbutton made\ngone\n9\n",
    "dyn_carriers_native.fk": ("scout\ntank T5\n4\n8\n5\ntank T5\ntank T1\n0\nbad id -1\n1\ntank T1\nbad id -3\nbad id -3\n-3\nno dock -3\n"
                               "tank T9\n2\n7\n3\n0\nskipped\n7\n"),
    "dyn_task_values_native.fk": "1\n3\n5\n5\n5\n6\n1\n3\n6\n6\n6\n4\n400\n6\n8\n1031\n20\n60\n",
    "map_handles_native.fk": "6\ntank T5\ntrue\n2\n70\n70\n2\n2\n6\ndropped 8\nP4 scout\n5\n5\ntank T1, scout\n",
    "dyn_lists_native.fk": "pilot P3\ndrone 7\npilot P5\ndrone 7\n23\n-7\npilot P3\n4\nalpha 31\ndrone 2\ndrone 1\nbravo 9\npilot P9\n1\n0\n2\n4\n6\npilot P8\ndrone 8\n",
    "raw_alloc_native.fk": "8\n1\n16\n8\n3\n16\n8\ntrue\nfalse\n285\n0\n7\n7\n5\ntrue\n42\n0\nfalse\nfalse\ndone\n",
    "dyn_owned_native.fk": ("pilot Takeru\npilot Takeru\ncount 6\npilot Cadet9\npilot Cadet30\npilot Cadet3\ncount 0\n"
                            "pilot Cadet6\n3\npilot Cadet2\nfarewell Cadet8\ntally #9\nsquad of count 0\nmedal #5\n"
                            "pilot Cadet12\n110\n"),
    "word_append_native.fk": "seed-a-b\nseed-a-b\nonetwothree onetwo\nabcdabcd-abcdabcd\nxyz3/4\n150\n<0><1><2><3><38><39>\n★é! 3 6\ntstart startx;yy; 10\n",
    "drops_temporaries_native.fk": "40\n6\n50\n9\n3\n",
    # Copy of check_v4.NATIVE_PARITY_BLOCKER_PROGRAMS' word_uppercase row.
    "word_uppercase.fk": ("a\0b\nA\0B\nA\0B\nSTRASSE \u0399\u0308\u0301 FFI \u02bcN \u01c4\n"
                          "\u03a3\u03a3 \u03a9 \u4e2d\U0001f642 ALREADY UPPER\nGET /\n2\n"),
    # Copy of check_v4.NATIVE_PARITY_BLOCKER_PROGRAMS' list_pop row.
    "list_pop_native.fk": "3 left 2\n11\nSumika\nSumika!;Meiya;Takeru;\n0\nYui 7 1\nc1\n109\n22\n",
    "word_interpolation.fk": "Ada: count=7; rate=1.25; ready=true\nAda\ninner\nAda\nhi Ada\nleft\0right é\n{} {{name}} {name()}\nopen {name\n",
    # Tier 4 surface rows whose programs own words (copies of their
    # check_v4.py expectations).
    "eventually_native.fk": ("== early return\nopen\nearly\nclose\n0\n== normal return\nopen\nuse 3\nclose\n3\n"
                             "== branch fall-through\nin branch\nbranch close\nafter branch\nafter branch\n"
                             "== lifo\nbody\ndefer 3\ndefer 2\ndefer 1\n"
                             "== words\nclosing hello world\nhello world\ninner close inner early\nclosing hello early\ninner early\n"
                             "== loops\niteration 1\niteration close 1\nbreak close\niteration close 2\neach close 1\neach 2\neach close 2\n"
                             "after loops\ntask close\n== when\narm one\narm close\n1\narm other\n2\n"
                             "== nested\nnested body\nouter defer body\ndefer inside defer\n== lexical names\ninner x 2\nouter x 1\n"
                             "== returned words\nfirst!\nparam was hi!\nhi!\n== emitted twice\nmissing file\nfell through\nmissing file\n"
                             "== eventually if\nmission\nretreat\nmission\nmission complete\n"
                             "== void return\nvoid value\nvoid close\n"
                             "== returned fields\nclosing Meiya\nMeiya\n"
                             "== closure in eventually\nclosure close\n1\nclosure close\n2\n"),
    "isekai_native.fk": "reborn with 9999\nthe old world fades\n9999\nsystem administrator\n10\n14\n",
    "foreshadow_native.fk": "the sword waits: type-94\nthe culprit wore red\n4\n",
    "c_words_native.fk": ("count_l=3\ngreeting=hello world\nlengths=11006\nscalars=5\nlead_bytes=1\nbyte_3=195\nnul_len=3\n"
                          "nul_count=1\nsame_storage=yes\ncopy_storage=no\ncopy_bytes=yes\nother_bytes=no\nempty_len=11\n"
                          "callsign_k=1 rank=2\nsquad_a=1\nchecksum_total=100320\nchecksum=3582672807\nmoved=Valkyrie\nshort_len=-11\n"),
    "parity_blockers_native.fk": ("Takeru\npilot Takeru rate 2.5\n3\nTakeru\n13\n5\nhi there\nTakeru?\n8\na!\nb!\nb\n1\n15\n"
                                  "Meiya!\nlog+\n48\n"),
    "bootstrap_roots_native.fk": ("12 true Hello, world! 13\nPoint x: 3\ndist_sq: 25\np 10 4 seg 3 2\n7\np 5 6 seg 10 2\n7\n"
                                  "177\n17\n8\nlog!\n67\n70\n61\n15\n"),
    # Root pilots that hold words: reads deep-copy, writes drop the old words.
    "owned_roots_native.fk": ("name: Takeru\nname again: Takeru\nTakeru\nTakeru!\nTakeru!\nKei\nHaruka 1\nYui\nA-01\n"
                              "Mitsuki\nSumika\nKasumi\nMitsuki\nHaruka Sumika A-01\nHaruka Sumika A-01\nKasumi\nSumika\nHaruka Kasumi A-01\nKei Kasumi A-01\n"),
    # std::convert and std::version from std/ over owned trim/replace/repeated results.
    "std_text_native.fk": ('apple <<= banana\napp <<= apple\nsame <=>= same\nZebra <<= apple\nz <<= é\n[padded]\n[]\n'
                           'mission / alpha / beta\nbb abc abc\n============|||\nff 1010 100 -z\n-8000000000000000 \n'
                           '7 -1 15\n-1234 0 0\n255 170 -15 1295\ntrue true false\n1.4.2 pre=beta.3 build=build.9\n'
                           '1.4.2-beta.3+build.9 -> 1.4.3 1.5.0 2.0.0\n-1 1 0\nyes no\nyes no no\n'
                           'satisfies 1.5.0 [^1.2.0] yes\nsatisfies 2.0.0 [^1.2.0] no\nsatisfies 0.2.5 [^0.2.1] yes\n'
                           'satisfies 0.3.0 [^0.2.1] no\nsatisfies 2.4.9 [~2.4.0] yes\n'
                           'satisfies 1.9.0 [>=1.0.0 <2.0.0] yes\nsatisfies 2.0.0 [>=1.0.0 <2.0.0] no\n'
                           'satisfies 0.9.1 [=0.9.1] yes\nsatisfies 3.0.0 [*] yes\nmatches yes\n'),
    # std::json from std/: copy of its check_v4.NATIVE_STD_PROGRAMS row.
    "std_json_native.fk": 'true\no 5\nTakeru\n2.5\n13\n4 -2 true true\ncafé 🙂 "q"\ntrue false tags\n{"name":"Takeru","rank":2.5,"wins":12,"tags":[1,-2,true,null],"note":"café 🙂 \\"q\\""}\n{\n  "squad": "A-01",\n  "list": [\n    7,\n    0.25,\n    false\n  ]\n}\n[[1,[2,[3]]],{"a":{"b":[]}}]\nfalse 12\nexpected \']\' got \'}\'\n["日本 é","aqb\\"",1.5e3,"ü"] 4\n9\nunexpected \'ü\'\nunexpected \'t\'\n',
    # Copy of check_v4.NATIVE_PARITY_BLOCKER_PROGRAMS' word_to_num row.
    "word_to_num_native.fk": "3.14\n-12\n5\n5\n0.001\n0\n1.52\n" + "nobody\n" * 11 + "2.25\n2\n1\n4.5\n0\n",
    # Copy of check_v4.NATIVE_V35_METHODS_EXPECTED: split pieces, fills, clears.
    "v35_methods_native.fk": ("true\nfalse\n3, 5\n100\n0\n100\n0\n1.5;1.5\ntrue\ntrue true\nfalse\n8\nin\nw2,w2\n0\n4\n"
                              "a|b||c\ntrue\nfalse\na|b||c|ax\none+two+\nagain\n1\nwhole\nx\ny\nz\nabc\nab\n0\n"
                              "Yuuko & Sumika!\n0\n0\n0\npq\n0\ndeeper\ntrue\n-9223372036854775808\n9223372036854775804\n"
                              "9223372036854775805\n15\n-9223372036854775808\n-9223372036854775808\n5\n"),
    # Copy of check_v4.NATIVE_PARITY_BLOCKER_PROGRAMS' std_json_nul row.
    "std_json_nul_native.fk": "true\n5\ntrue\n3\n26\n",
    # std::json stays linear on 15,001 literals (two second bound).
    "std_json_scale_native.fk": "15001\ntrue\n",
    # std::string from std/: word_builder reversals, byte_at scans, trims and offsets.
    "std_string_native.fk": ('repeat hahaha\npad [000042] [hi...] [**mid***]\nreverse KAERF olléh b本日a []\nchars 5 2 0\n'
                             'count 2 3 0\nsplit one|two|three join one-two-three\nclasses yes yes yes no\naffixes yes yes yes no\n'
                             'trim [x y] [x ] [ x] yes\nreplace a+b+c bcd\nindex 2 5 4 -1\nstrip body body\n'
                             'big 100000\n'),
    # std::algorithm from std/: array-handle gets, word_builder finishes, List<word> sorts.
    "std_algorithm_native.fk": ('-7,007,13,13,42\n2\n-1\n68\n42\n-7\n2\n4\n42 42 13 007 -7\ncopy|42|13|007|-7\n42\n2\n'
                                'false\n[ Apple apple fig pear]\n-2\n1\n3\n3\n5\n9\nalpha\nalpha\nbravo\ncharlie\ndelta\n'),
    # ByteBuffer read_word/to_word owners and write_word loans.
    "std_bytes_native.fk": "Meiya\n22\n0\n65\n258\n258\nMeiya\n0\n0\n0\n1\nMeiya\n5\nA\n0\ntrue\ntrue\n",
    # fs::list_dir, exec_capture, executable_path owners; lent shell commands.
    "std_shell_native.fk": "made yes\nlisting [only.txt]\nmissing []\ndeleted yes\nempty []\nrmdir 0\ngone yes\nstatus 4\ncaptured [valkyrie]\nenv [Takeru]\nexecutable yes\nterminal no\nwindows matches yes\n",
    # Command ticket stdout/stderr/error owners and lent configuration words.
    "std_command_native.fk": "ready 0\nrun 2\nstatus 2 exit 5 signal 0\nstdout [child env [Sumika] cleared []]\nstderr [child complains]\nstderr bytes yes\nerror []\nspawn 1\nwrite 0\nwait 2 pending yes\nechoed [echo [Kasumi]]\nmissing 3 error yes\nbefore inherit\nchild env [] cleared [Haruka]\ninherit 2\npolled 2\n",
    # fs result words, entries and sha256 owners; lent paths and names.
    "std_fs_checked_native.fk": "mkdir yes\nwrite yes\nappend yes\nexclusive yes\nexclusive again no error yes\nread [Sumika Kagami]\nbytes 13\nsha256 23882c1144eb4e290267a739b36b0f937c023d00c30a016f8219a3b7787efb2d\nstat kind 1 size 13 modified yes\ndir kind 2\nabsent ok no missing yes\nrename yes\nlisted 2 yes\ncanonical yes\nopen dir yes\nmkdir relative yes\nread relative [Sumika Kagami]\nremove relative yes\nsource [Sumika Kagami]\nwrite raw yes\nraw source ok no error yes\nraw relative ok no error yes\nremove raw yes\nread checked [Sumika Kagami]\nabsent refused yes\nrmdir inner yes\nremove note yes\nrmdir root yes\ngone yes\n",
    # Received words are owners; hosts and sent words are lent.
    "std_tcp_native.fk": "listen status 0\nport chosen yes\nconnected 0 0\nsent 8\nreceived [Valkyrie]\npartial yes\nanswer 2 [ck]\nafter close 0 eof yes\nlegacy sent 6\nlegacy heard [Takeru] 6\nlegacy recv [Meiya]\nlegacy accent [\u00e9] 1\nlegacy invalid 65533\nlegacy whole 1 128169\nlegacy rest []\n",
    # json_document words and ByteBuffers are owners; lent keys and text.
    "std_json_document_native.fk": 'ok 1\nmissing kind 0\nnull kind 1\ncount 4\nnumber 9007199254740993\nbool 1\nstring [h\u00e9]\nnul bytes 3\nfirst key [x]\nreparsed 1\nbyte 97\nbyte 0\nbyte 98\nbad ok 0\nbad at 3\nbad [expected JSON value]\nduplicate 0 [duplicate object key]\nappend null 1\nappend bool 1\nappend number 1\nappend string 1\ninsert 1\ninsert bytes 1\nlookup bytes 4\nlent lookup 4\ninsert accent 1\nset root 1\n{"items":[null,false,-0.0100E+999,"quote\\"\\u000a"],"\\u0000":"\\u0000","jp":"\u65e5\u672c \u00e9"}\nattach 1\nattach again 0\ntwice 0 [child is already attached or is the root]\n',
    # Request words and ByteBuffers are owners; header names, text and send_bytes are lent.
    "std_http_server_native.fk": 'refused bind 2 [non-loopback bind requires explicit opt-in]\nbound 0 port yes\nopen 0 []\nworker 0\nstatus 0\nrequest GET /hello/Takeru?mood=hype&x=1 path /hello/Takeru query [mood=hype&x=1]\npeer 127.0.0.1 port yes\n  host: 127.0.0.1 trailer 0\n  x-pilot: Meiya trailer 0\nfind x-pilot 1 missing -1\nheader bytes 5\nresponse header 1\nsent 1\nHTTP/1.1 200 OK (text/plain; charset=utf-8) [Hello, Takeru \u00e9]\nrequest POST /echo path /echo query []\npeer 127.0.0.1 port yes\n  host: 127.0.0.1 trailer 0\n  transfer-encoding: chunked trailer 0\n  x-repeat: first trailer 0\n  x-repeat: third trailer 1\nrepeat second 3\nbody 5\nstatus set 1\nsent 1\nstill mine 5\nHTTP/1.1 201 Created (application/octet-stream) [hello]\njson ok 1 name Sumika\nsent 1\nHTTP/1.1 200 OK (application/json) [{"name":"Sumika"}]\nfile 0 [cannot open response file]\nHTTP/1.1 404 Not Found (text/plain; charset=utf-8) [missing]\nfailed status 400 [malformed HTTP request framing]\nHTTP/1.1 400 Bad Request (text/plain; charset=utf-8) [Bad Request\n]\nlive 0 0 0 retained under 64 KiB yes\n',
    # Words and ByteBuffers on an oni's own stack live across its parks.
    "oni_native.fk": 'ready 3 live 3\noni 1 woke, oni 1 kept its notes\noni 2 woke, oni 2 kept its notes\noni 3 woke, oni 3 kept its notes\nstate 1\nreturned 144 state 4\nreleased 0\ndeep 3000\nwoken 1 late 3\ncancelled 5 curfew 6\ncurrent inside true outside 0\nparent done\noni 4 woke, oni 4 kept its notes\ntotal 3000 live 0 waiting 0\n',
}
# V3-shaped scripts build in bootstrap root mode (build_v4.py --bootstrap-root).
BOOTSTRAP_ROOT = {"bootstrap_roots_native.fk", "owned_roots_native.fk", "std_json_nul_native.fk"}

# Programs that lend words to C link their real C helpers from examples/.
C_HELPERS = {
    "c_words_native.fk": "c_words_native_helpers.c",
}


def assert_native_output(result, expected: str, *, platform: str | None = None) -> str:
    """Require exact output; normalize only the Windows CRT text newlines."""
    platform = sys.platform if platform is None else platform
    actual = result.stdout.replace("\r\n", "\n") if platform == "win32" else result.stdout
    if (result.returncode, actual, result.stderr) != (0, expected, ""):
        raise RuntimeError(
            "expected exit0, exact output and empty stderr; "
            f"actual exit={result.returncode}, stdout={result.stdout!r}, stderr={result.stderr!r}")
    return actual


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--clang", default=os.environ.get("FREAK_CLANG") or shutil.which("clang"))
    parser.add_argument("--plain", action="store_true")
    parser.add_argument("--compiler-opt", type=int, choices=(0, 1, 2, 3), default=2)
    parser.add_argument("--jobs", type=int, default=max(1, min(4, os.cpu_count() or 1)))
    parser.add_argument("--report", type=Path)
    args = parser.parse_args()
    if not args.clang:
        parser.error("clang is required; the generated native gate cannot be skipped")

    checks = build.checks
    compiler = build.bootstrap(args.clang, args.compiler_opt)
    target = build.host_target()
    report = {"target": target, "sanitizers": not args.plain,
              "ownership_audits": ["C", "LLVM"], "programs": []}
    sanitizer_variables = ("ASAN_OPTIONS", "LSAN_OPTIONS", "UBSAN_OPTIONS")
    previous = {name: os.environ.get(name) for name in sanitizer_variables}
    try:
        for name in sanitizer_variables:
            os.environ.pop(name, None)
        if not args.plain:
            os.environ["ASAN_OPTIONS"] = "halt_on_error=1:detect_leaks=1:exitcode=86"
            os.environ["UBSAN_OPTIONS"] = "halt_on_error=1:print_stacktrace=1:exitcode=85"
        with tempfile.TemporaryDirectory(prefix="freak-v4-owned-codegen-") as temporary:
            from concurrent.futures import ThreadPoolExecutor

            directory = Path(temporary)
            audit_flags = (
                "-DFREAK_RUNTIME_OWNERSHIP_AUDIT=1",
                "-DFREAK_C_RUNTIME_OWNERSHIP_AUDIT=1",
            )
            extra_cflags = audit_flags if args.plain else (
                *audit_flags,
                "-g",
                "-fsanitize=address,undefined",
                "-fno-omit-frame-pointer",
            )
            # Precompile the shared runtime objects once before fanning out across programs.
            build.native_runtime_objects(args.clang, opt=2, extra_cflags=extra_cflags)

            def run_one(item: tuple[str, str]) -> tuple[dict, str]:
                name, expected = item
                source = checks.V4_ROOT / "examples" / name
                module = build.emit_module(compiler, source, target,
                                           root_mode="bootstrap" if name in BOOTSTRAP_ROOT else "strict")
                llvm_path = directory / (name + ".ll")
                llvm_path.write_bytes(module.encode("utf-8"))
                binary = directory / (name + (".exe" if os.name == "nt" else ".native"))
                extra_sources = (str(checks.V4_ROOT / "examples" / C_HELPERS[name]),) if name in C_HELPERS else ()
                command = build.cached_native_link_command(
                    args.clang, llvm_path, binary,
                    opt=2, extra_cflags=extra_cflags, extra_sources=extra_sources,
                )
                linked = checks.run_with_heartbeat(
                    command, label=f"owned word native link: {name}",
                    timeout_seconds=120, memory_limit_mb=512,
                )
                if linked.returncode != 0:
                    raise RuntimeError(f"{name} native link failed:\n{linked.stdout}{linked.stderr}")
                native = checks.run_with_heartbeat(
                    [str(binary)], label=f"owned word native execute: {name}",
                    timeout_seconds=30, memory_limit_mb=128,
                )
                actual = assert_native_output(native, expected)
                entry = {
                    "source": name,
                    "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
                    "module_sha256": hashlib.sha256(module.encode("utf-8")).hexdigest(),
                    "stdout_sha256": hashlib.sha256(actual.encode("utf-8")).hexdigest(),
                    "status": "pass",
                }
                msg = (f"{name}: exact native output, zero owners, "
                       + ("plain portability PASS" if args.plain else "ASan + UBSan PASS"))
                return entry, msg

            items = list(EXPECTED.items())
            workers = max(1, min(args.jobs, len(items)))
            with ThreadPoolExecutor(max_workers=workers) as pool:
                for entry, msg in pool.map(run_one, items):
                    report["programs"].append(entry)
                    print(msg, flush=True)
    finally:
        for name, value in previous.items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
