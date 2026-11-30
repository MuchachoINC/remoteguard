local ReplicatedStorage = game:GetService("ReplicatedStorage")
local Handshake = ReplicatedStorage.Remotes.Handshake
local QueryClient = ReplicatedStorage.Remotes.QueryDevice

Handshake.OnServerInvoke = function(player)
	local device = QueryClient:InvokeClient(player, "platform")
	return device
end
