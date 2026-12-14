# Accuracy on real projects

RemoteGuard was run on open-source Roblox projects and every high or critical finding was read by hand. The patterns behind each false alarm or miss are kept as small scripts in `tests/fixtures/realworld/`, and the test suite checks that each one gives exactly the expected findings.

## Projects

Scanned on 2026-12-14 at these commits:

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
| Of those, false alarms | 3 | 0 |
| Handlers missed (found by reading the code) | 1 | 0 |

Fixed false alarms:

- `Instance.new("Attachment", part)` was reported as client data choosing what code runs (RG004). Only the class name argument counts now.
- `if blocking then` on a client toggle was reported as an unchecked use (RG001). A plain truthiness test no longer counts as a use.
- Reading `GetAttribute` after a `typeof` check but before `IsA` was reported as an unchecked Instance (RG003). Reading an attribute changes nothing, so it no longer counts.

Fixed miss:

- `remote.OnServerInvoke = Shop.processPurchase`, with `function Shop.processPurchase` defined further down the file, was not seen as a handler.

The five high findings left are real: a client can destroy any instance it names, place an explosion anywhere, buy with an unchecked item name, send a value that breaks a length check, and pass an unchecked payload into item code.

## Known false alarms at low severity

These are reported as "low" because the value is passed to another function RemoteGuard cannot follow:

- Values forwarded with `...` to a method that validates them further down.
- Networking libraries that forward client data to user callbacks (Packet, Replica).
- A validator in another file (Imperium's lobby join).

The rate-limit rule (RG005, medium) is the most common finding. Most of these projects have no rate limit on their events, so those findings are accurate, but they are a judgment call for each game.
