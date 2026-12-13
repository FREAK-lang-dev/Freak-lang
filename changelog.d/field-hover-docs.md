category: tooling
---
Hovering a shape field in freak-lsp (its declaration, a `Pilot { name: ... }`
literal key, or an access like `p.name` or `p.engine.thrust`) now shows the
field's type, instantiated for generic shapes, and its `---` doc comment.
Go to definition on those uses jumps to the field.
