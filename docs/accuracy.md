# Accuracy on real projects

RemoteGuard was run on open-source Roblox projects and every high or critical finding was read by hand. The patterns behind each false alarm or miss are kept as small scripts in `tests/fixtures/realworld/`, and the test suite checks that each one gives exactly the expected findings.

## Projects

Scanned on 2026-12-14 at these commits. No one has read every line of these projects, so other misses may exist.

| Project | Commit | Script files | Remote handlers |
| --- | --- | ---: | ---: |
| [Quenty/NevermoreEngine](https://github.com/Quenty/NevermoreEngine) | `3e65218` | 1,826 | 9 |
| [Skekdog/Traitor](https://github.com/Skekdog/Traitor) | `af1798d` | 450 | 42 |
| [Skekdog/Imperium](https://github.com/Skekdog/Imperium) | `ff2ba4e` | 103 | 25 |
| [elomala/Fighting-game](https://github.com/elomala/Fighting-game) | `6dbeb8f` | 70 | 30 |
| [frrazer/roblox-game-boilerplate](https://github.com/frrazer/roblox-game-boilerplate) | `d389bbd` | 36 | 6 |
| [thegamerbay/simple-roblox-game](https://github.com/thegamerbay/simple-roblox-game) | `4956ffb` | 21 | 1 |
| [evaera/Cmdr](https://github.com/evaera/Cmdr) | `ba4f0ff` | 86 | 1 |
| [Sleitnick/AeroGameFramework](https://github.com/Sleitnick/AeroGameFramework) | `3b83b84` | 34 | 1 |

Four more projects (paint-or-hide, speakup, slime-defense, Kampfkarren/Roblox) bind their remotes through a networking library, so RemoteGuard found no handlers there. That is a known limit, listed in the README.

## Results

| | Before | After |
| --- | ---: | ---: |
| Remote handlers found | 114 | 115 |
| High or critical findings | 7 | 5 |
| Of those, false alarms we know of | 3 | 1 |
| Known missed handlers | 1 | 0 |

Fixed false alarms:

- `Instance.new("Attachment", part)` was reported as client data choosing what code runs (RG004). Only the class name argument counts now.
- `if blocking then` on a client toggle was reported as an unchecked use (RG001). A plain truthiness test no longer counts as a use.
- Reading `GetAttribute` on a client object after only a `typeof` check was reported as high (RG003), the same as destroying or moving it. It is now medium: the read changes nothing, but the server still trusts data on an object the client picked. A client-chosen parent for `Instance.new` is reported the same way. Traitor's prop handler, which reads an attribute before its class check, went from high to medium.

Fixed miss:

- `remote.OnServerInvoke = Shop.processPurchase`, with `function Shop.processPurchase` defined further down the file, was not seen as a handler. It is now, when the table and the function are each defined once in the file.

Of the five high findings left, four are real: a client can destroy any instance it names, place an explosion anywhere, send a value that breaks a length check, and pass an unchecked payload into item code. The fifth is the shop handler above: it looks the item name up in a fixed table and returns when it is missing, which is a real check that 0.2.0 did not recognize. The next release recognizes it when the table is a local built with only string keys, is only ever read by key, and the missing-item check that returns is the very next statement. Any other use of the table, such as writing to it, passing it on or giving it a metatable, keeps the finding (`tests/fixtures/realworld/lookup_table_checked.luau` and `lookup_table_unproven.luau`).

## Known false alarms at low severity

These are reported as "low" because the value is passed to another function RemoteGuard cannot follow:

- Values forwarded with `...` to a method that validates them further down.
- Networking libraries that forward client data to user callbacks (Packet, Replica).
- A validator in another file (Imperium's lobby join).

The rate-limit rule (RG005, medium) is the most common finding. Most of these projects have no rate limit on their events, so those findings are accurate, but they are a judgment call for each game.
