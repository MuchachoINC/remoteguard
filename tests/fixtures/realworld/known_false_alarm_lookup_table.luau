-- expect: RG001@10:high
-- KNOWN FALSE ALARM: the item name is checked against a fixed table, but RemoteGuard does not yet trust table lookups.
local ITEMS = { Speed = { cost = 10 }, Jump = { cost = 20 } }

BuyRemote.OnServerInvoke = function(player, itemId)
	local item = ITEMS[itemId]
	if not item then
		return false
	end
	local key = itemId .. "Purchases"
	return player:GetAttribute(key), item.cost
end
