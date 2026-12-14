-- expect: RG001@15:high
-- A shop module binds its remote in Init, before the handler is defined below.
local ReplicatedStorage = game:GetService("ReplicatedStorage")

local Shop = {}

function Shop.Init()
	local buy = Instance.new("RemoteFunction")
	buy.Name = "BuyItem"
	buy.Parent = ReplicatedStorage
	buy.OnServerInvoke = Shop.processPurchase
end

function Shop.processPurchase(player: Player, itemId: string)
	local key = itemId .. "Purchases"
	print(key)
	return player:GetAttribute(itemId)
end

return Shop
