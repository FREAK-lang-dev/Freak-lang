category: fixes
---
Use the ordinary Clang driver for Windows builds that select a Clang configuration file. A consolidated probe does not establish which exact configuration bytes it read, so configuration-backed plans are neither cached nor used for direct linking.
