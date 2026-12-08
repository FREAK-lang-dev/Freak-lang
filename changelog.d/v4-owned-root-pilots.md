category: v4
---
In bootstrap root mode, V4 now builds root pilots that are shapes, tuples or
fixed arrays holding words (`pilot hero = Hero { name: "Takeru" }`): a read
copies the global and a write frees the old words. Globals holding lists,
maps or handles are still refused by name.
