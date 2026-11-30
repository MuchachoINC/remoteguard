local ReplicatedStorage = game:GetService("ReplicatedStorage")
local OpenRemote = ReplicatedStorage.Remotes.OpenDoor
local lastUsed = {}

OpenRemote.OnServerEvent:Connect(function(player, door)
	if lastUsed[player] and os.clock() - lastUsed[player] < 1 then
		return
	end
	lastUsed[player] = os.clock()
	if door.Parent ~= workspace.Doors then
		return
	end
	door.Transparency = 0.5
end)
