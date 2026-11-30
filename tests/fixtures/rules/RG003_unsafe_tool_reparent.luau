local ReplicatedStorage = game:GetService("ReplicatedStorage")
local EquipRemote = ReplicatedStorage.Remotes.GiveTool
local debounce = {}

EquipRemote.OnServerEvent:Connect(function(player, tool)
	if debounce[player] then
		return
	end
	debounce[player] = true
	tool.Parent = player.Backpack
	task.delay(1, function()
		debounce[player] = nil
	end)
end)
