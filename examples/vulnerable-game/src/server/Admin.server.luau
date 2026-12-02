-- Static fixture. These local tables stand in for server objects.
local function describeAdmin(Remotes)
    local ServerStorage = { Help = "Display help" }
    local Reply = { InvokeClient = function() return nil end }

    Remotes.Admin.OnServerInvoke = function(player, key)
        local label = ServerStorage[key]
        return Reply:InvokeClient(player, label)
    end
end
