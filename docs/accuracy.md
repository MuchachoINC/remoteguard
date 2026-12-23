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

The code after 0.3.0 (not released yet) follows a value into functions and methods in the same file, and reads whole conditions. It reports six. The unchecked payload is now low, because the item code is in another file. Two findings went from low to high: an effect request sent on to every other player unchecked, and a clock calculation that fails when the value isn't a number. Neither is a false alarm, though the second only breaks that one call. The sixth is a false alarm: Imperium checks a lobby setting as a number or against a list, depending on the setting, and RemoteGuard can't tell that every setting is one of the two kinds.

## On projects it was not tuned on

The eight projects above helped shape the rules, so they flatter the tool. On 2026-12-22 it was also run on two sets of 30 other open-source projects, taken in order from a fixed shuffle of GitHub search results.

- **First set, version 0.3.0.** 427 high or critical findings. The false alarms here decided what to fix next.
- **Second set, the code after those fixes** (commit `70f65ea`, not released yet). 352 high or critical findings. They had not been scanned before that code was final.

Up to 12 findings per project were checked against the code. Each one was labelled twice, separately, and a third reading settled the differences.

| Result | First set | Second set |
| --- | ---: | ---: |
| Findings checked | 179 | 138 |
| Real problem | 27 (15%) | 31 (22%) |
| The check is missing, but the harm is small, such as an error in that one call | 88 (49%) | 50 (36%) |
| False alarm | 64 (36%) | 57 (41%) |

The fixes cut the false alarms in the first set from 64 to 29, but they did little for the second. Version 0.3.0 reports 279 high or critical findings there, and only 16 of them went away. Reading handlers connected with lowercase `:connect` helped more: of the 14 checked findings that 0.3.0 does not report, 8 are real, all in one project that uses that spelling.

Treat the percentages as rough. In the second set the two readings differed on about a quarter of the findings, and eight labels were corrected after a last check.

Causes of the 57 false alarms in the second set:

- The value is checked where RemoteGuard doesn't look, mostly in a helper function or by a lookup in a table of known names (26).
- The file is an old or working copy that isn't part of the game (13).
- The script can't load, because a module it needs is missing or broken (10).
- The file is a test or sample (6).
- The line only runs in Studio (2).

Another 119 handlers, 40 from the first set and 79 from the second, were picked at random and read in full. They had 19 client values that could be abused, and RemoteGuard reported 8. Five of the 11 misses reach the handler through a wrapper around the remote.

The projects are not named here, because some of these problems are still in games people play.

## Known misses

- Version 0.3.0 does not read handlers connected with the old lowercase `:connect`. The first set above had about 90 of them. The code after 0.3.0 reads them.
- Version 0.3.0 does not read handlers written as `function remote.OnServerInvoke(player, ...)`. Seven of the 60 projects above use that form, about 70 times. The code after 0.3.0 reads them.
- For `instance[property] = value`, RG001 names the instance and the value but not the property name.
- RG002 accepts `if amount <= 0 then return end` as a range check. It does not notice that the upper limit is missing.
- NevermoreEngine binds ten of its server handlers through its own `Remoting` class (`self._remoting.Name:Connect(function(player, ...)` and `:Bind(`). RemoteGuard does not read these yet, so the nine handlers in the table are only about half of that project's.

## Known false alarms at low severity

These are reported as "low" because the value is passed to another function RemoteGuard cannot follow:

- Networking libraries that forward client data to user callbacks (Packet, Replica).
- A validator in another file (Imperium's lobby join).

The rate-limit rule (RG005, medium) is the most common finding. Most of these projects have no rate limit on their events, so those findings are accurate, but they are a judgment call for each game.
