local ReplicatedStorage = game:GetService("ReplicatedStorage")
local DeleteRemote = ReplicatedStorage.Remotes.DeleteBuild
local lastUsed = {}

DeleteRemote.OnServerEvent:Connect(function(player, part)
	if typeof(part) ~= "Instance" or not part:IsA("BasePart") then
		return
	end
	if lastUsed[player] and os.clock() - lastUsed[player] < 1 then
		return
	end
	lastUsed[player] = os.clock()
	if not part:IsDescendantOf(workspace.Plots) then
		return
	end
	part:Destroy()
end)
