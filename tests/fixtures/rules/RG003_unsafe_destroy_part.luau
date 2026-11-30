local ReplicatedStorage = game:GetService("ReplicatedStorage")
local DeleteRemote = ReplicatedStorage.Remotes.DeleteBuild
local lastUsed = {}

DeleteRemote.OnServerEvent:Connect(function(player, part)
	if lastUsed[player] and os.clock() - lastUsed[player] < 1 then
		return
	end
	lastUsed[player] = os.clock()
	part:Destroy()
end)
