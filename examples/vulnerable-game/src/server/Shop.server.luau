-- Static fixture. This function is never called.
local function describeShop(Remotes)
    local preview = { Value = 0 }

    Remotes.Shop.OnServerEvent:Connect(function(player, amount)
        preview.Value = amount
    end)
end
