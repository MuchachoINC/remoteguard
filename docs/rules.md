# Rules

Use the findings to locate the server-side checks that need attention. For the underlying Roblox guidance, see [Securing the client-server boundary](https://create.roblox.com/docs/scripting/security/client-server-boundary).

## RG001

**Client argument used before a type check · High**

Arithmetic on an unchecked amount or field access on an unchecked payload can fail or select an unintended code path. A Luau type annotation describes the value to the type checker. Add a runtime check before using it. Calls that cross a file boundary can receive a lower severity when the scanner cannot see the validator.

A comparison is not a use: `if data.kind == "open" then` fails for a wrong type and decides nothing else. The finding points at the first line that does something with the value.

The suggested fix names the type to check when the parameter has a plain annotation such as `amount: number` or `target: Vector3`. Optional, union, table, function, and class or alias annotations keep the `"expected"` placeholder, because `typeof()` does not report them by that name.

```luau
if typeof(itemId) ~= "string" or #itemId > 32 then
    return
end
local item = catalog[itemId]
```

These count as a check:

- `typeof(id) == "string"`, or `typeof(target) == "Instance"` and `target:IsA("Tool")`.
- A comparison with a value the server has, such as `item.id == id`. One with another value the client sent, or with a copy of one, proves nothing.
- A lookup in a table that is written out in the file and never changed, such as `if not PRICES[id] then return end`, and `table.find(LIST, id)`.
- A number that is held between two limits: `if id < 1 or id > #LIST then return end`.
- A call to a function named like one that checks, such as `isValid(id)`, `validateItem(id)` or `checkId(id)`.

Conditions are read with their `and`, `or`, `not` and `elseif`, so `if mode == "buy" and typeof(id) ~= "string" then return end` is not a check: it lets everything through in another mode. The result can be kept in a local and tested later, as in `local ok = isValid(id)` and `if not ok then return end`.

The branch for a bad value has to stop the handler with `return`, `error()`, `continue` or `break`, or replace the value: `if typeof(id) ~= "string" then id = "none" end`. After `player:Kick()` alone, the code below still runs. When a checked value is replaced by another one the client sent, it needs a new check.

A check inside the expression that uses the value counts too, for the part of the expression that needs it:

```luau
local count = if typeof(amount) == "number" then math.floor(amount) else 1
local options = type(payload) == "table" and payload or {}
```

Give the result a new name, as above. After `payload = type(payload) == "table" and payload or {}`, RG001 still reports the next use of `payload`.

A check covers the code that runs after it: the rest of its block and the blocks inside that. After an `if`, it still counts only when every branch that goes on made one. A check inside `if action == "buy" then` does not cover the `elseif`, and one inside a loop or `task.spawn` does not cover the code below it.

Searching a list counts as a check once a missing result is turned away:

```luau
local found = nil
for _, pet in ipairs(PETS) do
    if pet.id == petId then
        found = pet
        break
    end
end
if not found then return end
```

`found` has to start as `nil` or `false` and be set nowhere else.

A value passed to a function in the same file is followed into it, up to three functions deep. That includes a method called on `self` and a function written in a table. The finding is on the line in the handler:

- Checked there before it is used: no finding.
- Only passed on to a function in another file: low, because the check may be there. The message names that call.
- Used without a check, or passed to a call that acts on it such as `SetAsync`, `TakeDamage` or `require`: high.

## RG002

**Client number reaches a sensitive operation without a bound check · High**

A type check alone still admits negative, fractional, infinite, and NaN values. Check both type and bounds before the value affects a resource. The comparison has to decide what runs: after `if quantity > 100 then warn("too many") end`, the quantity still has no limit. Both ends matter: `if quantity <= 0 then return end` stops negatives, but not `1e300`. NaN fails every comparison, so it passes `quantity < 1 or quantity > 10` and comes out of `math.clamp` unchanged. Derive prices, rewards, and other authoritative values on the server.

```luau
if typeof(quantity) ~= "number" then
    return
end
if quantity ~= quantity or quantity < 1 or quantity > 10 or quantity % 1 ~= 0 then
    return
end
local total = serverUnitPrice * quantity
```

## RG003

**Client Instance used without an ownership or class check · High**

Reading or acting on a supplied Instance assumes it belongs to the relevant player or container. Check the runtime type, the expected class, and the relationship required by the operation.

```luau
local backpack = player:FindFirstChildOfClass("Backpack")
if not backpack or typeof(item) ~= "Instance" then
    return
end
if not item:IsA("Tool") or not item:IsDescendantOf(backpack) then
    return
end
local label = item.Name
```

## RG004

**Client data reaches a code execution or lookup sink · Critical**

An unrestricted lookup lets the client choose the target. Keep the set of choices in a server-owned table, check the key, and enforce permissions before any privileged operation.

```luau
local labels = { Help = "Display help", Status = "Display status" }
if typeof(key) ~= "string" then
    return
end
local label = labels[key]
if label == nil then
    return
end
```

## RG005

**No rate limit or cooldown · Medium**

Each request costs server work, including requests that would pass validation. Keep the rate limit on the server and apply it before expensive work. Choose the duration per operation.

```luau
-- Declare once outside the handler.
local lastUsed = setmetatable({}, { __mode = "k" })

-- Inside the handler.
local now = os.clock()
local last = lastUsed[player]
if last and now - last < 0.5 then
    return
end
lastUsed[player] = now
```

## RG006

**Server calls InvokeClient · Medium**

A synchronous client reply can leave the server thread waiting indefinitely. Send notifications asynchronously. If the client must reply, use a separate event with a time limit and validate the reply on the server.

```luau
statusEvent:FireClient(player, displayStatus)
```

## RG007

**Client-controlled player parameter · Low**

Roblox supplies the sender in the first argument position. A later player-like argument may represent a client-selected target. For sender-scoped work, use the first argument. For an operation targeting another player, resolve and authorize that target on the server.

```luau
refreshEvent.OnServerEvent:Connect(function(player)
    refreshFor(player)
end)
```
