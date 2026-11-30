local ReplicatedStorage = game:GetService("ReplicatedStorage")
local ServerScriptService = game:GetService("ServerScriptService")
local Inventory = require(ServerScriptService.Modules.Inventory)
local PickupRemote = ReplicatedStorage.Remotes.PickupItem
local debounce = {}

PickupRemote.OnServerEvent:Connect(function(player, itemId)
	if debounce[player] then
		return
	end
	debounce[player] = true
	Inventory.addItem(player, itemId)
	task.delay(1, function()
		debounce[player] = nil
	end)
end)
