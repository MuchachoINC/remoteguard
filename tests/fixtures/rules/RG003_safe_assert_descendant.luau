local ReplicatedStorage = game:GetService("ReplicatedStorage")
local MoveRemote = ReplicatedStorage.Remotes.MoveBuild
local lastUsed = {}

MoveRemote.OnServerEvent:Connect(function(player, model, cframe)
	assert(typeof(cframe) == "CFrame")
	assert(typeof(model) == "Instance" and model:IsDescendantOf(workspace.Plots))
	if lastUsed[player] and os.clock() - lastUsed[player] < 0.25 then
		return
	end
	lastUsed[player] = os.clock()
	model:PivotTo(cframe)
	model.Parent = workspace.Plots
end)
