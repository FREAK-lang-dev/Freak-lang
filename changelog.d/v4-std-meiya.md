category: v4
---
V4 checks every standard library module with its borrow checker (Meiya), and all of them pass. `std::zip` now builds on V4. `use std::runtime`, and V3.5's `http_server::` and `json_document::` builtins, are now refused with a message that names them.
