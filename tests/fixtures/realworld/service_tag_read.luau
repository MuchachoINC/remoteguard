-- expect: RG003@10:medium RG003@18:medium RG003@26:medium RG003@35:medium RG003@46:medium RG003@54:medium
-- CollectionService:HasTag(obj) reads the client-chosen object just like obj:HasTag().
local CollectionService = game:GetService("CollectionService")
local lastFired = {}

OpenRemote.OnServerEvent:Connect(function(player, chest)
	if lastFired[player] and os.clock() - lastFired[player] < 1 then return end
	lastFired[player] = os.clock()
	if typeof(chest) ~= "Instance" then return end
	if not CollectionService:HasTag(chest, "Chest") then return end
	rewards.give(player)
end)

ListRemote.OnServerEvent:Connect(function(player, chest)
	if lastFired[player] and os.clock() - lastFired[player] < 1 then return end
	lastFired[player] = os.clock()
	if typeof(chest) ~= "Instance" then return end
	local tags = CollectionService:GetTags(chest)
	rewards.list(player, tags)
end)

PeekRemote.OnServerEvent:Connect(function(player, chest)
	if lastFired[player] and os.clock() - lastFired[player] < 1 then return end
	lastFired[player] = os.clock()
	if typeof(chest) ~= "Instance" then return end
	if game:GetService("CollectionService"):HasTag(chest, "Chest") then
		rewards.give(player)
	end
end)

CastRemote.OnServerEvent:Connect(function(player, chest)
	if lastFired[player] and os.clock() - lastFired[player] < 1 then return end
	lastFired[player] = os.clock()
	if typeof(chest) ~= "Instance" then return end
	if CollectionService:HasTag(chest :: Model, "Chest") then
		rewards.give(player)
	end
end)

local Tags: CollectionService = game:GetService("CollectionService")

AliasRemote.OnServerEvent:Connect(function(player, chest)
	if lastFired[player] and os.clock() - lastFired[player] < 1 then return end
	lastFired[player] = os.clock()
	if typeof(chest) ~= "Instance" then return end
	if not Tags:HasTag(chest, "Chest") then return end
	rewards.give(player)
end)

InlineRemote.OnServerEvent:Connect(function(player, chest)
	if lastFired[player] and os.clock() - lastFired[player] < 1 then return end
	lastFired[player] = os.clock()
	if typeof(chest) ~= "Instance" then return end
	if game.CollectionService:HasTag(chest, "Chest") then
		rewards.give(player)
	end
end)
