category: v4
issues: 270
compat: V4 now refuses a statement that uses a value again after moving it, such as `hull(ship) + hull(ship)`. Clone the value for the first use, or let the task take it as `lend`.
---
V4's borrow checker now catches a shape or one of its fields moved twice inside one statement, including inside an interpolated string. Such programs compiled before and stopped at run time with a word panic.
