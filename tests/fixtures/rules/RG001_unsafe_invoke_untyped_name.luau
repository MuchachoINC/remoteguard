local ReplicatedStorage = game:GetService("ReplicatedStorage")
local GetStats = ReplicatedStorage.Remotes.GetStats
local statsByName = {}

GetStats.OnServerInvoke = function(player, statName)
	local upper = statName:upper()
	return statsByName[upper]
end
