# Accuracy on real projects

RemoteGuard was run on open-source Roblox projects and every high or critical finding was checked against the code. The patterns behind each false alarm or miss are kept as small scripts in `tests/fixtures/realworld/`, and the test suite checks that each one gives exactly the expected findings.

## Projects

Scanned on 2026-12-14 at these commits, and again with version 0.3.0 on 2026-12-22. No one has read every line of these projects, so other misses may exist.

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

| | First scan | 0.2.0 | 0.3.0 |
| --- | ---: | ---: | ---: |
| Remote handlers found | 114 | 115 | 115 |
| High or critical findings | 7 | 5 | 4 |
| Of those, false alarms we know of | 3 | 1 | 0 |

The first scan is from before 0.2.0 was finished. Version 0.3.0 lost none of the real findings.

False alarms fixed in 0.2.0:

- `Instance.new("Attachment", part)` was reported as client data choosing what code runs (RG004). Only the class name argument counts now.
- `if blocking then` on a client toggle was reported as an unchecked use (RG001). A plain truthiness test no longer counts as a use.
- Reading `GetAttribute` on a client object after only a `typeof` check was reported as high (RG003), the same as destroying or moving it. It is now medium: the read changes nothing, but the server still trusts data on an object the client picked. A client-chosen parent for `Instance.new` is reported the same way. Traitor's prop handler, which reads an attribute before its class check, went from high to medium.

Miss fixed in 0.2.0:

- `remote.OnServerInvoke = Shop.processPurchase`, with `function Shop.processPurchase` defined further down the file, was not seen as a handler. It is now, when the table and the function are each defined once in the file.

False alarm fixed in 0.3.0:

- The shop handler above looks the item name up in a fixed table and returns when it is missing, which is a real check that 0.2.0 did not recognize. Version 0.3.0 recognizes it when the table is a local built with only string keys, is only ever read by key, and the missing-item check that returns is the very next statement. Any other use of the table, such as writing to it, passing it on or giving it a metatable, keeps the finding (`tests/fixtures/realworld/lookup_table_checked.luau` and `lookup_table_unproven.luau`).

The four high findings left are real: a client can destroy any instance it names, place an explosion anywhere, send a value that breaks a length check, and pass an unchecked payload into item code.

## On projects it was not tuned on

The eight projects above helped shape the rules, so they flatter the tool. On 2026-12-22, version 0.3.0 was also run on 30 other open-source projects that had no part in building it. They came from a fixed shuffle of GitHub search results. RemoteGuard reported 427 high findings on them. Up to 12 per project were checked, 179 in all, and each one was labelled twice, separately.

| Result | High findings |
| --- | ---: |
| Real problem | 27 (15%) |
| The check is missing, but the worst result is an error in that one call | 88 (49%) |
| False alarm | 64 (36%) |

Most of the false alarms had one of four causes:

- The type is checked on the line that uses the value, such as `if type(x) == "number" then x else 0` (21).
- The file is a test (15).
- The script is an old copy the game no longer runs (12).
- A networking library checks the type before the handler runs (9).

Another 40 handlers were picked at random and read in full. Six client values in them could be abused, and RemoteGuard reported four.

The projects are not named here, because some of these problems are still in games people play.

## Known misses

- Version 0.3.0 does not read handlers connected with the old lowercase `:connect`. The 30 projects had about 90 of them. Later versions read them.
- RG002 accepts `if amount <= 0 then return end` as a range check. It does not notice that the upper limit is missing.
- NevermoreEngine binds ten of its server handlers through its own `Remoting` class (`self._remoting.Name:Connect(function(player, ...)` and `:Bind(`). RemoteGuard does not read these yet, so the nine handlers in the table are only about half of that project's.

## Known false alarms at low severity

These are reported as "low" because the value is passed to another function RemoteGuard cannot follow:

- Values forwarded with `...` to a method that validates them further down.
- Networking libraries that forward client data to user callbacks (Packet, Replica).
- A validator in another file (Imperium's lobby join).

The rate-limit rule (RG005, medium) is the most common finding. Most of these projects have no rate limit on their events, so those findings are accurate, but they are a judgment call for each game.
