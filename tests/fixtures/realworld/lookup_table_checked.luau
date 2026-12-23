-- expect: none
-- The item name is checked against a fixed table with string keys, so it is one of those keys.
local ITEMS = { Speed = { cost = 10 }, Jump = { cost = 20 } }

BuyRemote.OnServerInvoke = function(player, itemId)
	local item = ITEMS[itemId]
	if not item then
		return false
	end
	local key = itemId .. "Purchases"
	return player:GetAttribute(key), item.cost
end

SellRemote.OnServerInvoke = function(player, itemId)
	local item = ITEMS[itemId]
	if item == nil then
		return false
	end
	return player:GetAttribute(itemId .. "Sold"), item.cost
end

LateCheckRemote.OnServerInvoke = function(player, itemId)
	local item = ITEMS[itemId]
	print("looking up", item)
	if not item then
		return false
	end
	return player:GetAttribute(itemId .. "Purchases")
end

ElseRemote.OnServerInvoke = function(player, itemId)
	local item = ITEMS[itemId]
	if not item then
		return false
	else
		print(item)
	end
	return player:GetAttribute(itemId .. "Purchases")
end

ReassignedRemote.OnServerInvoke = function(player, itemId)
	local item = ITEMS[itemId]
	if not item then
		return false
	end
	itemId = player.Name
	return player:GetAttribute(itemId .. "Purchases")
end
