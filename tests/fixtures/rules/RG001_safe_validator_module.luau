local ReplicatedStorage = game:GetService("ReplicatedStorage")
local ServerScriptService = game:GetService("ServerScriptService")
local Validator = require(ServerScriptService.Modules.Validator)
local Inventory = require(ServerScriptService.Modules.Inventory)
local PickupRemote = ReplicatedStorage.Remotes.PickupItem
local debounce = {}

PickupRemote.OnServerEvent:Connect(function(player, itemId)
	if not Validator.isValidItemId(itemId) then
		return
	end
	if debounce[player] then
		return
	end
	debounce[player] = true
	Inventory.addItem(player, itemId)
	task.delay(1, function()
		debounce[player] = nil
	end)
end)
