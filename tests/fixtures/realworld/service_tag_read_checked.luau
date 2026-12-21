-- expect: none
-- A class and ownership check before the tag read, or a tag name from the client, is not this finding.
-- `part:HasTag(tag)` and a custom object's `:GetTags(tag)` take the tag name first, not an object.
local CollectionService = game:GetService("CollectionService");
local lastFired = {}
-- A tagged object fetched through the service is not the service.
local vault = game:GetService("CollectionService"):GetTagged("Vault")[1]
local door = game.CollectionService:GetTagged("Door")[1]
-- A fallback may be a custom object, so this local is not known to be the service.
local maybe = game:GetService("CollectionService") and custom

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
	if maybe:HasTag(tag, 1) or Knit.GetService("CollectionService"):HasTag(tag) or Knit:GetService("CollectionService"):HasTag(tag, 1) or vault:HasTag(tag) or door:HasTag(tag) or workspace.Vault:HasTag(tag) or player:HasTag(tag :: string) or player.Character:HasTag(tag) then
		rewards.list(player, profile:HasTag(tag, true), data:GetTags(tag), self.CollectionService:HasTag(tag, 1))
	end
end)
