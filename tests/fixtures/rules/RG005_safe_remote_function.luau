local ReplicatedStorage = game:GetService("ReplicatedStorage")
local GetPrice = ReplicatedStorage.Remotes.GetPrice
local Prices = { Sword = 100, Shield = 60 }

GetPrice.OnServerInvoke = function(player, itemName)
	if typeof(itemName) ~= "string" then
		return nil
	end
	return Prices[itemName]
end
