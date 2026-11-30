local ReplicatedStorage = game:GetService("ReplicatedStorage")
local Players = game:GetService("Players")
local LookupRemote = ReplicatedStorage.Remotes.LookupFriend

LookupRemote.OnServerInvoke = function(requester, playerName)
	if typeof(playerName) ~= "string" then
		return nil
	end
	local found = Players:FindFirstChild(playerName)
	return found ~= nil
end
