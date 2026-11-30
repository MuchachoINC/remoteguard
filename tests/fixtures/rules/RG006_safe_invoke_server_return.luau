local ReplicatedStorage = game:GetService("ReplicatedStorage")
local GetSettings = ReplicatedStorage.Remotes.GetSettings
local settingsByUser = {}

GetSettings.OnServerInvoke = function(player)
	return settingsByUser[player.UserId]
end
