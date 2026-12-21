-- expect: none
-- A class and ownership check before the tag read, or a tag name from the client, is not this finding.
local CollectionService = game:GetService("CollectionService")
local lastFired = {}

OpenRemote.OnServerEvent:Connect(function(player, chest)
	if lastFired[player] and os.clock() - lastFired[player] < 1 then return end
	lastFired[player] = os.clock()
	if typeof(chest) ~= "Instance" then return end
	if not chest:IsA("Model") or not chest:IsDescendantOf(workspace.Chests) then return end
	if not CollectionService:HasTag(chest, "Chest") then return end
	rewards.give(player)
end)

TagRemote.OnServerEvent:Connect(function(player, tag)
	if lastFired[player] and os.clock() - lastFired[player] < 1 then return end
	lastFired[player] = os.clock()
	if typeof(tag) ~= "string" then return end
	if CollectionService:HasTag(workspace.Vault, tag) then
		rewards.list(player, tag)
	end
end)
