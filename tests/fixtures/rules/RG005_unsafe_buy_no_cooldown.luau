local ReplicatedStorage = game:GetService("ReplicatedStorage")
local BuyRemote = ReplicatedStorage.Remotes.BuyItem
local Prices = { Sword = 100, Shield = 60 }

BuyRemote.OnServerEvent:Connect(function(player, itemName)
	if typeof(itemName) ~= "string" then
		return
	end
	local price = Prices[itemName]
	if not price then
		return
	end
	local coins = player.leaderstats.Coins
	if coins.Value >= price then
		coins.Value -= price
	end
end)
