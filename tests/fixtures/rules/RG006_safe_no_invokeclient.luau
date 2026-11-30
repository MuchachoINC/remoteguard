local ReplicatedStorage = game:GetService("ReplicatedStorage")
local Ping = ReplicatedStorage.Remotes.Ping
local lastUsed = {}

Ping.OnServerEvent:Connect(function(player)
	if lastUsed[player] and os.clock() - lastUsed[player] < 1 then
		return
	end
	lastUsed[player] = os.clock()
	Ping:FireClient(player, os.time())
end)
