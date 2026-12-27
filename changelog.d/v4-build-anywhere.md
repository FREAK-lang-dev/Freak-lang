category: v4
issues: 620
---
`freak build --v4` works in every folder you can write, as V3.5 does: a second Windows drive (`D:\`), a folder another account owns (a container's bind mount), a shared folder, and a folder reached through a link (`/tmp` on macOS). It used to refuse them with "file publication requires safe owned destination". It also works when *FREAK* itself was started through a link, as Scoop does.
