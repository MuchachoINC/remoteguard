-- Static fixture. This function is never called.
local function describeShop(Remotes)
    local preview = { Value = 0 }
    local lastUsed = setmetatable({}, { __mode = "k" })

    Remotes.Shop.OnServerEvent:Connect(function(player, amount)
        local now = os.clock()
        local last = lastUsed[player]
        if last and now - last < 0.5 then
            return
        end
        lastUsed[player] = now

        if typeof(amount) ~= "number" then
            return
        end
        if amount ~= amount or amount < 1 or amount > 10 or amount % 1 ~= 0 then
            return
        end
        preview.Value = amount
    end)
end
