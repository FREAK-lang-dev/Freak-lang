// See freak_lld_shim.h. The only C++ in the backend bridge: LLD exposes its
// drivers as C++ functions and lld::lldMain only.
#include "freak_lld_shim.h"

#include "lld/Common/Driver.h"
#include "llvm/ADT/ArrayRef.h"
#include "llvm/ADT/StringRef.h"
#include "llvm/Support/raw_ostream.h"

#include <cstdlib>
#include <cstring>
#include <string>

// The drivers this build links, chosen per host by build_llvm_bridge.py:
// each pulls in its own LLD library (COFF's also wants libxml2 for manifest
// merging on Linux and macOS), so a host links only the formats it produces.
// wasm is always there: every host can target wasm32-unknown-wasip1.
#if defined(FREAK_LLD_ELF)
LLD_HAS_DRIVER(elf)
#endif
#if defined(FREAK_LLD_MACHO)
LLD_HAS_DRIVER(macho)
#endif
#if defined(FREAK_LLD_COFF)
LLD_HAS_DRIVER(coff)
LLD_HAS_DRIVER(mingw)
#endif
LLD_HAS_DRIVER(wasm)

namespace {

// lld::lldMain reports canRunAgain = false after a crash it recovered from;
// LLD's global state may then be corrupt, so later links are refused.
bool spent = false;

const lld::DriverDef drivers[] = {
#if defined(FREAK_LLD_ELF)
    {lld::Gnu, &lld::elf::link},
#endif
#if defined(FREAK_LLD_MACHO)
    {lld::Darwin, &lld::macho::link},
#endif
#if defined(FREAK_LLD_COFF)
    {lld::WinLink, &lld::coff::link},
    {lld::MinGW, &lld::mingw::link},
#endif
    {lld::Wasm, &lld::wasm::link},
};

// The names the standalone LLD tools are installed under, which lldMain also
// reads its driver from; only the drivers linked into this build count.
bool known_flavor(llvm::StringRef name) {
  size_t slash = name.find_last_of("/\\");
  if (slash != llvm::StringRef::npos)
    name = name.drop_front(slash + 1);
  if (name.ends_with_insensitive(".exe"))
    name = name.drop_back(4);
#if defined(FREAK_LLD_ELF)
  if (name == "ld.lld")
    return true;
#endif
#if defined(FREAK_LLD_MACHO)
  if (name == "ld64.lld")
    return true;
#endif
#if defined(FREAK_LLD_COFF)
  if (name == "lld-link")
    return true;
#endif
  return name == "wasm-ld";
}

void hand_back(char **messages, const std::string &text) {
  if (messages == nullptr)
    return;
  char *copy = static_cast<char *>(std::malloc(text.size() + 1));
  if (copy != nullptr) {
    std::memcpy(copy, text.data(), text.size());
    copy[text.size()] = '\0';
  }
  *messages = copy;
}

} // namespace

extern "C" int freak_lld_link(int argc, const char *const *argv, char **messages) {
  if (messages != nullptr)
    *messages = nullptr;
  if (argc < 1 || argv == nullptr || argv[0] == nullptr) {
    hand_back(messages, "freak_lld_link: no arguments\n");
    return FREAK_LLD_E_ARGS;
  }
  if (spent) {
    hand_back(messages, "freak_lld_link: an earlier link crashed; LLD cannot run again in this process\n");
    return FREAK_LLD_E_SPENT;
  }
  if (!known_flavor(argv[0])) {
    hand_back(messages, std::string("freak_lld_link: no LLD driver is named ") + argv[0] +
                            " in this build\n");
    return FREAK_LLD_E_FLAVOR;
  }
  std::string out_text, err_text;
  llvm::raw_string_ostream out(out_text), err(err_text);
  lld::Result result = lld::lldMain(llvm::ArrayRef<const char *>(argv, static_cast<size_t>(argc)), out, err, drivers);
  out.flush();
  err.flush();
  if (!result.canRunAgain)
    spent = true;
  hand_back(messages, out_text + err_text);
  return result.retCode;
}

extern "C" void freak_lld_free(char *messages) { std::free(messages); }
