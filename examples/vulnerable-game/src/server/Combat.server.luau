-- Static fixture. This function is never called.
local function describeCombat(Remotes)
    Remotes.Combat.OnServerEvent:Connect(function(player, item)
        local parent = item.Parent
    end)
end
