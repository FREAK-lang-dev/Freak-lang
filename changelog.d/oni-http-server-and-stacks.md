category: runtime
---
Inside an oni, `http_server::next_request` now parks instead of blocking the thread, and several requests can be out at once, each answered from its own oni (akuma's hyakki mode relies on this). Finished oni stacks are reused instead of being unmapped. Going past the ~32,000 live-oni limit on Linux, or running off an oni's stack, now prints a message that says what happened.
