local ReplicatedStorage = game:GetService("ReplicatedStorage")
local Ping = ReplicatedStorage.Remotes.Ping
local lastUsed = {}

Ping.OnServerEvent:Connect(function(player, _clientTime)
	if lastUsed[player] and os.clock() - lastUsed[player] < 1 then
		return
	end
	lastUsed[player] = os.clock()
	print(player.Name, "pinged")
end)
