-- expect: none
-- The item name is looked up in a fixed server table and rejected when it is not there.
local ITEMS = { Speed = { cost = 10 }, Jump = { cost = 20 } }

BuyRemote.OnServerInvoke = function(player, itemId)
	local item = ITEMS[itemId]
	if not item then
		return false
	end
	local key = itemId .. "Purchases"
	return player:GetAttribute(key), item.cost
end
