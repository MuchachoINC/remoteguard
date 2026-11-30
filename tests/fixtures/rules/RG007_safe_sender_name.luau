local ReplicatedStorage = game:GetService("ReplicatedStorage")
local Players = game:GetService("Players")
local LookupRemote = ReplicatedStorage.Remotes.LookupFriend

LookupRemote.OnServerInvoke = function(sender, playerName)
	if typeof(playerName) ~= "string" then
		return nil
	end
	return Players:FindFirstChild(playerName) ~= nil
end
