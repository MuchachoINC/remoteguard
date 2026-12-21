-- expect: RG001@24:high RG001@32:high RG001@40:high RG001@48:high RG001@56:high RG001@64:high RG001@72:high RG001@81:high RG001@89:high RG001@99:high RG001@108:high RG001@116:high RG001@126:high RG001@134:high RG001@142:high RG001@153:high
-- Lookups that do not prove the value is one of a fixed table's string keys keep RG001.
local ITEMS = { Speed = { cost = 10 }, Jump = { cost = 20 } }
local OPEN = { Speed = true }
OPEN.Jump = true -- written through after it is built
local MIXED = { Speed = 1, 2 }
local COMPUTED = { [prefix .. "Speed"] = 1 }
local META = setmetatable({ Speed = 1 }, { __index = function() return 1 end })
local PASSED = { Speed = 1 }
register(PASSED)
local SHADOWED = { Speed = 1 }
local function helper(SHADOWED) return SHADOWED end
local EMPTY = {}
local LISTED = { Speed = 1 }
LISTED[key], count = value, 1 -- a write as the first of several targets
local DOTTED = { Speed = 1 }
DOTTED.Jump, count = 1, 2

OpenRemote.OnServerInvoke = function(player, itemId)
	local item = OPEN[itemId]
	if not item then
		return false
	end
	return player:GetAttribute(itemId .. "Purchases")
end

MixedRemote.OnServerInvoke = function(player, itemId)
	local item = MIXED[itemId]
	if not item then
		return false
	end
	return player:GetAttribute(itemId .. "Purchases")
end

ComputedRemote.OnServerInvoke = function(player, itemId)
	local item = COMPUTED[itemId]
	if not item then
		return false
	end
	return player:GetAttribute(itemId .. "Purchases")
end

MetaRemote.OnServerInvoke = function(player, itemId)
	local item = META[itemId]
	if not item then
		return false
	end
	return player:GetAttribute(itemId .. "Purchases")
end

PassedRemote.OnServerInvoke = function(player, itemId)
	local item = PASSED[itemId]
	if not item then
		return false
	end
	return player:GetAttribute(itemId .. "Purchases")
end

ShadowRemote.OnServerInvoke = function(player, itemId)
	local item = SHADOWED[itemId]
	if not item then
		return false
	end
	return player:GetAttribute(itemId .. "Purchases")
end

EmptyRemote.OnServerInvoke = function(player, itemId)
	local item = EMPTY[itemId]
	if not item then
		return false
	end
	return player:GetAttribute(itemId .. "Purchases")
end

LateCheckRemote.OnServerInvoke = function(player, itemId)
	local item = ITEMS[itemId]
	print("looking up", item)
	if not item then
		return false
	end
	return player:GetAttribute(itemId .. "Purchases")
end

NoExitRemote.OnServerInvoke = function(player, itemId)
	local item = ITEMS[itemId]
	if not item then
		warn("unknown item")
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

OtherKeyRemote.OnServerInvoke = function(player, itemId)
	local item = ITEMS[player.Name]
	if not item then
		return false
	end
	return player:GetAttribute(itemId .. "Purchases")
end

NestedRemote.OnServerInvoke = function(player, itemId)
	if player.Parent then
		local item = ITEMS[itemId]
		if not item then
			return false
		end
	end
	return player:GetAttribute(itemId .. "Purchases")
end

ListedRemote.OnServerInvoke = function(player, itemId)
	local item = LISTED[itemId]
	if not item then
		return false
	end
	return player:GetAttribute(itemId .. "Purchases")
end

DottedRemote.OnServerInvoke = function(player, itemId)
	local item = DOTTED[itemId]
	if not item then
		return false
	end
	return player:GetAttribute(itemId .. "Purchases")
end

local GENERIC = { Speed = 1 }
GENERIC[1], getBox<<number>>(0).value = true, 0 -- a write before a generic call target

GenericRemote.OnServerInvoke = function(player, itemId)
	local item = GENERIC[itemId]
	if not item then
		return false
	end
	return player:GetAttribute(itemId .. "Purchases")
end
